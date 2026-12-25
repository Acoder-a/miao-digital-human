"""自主工作区（scode ACP Docker 沙箱 / 受限本地工作区）HTTP 接口。"""
from __future__ import annotations

import time
from uuid import uuid4

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from miaoban.agents.sandbox import ScodeACPAdapter


class SandboxRunRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)


def register_sandbox(app, authorized, runtime_context, submit):
    adapter = ScodeACPAdapter()

    @app.get("/api/v1/sandbox/status", dependencies=[Depends(authorized)])
    async def sandbox_status():
        rt = runtime_context.get()
        if rt is None:
            raise HTTPException(401, "请先登录")
        workspace = (rt.settings.data_dir / "workspace").resolve()
        return adapter.status(workspace)

    @app.post("/api/v1/sandbox/run", dependencies=[Depends(authorized)])
    async def sandbox_run(request: SandboxRunRequest):
        rt = runtime_context.get()
        if rt is None:
            raise HTTPException(401, "请先登录")
        started = time.monotonic()
        job = submit("sandbox", {"instruction": request.instruction.strip()})
        rt.tracer.record_span(
            trace_id=job.id or str(uuid4()),
            name="sandbox.workspace_task",
            kind="sandbox",
            status=str(job.state),
            duration_ms=int((time.monotonic() - started) * 1000),
            metadata={"job_id": job.id, "engine": adapter.status(rt.settings.data_dir / "workspace")["engine_mode"]},
        )
        return job
