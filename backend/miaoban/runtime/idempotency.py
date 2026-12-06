"""Reserve before dispatch. An ambiguous or completed claim cannot be sent again."""
import hmac
import json
import secrets
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256

from .budget import Budget
from .audit import AuditLog


class UncertainCall(ValueError):
    pass


_active = ContextVar("paid_call_scope", default=None)


class CallLedger:
    def __init__(self, store, budget=None):
        self.store = store
        self.audit = AuditLog(store)
        self.budget = budget or Budget(store)
        with store._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS call_salt (id INTEGER PRIMARY KEY, salt BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS paid_calls (
                    id TEXT PRIMARY KEY, run_ref TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('in_flight','completed')));
            """)
            db.execute("INSERT OR IGNORE INTO call_salt VALUES (1, ?)", (secrets.token_bytes(32),))
            db.execute("""CREATE TABLE IF NOT EXISTS paid_call_slots (
                slot TEXT PRIMARY KEY, claim TEXT NOT NULL UNIQUE)""")
            self.salt = db.execute("SELECT salt FROM call_salt WHERE id=1").fetchone()[0]

    @contextmanager
    def scope(self, run_id, step):
        run_ref = sha256(run_id.encode()).hexdigest()
        token = _active.set((self, run_ref, step, {}))
        try:
            yield
        finally:
            _active.reset(token)

    @contextmanager
    def claim(self, run_ref, step, action, ordinal, identity, micros):
        material = json.dumps([run_ref, step, action, identity], ensure_ascii=False,
                              sort_keys=True, separators=(",", ":")).encode()
        key = hmac.digest(self.salt, material, "sha256").hex()
        slot = hmac.digest(self.salt, json.dumps([run_ref, step, action, ordinal]).encode(), "sha256").hex()
        with self.store._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM paid_call_slots WHERE slot=?", (slot,)).fetchone():
                raise UncertainCall("已有外部调用记录，请核对供应商结果")
            if db.execute("SELECT 1 FROM paid_calls WHERE id=?", (key,)).fetchone():
                raise UncertainCall("已有外部调用记录，请核对供应商结果")
            self.budget.reserve(db, run_ref, micros)
            db.execute("INSERT INTO paid_call_slots VALUES (?, ?)", (slot, key))
            self.audit.append_ref(db, run_ref, "call_reserved", cost_micros=micros)
            db.execute("INSERT INTO paid_calls VALUES (?, ?, 'in_flight')", (key, run_ref))
        yield
        with self.store._db() as db:
            self.audit.append_ref(db, run_ref, "call_completed")
            db.execute("UPDATE paid_calls SET state='completed' WHERE id=?", (key,))


@contextmanager
def outbound(action, identity, micros=None):
    current = _active.get()
    if current is None:
        yield
        return
    ledger, run_ref, step, counters = current
    ordinal = counters.get(action, 0)
    counters[action] = ordinal + 1
    with ledger.claim(run_ref, step, action, ordinal, identity, micros):
        yield


def managed_call():
    return _active.get() is not None
