import hmac

from fastapi import Depends, HTTPException, Query


def cursor_for(key, seq):
    signature = hmac.digest(key, f"audit:{seq}".encode(), "sha256").hex()
    return f"{seq}.{signature}"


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
