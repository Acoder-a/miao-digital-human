"""自主定时 Agent 任务 HTTP 接口（支持每日/每周/单次定时与立即执行）。"""
from __future__ import annotations

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from miaoban.runtime.scheduled_tasks import execute_scheduled_task


class ScheduledTaskCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    action_kind: str = Field(default="video_digest_summary")
    prompt: str = Field(default="", max_length=1000)
    schedule_kind: str = Field(default="daily")
    time_hhmm: str = Field(default="22:00", max_length=8)
    weekdays: list[int] = Field(default_factory=list)
    run_at: str | None = None
    enabled: bool = True


class ScheduledTaskUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    action_kind: str | None = None
    prompt: str | None = Field(default=None, max_length=1000)
    schedule_kind: str | None = None
    time_hhmm: str | None = Field(default=None, max_length=8)
    weekdays: list[int] | None = None
    run_at: str | None = None
    enabled: bool | None = None


def register_scheduled_tasks(app, authorized, runtime_context):
    def _rt():
        rt = runtime_context.get()
        if rt is None:
            raise HTTPException(401, "请先登录")
        return rt

    @app.get("/api/v1/scheduled-tasks", dependencies=[Depends(authorized)])
    async def list_scheduled_tasks():
        return {"items": _rt().scheduled_tasks.list_tasks()}

    @app.post("/api/v1/scheduled-tasks", dependencies=[Depends(authorized)])
    async def create_scheduled_task(request: ScheduledTaskCreate):
        return _rt().scheduled_tasks.create_task(**request.model_dump())

    @app.patch("/api/v1/scheduled-tasks/{task_id}", dependencies=[Depends(authorized)])
    async def update_scheduled_task(task_id: str, request: ScheduledTaskUpdate):
        patch = {k: v for k, v in request.model_dump().items() if v is not None}
        try:
            return _rt().scheduled_tasks.update_task(task_id, patch)
        except KeyError:
            raise HTTPException(404, "定时任务不存在") from None

    @app.delete("/api/v1/scheduled-tasks/{task_id}", dependencies=[Depends(authorized)])
    async def delete_scheduled_task(task_id: str):
        if not _rt().scheduled_tasks.delete_task(task_id):
            raise HTTPException(404, "定时任务不存在")
        return {"deleted": True, "id": task_id}

    @app.post("/api/v1/scheduled-tasks/{task_id}/run-now", dependencies=[Depends(authorized)])
    async def run_scheduled_task_now(task_id: str):
        rt = _rt()
        task = rt.scheduled_tasks.get_task(task_id)
        if task is None:
            raise HTTPException(404, "定时任务不存在")
        execution = await execute_scheduled_task(rt, task, trigger_source="manual")
        return {"task": rt.scheduled_tasks.get_task(task_id), "execution": execution}

    @app.get("/api/v1/scheduled-tasks/{task_id}/executions", dependencies=[Depends(authorized)])
    async def list_scheduled_executions(task_id: str, limit: int = 20):
        rt = _rt()
        if rt.scheduled_tasks.get_task(task_id) is None:
            raise HTTPException(404, "定时任务不存在")
        return {"items": rt.scheduled_tasks.executions(task_id, limit=limit)}
