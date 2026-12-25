import asyncio
import json
from pathlib import Path

from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from miaoban.runtime.state import RunRequest

from .schemas import JobResumeRequest


def register_jobs(app, authorized, harness, planner, runtime_context, scheduler, settings, store, submit):
    @app.post("/api/v1/agent/run", dependencies=[Depends(authorized)])
    async def run_agent(request: RunRequest):
        if request.kind == "auto":
            instruction = str(request.input.get("instruction", ""))
            if not instruction.strip() or len(instruction) > 4000:
                raise ValueError("请填写有效任务指令")
            decision = await harness.decision.decide(instruction)
            kind, plan = planner.plan_complex(decision, instruction, request.input)
            if len(plan.steps) > settings.harness_max_steps:
                raise ValueError("Agent 计划步骤过多")
            return scheduler.submit(kind, plan, provider=decision.provider,
                                    fallback_reason=decision.error, route=decision.route)
        return submit(request.kind, request.input)

    @app.get("/api/v1/agent/jobs", dependencies=[Depends(authorized)])
    async def jobs():
        return store.jobs()

    @app.get("/api/v1/agent/jobs/{job_id}", dependencies=[Depends(authorized)])
    async def job(job_id: str):
        value = store.job(job_id)
        if not value:
            raise HTTPException(404, "任务不存在")
        return value

    @app.post("/api/v1/agent/jobs/{job_id}/cancel", dependencies=[Depends(authorized)])
    async def cancel(job_id: str):
        try:
            return scheduler.cancel(job_id)
        except KeyError:
            raise HTTPException(404, "任务不存在")

    @app.post("/api/v1/agent/jobs/{job_id}/retry", dependencies=[Depends(authorized)])
    async def retry(job_id: str):
        try:
            return scheduler.retry(job_id)
        except KeyError:
            raise HTTPException(404, "任务不存在")

    @app.post("/api/v1/agent/jobs/{job_id}/resume", dependencies=[Depends(authorized)])
    async def resume_job(job_id: str, request: JobResumeRequest | None = None):
        request = request or JobResumeRequest()
        try:
            return scheduler.resume(job_id, approved=request.approved, overrides=request.overrides)
        except KeyError:
            raise HTTPException(404, "任务不存在") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post("/api/v1/agent/jobs/{job_id}/answer", dependencies=[Depends(authorized)])
    async def answer_question(job_id: str, body: dict):
        """响应 AskUserQuestion 中途提问中断，携带用户选择恢复 LangGraph Checkpoint。"""
        answer = str(body.get("answer") or "").strip()
        approved = body.get("approved", True)
        try:
            return scheduler.resume(
                job_id,
                approved=bool(approved),
                overrides=None,
                answer=answer or None,
            )
        except KeyError:
            raise HTTPException(404, "任务不存在") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.get("/api/v1/agent/jobs/{job_id}/events", dependencies=[Depends(authorized)])
    async def job_events(job_id: str, request: Request,
                         after: int = 0, last_event_id: str | None = Header(default=None)):
        rt = runtime_context.get()
        if rt is None:
            raise HTTPException(401, "请先登录")
        is_agent_job = rt.store.job(job_id) is not None
        if not is_agent_job:
            try:
                rt.travel.get(job_id)
            except KeyError:
                raise HTTPException(404, "任务不存在") from None
        if last_event_id:
            try:
                after = max(after, int(last_event_id))
            except ValueError:
                raise HTTPException(400, "无效的事件游标") from None

        async def stream():
            cursor = max(0, after)
            ticks = 0
            while not await request.is_disconnected():
                page = rt.scheduler.journal.events(job_id, cursor)
                for cursor, event_type, data in page:
                    event = json.dumps({"type": event_type, "job_id": job_id, **data}, ensure_ascii=False)
                    yield f"id: {cursor}\nevent: {event_type}\ndata: {event}\n\n"
                if len(page) >= 100:
                    continue
                if is_agent_job:
                    projected = rt.store.job(job_id)
                    state = projected.state if projected else "cancelled"
                else:
                    try:
                        state = rt.travel.get(job_id)["state"]
                    except KeyError:
                        state = "cancelled"
                if not page and state in {"succeeded", "completed", "failed", "cancelled", "waiting_confirmation"}:
                    return
                if ticks % 60 == 0 and not page:
                    yield ": keep-alive\n\n"
                ticks += 1
                await asyncio.sleep(0.25)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/v1/agent/jobs/{job_id}/file", dependencies=[Depends(authorized)])
    async def job_file(job_id: str, step_id: str = "collage"):
        value = store.job(job_id)
        if not value:
            raise HTTPException(404, "任务不存在")
        step = next((s for s in value.steps if s.step_id == step_id), None)
        if not step or not step.result or not step.result.get("path"):
            raise HTTPException(404, "结果文件尚不可用")
        path = Path(step.result["path"]).resolve()
        if not path.is_relative_to(settings.data_dir) or not path.is_file():
            raise HTTPException(404, "结果文件不存在")
        return FileResponse(path)
