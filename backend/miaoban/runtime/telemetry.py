import json
from contextvars import ContextVar
from dataclasses import dataclass

from .idempotency import CallLedger


@dataclass
class RunCost:
    estimate: float | None = None

    def add(self, value):
        if value is not None:
            self.estimate = round((self.estimate or 0.0) + value, 8)


run_cost: ContextVar[RunCost | None] = ContextVar("agent_run_cost", default=None)


class RunJournal:
    """Durable lifecycle events for replay; callers supply only controlled metadata."""

    def __init__(self, store):
        self.store = store
        self.calls = CallLedger(store)
        self.audit = self.calls.audit
        with store._db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS agent_events(
              id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL,
              type TEXT NOT NULL, data TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS agent_events_job ON agent_events(job_id,id);
            CREATE TABLE IF NOT EXISTS traces(
              trace_id TEXT PRIMARY KEY, route TEXT NOT NULL, provider TEXT NOT NULL,
              fallback_reason TEXT, retry_count INTEGER NOT NULL, total_ms INTEGER NOT NULL,
              estimated_cny REAL, status TEXT NOT NULL);
            """)

    def event(self, job_id, kind, **data):
        with self.store._db() as db:
            self.audit.append(db, job_id, kind, data.get("retry"))
            db.execute("INSERT INTO agent_events(job_id,type,data) VALUES(?,?,?)",
                       (job_id, kind, json.dumps(data, ensure_ascii=False)))

    def events(self, job_id, after=0):
        with self.store._db() as db:
            rows = db.execute(
                "SELECT id,type,data FROM agent_events WHERE job_id=? AND id>? ORDER BY id LIMIT 100",
                (job_id, after)).fetchall()
        return [(row["id"], row["type"], json.loads(row["data"])) for row in rows]

    def trace(self, trace_id, route, provider, fallback_reason, retry_count, total_ms, estimated_cny, status):
        with self.store._db() as db:
            self.audit.append(db, trace_id, "trace_started")
            db.execute("INSERT OR REPLACE INTO traces VALUES(?,?,?,?,?,?,?,?)",
                       (trace_id, route, provider, fallback_reason, retry_count, total_ms, estimated_cny, status))

    def finish(self, job, elapsed_ms, cost=None):
        self.finish_run(job.id, job.state, sum(s.retry_count for s in job.steps), elapsed_ms, cost)

    def finish_run(self, trace_id, status, retry_count, elapsed_ms, cost=None):
        with self.store._db() as db:
            self.audit.append(db, trace_id, "trace_finished", retry_count)
            db.execute("""UPDATE traces SET retry_count=?, total_ms=total_ms+?,
                       estimated_cny=CASE WHEN ? IS NULL THEN estimated_cny ELSE COALESCE(estimated_cny,0)+? END,
                       status=? WHERE trace_id=?""",
                       (retry_count, elapsed_ms, cost, cost, status, trace_id))

    def clear(self):
        with self.store._db() as db:
            db.execute("DELETE FROM agent_events")
            db.execute("DELETE FROM traces")
