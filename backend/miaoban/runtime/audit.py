"""Append-only account audit. Only controlled types, opaque references and counters."""
import hashlib

EVENTS = frozenset({"run_started", "route_decided", "step_started", "step_verified",
    "step_retrying", "interrupt_required", "state_delta", "expression_event",
    "call_reserved", "call_completed", "run_completed", "run_failed", "run_cancelled", "trace_started", "trace_finished",
    "tool_allowed", "tool_denied", "tool_failed", "approval_granted", "approval_declined"})


class AuditLog:
    def __init__(self, store):
        self.store = store
        with store._db() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY, run_ref TEXT NOT NULL, event TEXT NOT NULL,
                count INTEGER, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
              CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_events
                BEGIN SELECT RAISE(ABORT, 'immutable'); END;
              CREATE TRIGGER IF NOT EXISTS audit_no_replace BEFORE INSERT ON audit_events
                WHEN EXISTS (SELECT 1 FROM audit_events WHERE id=NEW.id)
                BEGIN SELECT RAISE(ABORT, 'immutable'); END;
              CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_events
                BEGIN SELECT RAISE(ABORT, 'immutable'); END;
            """)

            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(audit_events)")}
            if "cost_micros" not in columns:
                db.execute("ALTER TABLE audit_events ADD COLUMN cost_micros INTEGER")

    def append(self, db, run_id, kind, count=None):
        ref = hashlib.sha256(str(run_id).encode()).hexdigest()
        self.append_ref(db, ref, kind, count)

    def append_ref(self, db, ref, kind, count=None, *, cost_micros=None):
        if kind not in EVENTS:
            return
        db.execute("INSERT INTO audit_events(run_ref,event,count,cost_micros) VALUES(?,?,?,?)",
                   (ref, kind, count if type(count) is int and count >= 0 else None, cost_micros))

    def page(self, after, limit):
        with self.store._db() as db:
            return [dict(row) for row in db.execute("""SELECT id,run_ref,event,count,at,cost_micros
                FROM audit_events WHERE id>? ORDER BY id LIMIT ?""", (after, limit))]
