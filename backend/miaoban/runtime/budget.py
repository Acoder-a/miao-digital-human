"""Account-local per-run limits. A SQLite write lock serializes parallel reservations."""
import os
from decimal import Decimal


class BudgetExceeded(ValueError):
    pass


class Budget:
    def __init__(self, store, *, steps=32):
        self.store = store
        self.steps = steps
        self.calls = max(1, int(os.environ.get("HARNESS_MAX_EXTERNAL_CALLS", "96")))
        limit = os.environ.get("HARNESS_MAX_COST_CNY")
        self.micros = int(Decimal(limit) * 1_000_000) if limit else None
        if self.micros is not None and self.micros < 0:
            raise ValueError("费用预算必须非负")
        with store._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS run_budget (
                run_id TEXT PRIMARY KEY, calls INTEGER NOT NULL, micros INTEGER NOT NULL)""")

    def check_plan(self, steps):
        if len(steps) > self.steps:
            raise BudgetExceeded("任务超过步骤预算")

    def reserve(self, db, run_id, micros):
        # Called in the same transaction as the outbound call claim.
        if self.micros is not None and micros is None:
            raise BudgetExceeded("当前调用费用未知，无法在指定预算内执行")
        amount = micros or 0
        db.execute("INSERT OR IGNORE INTO run_budget VALUES (?, 0, 0)", (run_id,))
        updated = db.execute("""UPDATE run_budget SET calls=calls+1, micros=micros+?
            WHERE run_id=? AND calls<? AND (? IS NULL OR micros+?<=?)""",
            (amount, run_id, self.calls, self.micros, amount, self.micros))
        if updated.rowcount != 1:
            raise BudgetExceeded("任务已达到外部调用或费用预算")
