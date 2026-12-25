import hmac
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field


def cursor_for(key, seq):
    signature = hmac.digest(key, f"audit:{seq}".encode(), "sha256").hex()
    return f"{seq}.{signature}"


class UsagePolicyUpdate(BaseModel):
    daily_token_limit: int = Field(default=200000, ge=1000, le=50000000)
    daily_job_limit: int = Field(default=50, ge=1, le=5000)
    daily_cny_limit: float = Field(default=20.0, ge=0.1, le=10000.0)


def _ensure_policy_table(store):
    with store._db() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS usage_policy(
              id INTEGER PRIMARY KEY CHECK (id = 1),
              daily_token_limit INTEGER NOT NULL DEFAULT 200000,
              daily_job_limit INTEGER NOT NULL DEFAULT 50,
              daily_cny_limit REAL NOT NULL DEFAULT 20.0,
              updated_at TEXT NOT NULL
            )
            """
        )


def _read_policy(store) -> dict:
    _ensure_policy_table(store)
    with store._db() as db:
        row = db.execute(
            "SELECT daily_token_limit, daily_job_limit, daily_cny_limit, updated_at FROM usage_policy WHERE id=1"
        ).fetchone()
    if row is None:
        return {
            "daily_token_limit": 200000,
            "daily_job_limit": 50,
            "daily_cny_limit": 20.0,
            "updated_at": None,
        }
    return dict(row)


def register_audit(app, authorized, runtime_context):
    @app.get("/api/v1/audit/events", dependencies=[Depends(authorized)])
    async def audit_events(after: str | None = Query(None, max_length=96),
                           limit: int = Query(50, ge=1, le=100)):
        runtime = runtime_context.get()
        if runtime is None:
            raise HTTPException(401, "请先登录")
        journal = runtime.scheduler.journal
        seq = 0
        if after is not None:
            prefix = after.partition(".")[0]
            if not prefix.isascii() or not prefix.isdecimal() or len(prefix) > 18:
                raise HTTPException(400, "无效的审计游标")
            seq = int(prefix)
            if not hmac.compare_digest(after.encode(), cursor_for(journal.calls.salt, seq).encode()):
                raise HTTPException(400, "无效的审计游标")
        events = journal.audit.page(seq, limit)
        cursor = cursor_for(journal.calls.salt, events[-1]["id"]) if events else after
        return {"events": events, "next_cursor": cursor}

    @app.get("/api/v1/ops/summary", dependencies=[Depends(authorized)])
    async def ops_summary():
        """脱敏运营统计：仅返回聚合指标、配额与审计计数，不返回聊天正文或隐私记忆。"""
        runtime = runtime_context.get()
        if runtime is None:
            raise HTTPException(401, "请先登录")
        store = runtime.store
        policy = _read_policy(store)
        today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with store._db() as db:
            job_rows = db.execute(
                "SELECT state, COUNT(*) AS cnt FROM jobs GROUP BY state"
            ).fetchall()
            jobs_by_state = {row["state"]: row["cnt"] for row in job_rows}
            total_jobs = sum(jobs_by_state.values())
            succeeded_jobs = jobs_by_state.get("succeeded", 0)

            usage_total = db.execute(
                """
                SELECT COUNT(*) AS calls,
                       COALESCE(SUM(input_tokens), 0) AS in_tok,
                       COALESCE(SUM(output_tokens), 0) AS out_tok,
                       COALESCE(SUM(estimated_cny), 0.0) AS cny
                FROM usage
                """
            ).fetchone()
            usage_today = db.execute(
                """
                SELECT COUNT(*) AS calls,
                       COALESCE(SUM(input_tokens), 0) + COALESCE(SUM(output_tokens), 0) AS tokens,
                       COALESCE(SUM(estimated_cny), 0.0) AS cny
                FROM usage WHERE created_at LIKE ?
                """,
                (f"{today_prefix}%",),
            ).fetchone()
            tool_rows = db.execute(
                "SELECT status, COUNT(*) AS cnt FROM tool_calls GROUP BY status"
            ).fetchall()
            tools_by_status = {row["status"]: row["cnt"] for row in tool_rows}

        sched_list = runtime.scheduled_tasks.list_tasks()
        audit_page = runtime.scheduler.journal.audit.page(0, 15)
        return {
            "redacted": True,
            "jobs": {
                "total": total_jobs,
                "succeeded": succeeded_jobs,
                "failed": jobs_by_state.get("failed", 0),
                "running": jobs_by_state.get("running", 0),
                "waiting_confirmation": jobs_by_state.get("waiting_confirmation", 0),
                "success_rate": round(succeeded_jobs / total_jobs, 4) if total_jobs else 1.0,
            },
            "usage": {
                "total_calls": usage_total["calls"],
                "total_input_tokens": usage_total["in_tok"],
                "total_output_tokens": usage_total["out_tok"],
                "total_estimated_cny": round(float(usage_total["cny"]), 4),
                "today_calls": usage_today["calls"],
                "today_tokens": usage_today["tokens"],
                "today_estimated_cny": round(float(usage_today["cny"]), 4),
            },
            "policy": policy,
            "tools": tools_by_status,
            "scheduled_tasks": {
                "total": len(sched_list),
                "enabled": sum(1 for item in sched_list if item.get("enabled")),
            },
            "recent_audit": audit_page,
        }

    @app.get("/api/v1/ops/usage-policy", dependencies=[Depends(authorized)])
    async def get_usage_policy():
        runtime = runtime_context.get()
        if runtime is None:
            raise HTTPException(401, "请先登录")
        return _read_policy(runtime.store)

    @app.put("/api/v1/ops/usage-policy", dependencies=[Depends(authorized)])
    async def put_usage_policy(request: UsagePolicyUpdate):
        runtime = runtime_context.get()
        if runtime is None:
            raise HTTPException(401, "请先登录")
        _ensure_policy_table(runtime.store)
        now_iso = datetime.now(timezone.utc).isoformat()
        with runtime.store._db() as db:
            db.execute(
                """
                INSERT INTO usage_policy(id, daily_token_limit, daily_job_limit, daily_cny_limit, updated_at)
                VALUES (1, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  daily_token_limit=excluded.daily_token_limit,
                  daily_job_limit=excluded.daily_job_limit,
                  daily_cny_limit=excluded.daily_cny_limit,
                  updated_at=excluded.updated_at
                """,
                (
                    request.daily_token_limit,
                    request.daily_job_limit,
                    request.daily_cny_limit,
                    now_iso,
                ),
            )
        return _read_policy(runtime.store)

    @app.get("/api/v1/ops/traces", dependencies=[Depends(authorized)])
    async def ops_traces(limit: int = Query(30, ge=1, le=100)):
        """返回脱敏 AI 链路追踪记录及 Langfuse 集成状态。"""
        runtime = runtime_context.get()
        if runtime is None:
            raise HTTPException(401, "请先登录")
        return {
            "langfuse_enabled": runtime.tracer.langfuse_enabled,
            "items": runtime.tracer.recent(limit=limit),
        }
