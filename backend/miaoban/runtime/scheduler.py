import asyncio
import time
from datetime import datetime, timezone

from langgraph.types import Command

from miaoban.agents import AgentManager, Context, _local_report
from miaoban.agents.evaluator import ExecutionEvaluator, RepairableValidationError
from miaoban.infra.store import Store
from miaoban.runtime.approval import approval_reason
from miaoban.runtime.budget import Budget, BudgetExceeded
from miaoban.runtime.checkpoint import AccountCheckpoints
from miaoban.runtime.idempotency import UncertainCall
from miaoban.runtime.loop import build_job_graph
from miaoban.runtime.policy import validate_plan
from miaoban.runtime.retry import within_step_timeout
from miaoban.runtime.state import Job, JobState, Plan, Step
from miaoban.runtime.telemetry import RunCost, RunJournal, run_cost


class StepFailed(RuntimeError):
    """Carries only a safe, predefined message across graph boundaries."""


class TaskScheduler:
    """Project LangGraph workflow progress to the existing Job/Step contract."""

    def __init__(self, store: Store, manager: AgentManager, make_context, concurrency: int = 2,
                 *, checkpoints=None, account_id="_legacy", max_retries=1, max_steps=32):
        self.store, self.manager, self.make_context = store, manager, make_context
        self.checkpoints = checkpoints or AccountCheckpoints(store.path.parent)
        self.account_id = account_id
        self.max_retries = min(max(max_retries, 0), 2)
        self.budget = Budget(store, steps=max_steps)
        self.semaphore = asyncio.Semaphore(concurrency)
        self.evaluator = ExecutionEvaluator()
        self.journal = RunJournal(store)
        with store._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS approved_jobs(job_id TEXT PRIMARY KEY)")
        from miaoban.tools.gateway import ToolGateway
        from miaoban.tools.mcp import MCPClientManager
        from miaoban.tools.registry import SkillRegistry
        self.gateway = ToolGateway(SkillRegistry(), MCPClientManager())
        self.events = self.travel = None
        self.running: dict[str, asyncio.Task] = {}
        self.closing = False

    def record_approval(self, job_id):
        with self.store._db() as db:
            db.execute("INSERT OR IGNORE INTO approved_jobs VALUES (?)", (job_id,))
            self.journal.audit.append(db, job_id, "approval_granted")

    def step_authorization(self, job, step):
        if step.action not in {"edit", "plan_travel", "transcribe"}:
            return {}
        settings = self.make_context(job.id).settings
        if not approval_reason(job, settings):
            return {}
        with self.store._db() as db:
            approved = db.execute("SELECT 1 FROM approved_jobs WHERE job_id=?", (job.id,)).fetchone()
        return {"permission": "write", "confirmed": approved is not None}

    def require_job(self, job_id):
        if (job := self.store.job(job_id)) is None:
            raise KeyError(job_id)
        return job

    def _check_usage_policy(self):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self.store._db() as db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage_policy'"
            ).fetchone()
            if not exists:
                return
            row = db.execute("SELECT daily_job_limit FROM usage_policy WHERE id=1").fetchone()
            if not row:
                return
            count_row = db.execute(
                "SELECT COUNT(*) AS cnt FROM jobs WHERE updated_at LIKE ?", (f"{today}%",)
            ).fetchone()
            if count_row and count_row["cnt"] >= row["daily_job_limit"]:
                raise BudgetExceeded("今日任务数已达配额上限，可在「用量与审计」调整")

    def submit(self, kind: str, plan: Plan, *, provider="native", fallback_reason=None, route=None) -> Job:
        self._check_usage_policy()
        self.budget.check_plan(plan.steps)
        validate_plan(plan)
        job = Job(kind=kind, steps=plan.steps)
        self._save(job)
        self.journal.event(job.id, "run_started", state=job.state)
        self.journal.event(job.id, "route_decided", route=route or kind, provider=provider)
        self.journal.trace(job.id, route or kind, provider, fallback_reason, 0, 0, None, job.state)
        self.running[job.id] = asyncio.create_task(self._run(job.id))
        return job

    def validate_job(self, job_id):
        job = self.require_job(job_id)
        self.budget.check_plan(job.steps)
        validate_plan(Plan(steps=job.steps))
        for step in job.steps:
            if step.action == "inspect_image":
                media = self.store.get_media(step.input["media_id"])
                if not media or media["kind"] != "photo":
                    raise StepFailed("照片不存在")

    @staticmethod
    def _step(job, step_id):
        return next(step for step in job.steps if step.step_id == step_id)

    def _inputs(self, job, step):
        dependencies = [s for s in job.steps if s.step_id in step.dependencies and s.result]
        payload = dict(step.input)
        if step.action == "collage":
            by_id = {s.step_id: s.result for s in dependencies}
            payload["edits"] = [by_id[name] for name in step.dependencies]
        elif step.action == "report":
            if source := next((s.result for s in dependencies if s.action == "transcribe"), None):
                payload["transcript"] = source.get("transcript")
                payload["segments"] = source.get("segments", [])
        elif step.action == "extract":
            if report := next((s.result for s in dependencies if s.action == "report"), None):
                payload["grounded"] = any(s.input.get("kind") == "medical" for s in dependencies
                                          if s.action == "report")
                payload["text"] = "\n".join(filter(None, [report.get("summary", ""),
                                      *(item for item in report.get("actions", []) if isinstance(item, str))]))
        elif step.action in ("compose_narrative", "render_chronicle"):
            if dependencies:
                payload.update(dependencies[-1].result)
        return payload

    def _context(self, job, step) -> Context:
        identifier = job.id if job.kind != "compound" else f"{job.id}-{step.step_id.split('_', 1)[0]}"
        return self.make_context(identifier)

    def _update_step(self, job_id, step_id, **fields):
        job = self.require_job(job_id)
        step = self._step(job, step_id)
        for name, value in fields.items():
            setattr(step, name, value)
        job.progress = 100 * sum(s.status == JobState.succeeded for s in job.steps) // len(job.steps)
        self._save(job)

    async def run_step(self, job_id, step_id, emit):
        async with self.semaphore:
            job = self.require_job(job_id)
            step = self._step(job, step_id)
            if step.status == JobState.succeeded:
                return {"step_results": {step_id: "verified"}, "feedback": {step_id: ""}}
            self._update_step(job_id, step_id, status=JobState.running, error=None,
                              started_at=datetime.now(timezone.utc))
            emit({"type": "step_started", "step_id": step_id, "action": step.action})
            context, payload = self._context(job, step), self._inputs(job, step)
            try:
                async def execute():
                    if step.action == "plan_travel":
                        return await self._travel_step(job, step, payload)
                    return await self.manager.get(step.agent_id).execute(step.action, payload, context)
                invocation = self.gateway.execute_plan_step(step, self.account_id, execute, **self.step_authorization(job, step))
                with self.journal.calls.scope(job_id, step_id):
                    result = await within_step_timeout(step.action, invocation)
                return await self._verified(job, step, context, payload, result, emit)
            except (BudgetExceeded, UncertainCall) as exc:
                self._step_failed(job_id, step, str(exc))
            except RepairableValidationError as exc:
                if step.retry_count < self.max_retries:
                    self._update_step(job_id, step_id, status=JobState.queued, error=None)
                    return {"feedback": {step_id: exc.code}}
                self._step_failed(job_id, step, "产物未通过校验")
            except Exception:
                self._step_failed(job_id, step)

    async def _verified(self, job, step, context, inputs, result, emit):
        verified = self.evaluator.validate(step, result, context, inputs)
        if step.action == "report":
            from miaoban.context.memory import extract_report_facts
            context.store.save_report(context.job_id, inputs["kind"], inputs["recording_id"], result)
            evidence = _local_report(inputs["kind"], inputs["transcript"])
            context.store.add_memory(context.job_id, "report",
                f"{evidence['title']} {evidence['summary']}", context.job_id,
                datetime.now(timezone.utc).isoformat(), replace_existing=True)
        self._update_step(job.id, step.step_id, verification=verified, result=result,
                          status=JobState.succeeded, error=None, finished_at=datetime.now(timezone.utc))
        if step.action == "report":
            await extract_report_facts(context.store, context.job_id)
        emit({"type": "step_verified", "step_id": step.step_id, "action": step.action})
        if step.action == "event":
            emit({"type": "expression_event", "step_id": step.step_id, "expression_id": result["expression_id"]})
        return {"step_results": {step.step_id: "verified"},
                "verifications": {step.step_id: verified["check"]}, "feedback": {step.step_id: ""}}

    def _step_failed(self, job_id, step, reason=None):
        reason = reason or {"transcribe": "录音转写失败", "edit": "图片生成失败",
                            "report": "录音报告生成失败"}.get(step.action, "任务步骤执行失败")
        self._update_step(job_id, step.step_id, status=JobState.failed, error=reason,
                          finished_at=datetime.now(timezone.utc))
        raise StepFailed(reason) from None

    async def _travel_step(self, job, step, payload):
        from miaoban.tools.gateway import ToolContext

        context = ToolContext(self.account_id, job.id, confirmed=self.step_authorization(job, step).get("confirmed", False))
        plan_id = step.run_ref
        if not plan_id:
            value = await self.gateway.execute("native:travel_plan", payload, context)
            if not value.success or not value.data.get("job_id"):
                raise StepFailed("未能提交旅行规划")
            plan_id = value.data["job_id"]
            self._update_step(job.id, step.step_id, run_ref=plan_id)
        elif self.travel.get(plan_id)["state"] in {"failed", "cancelled"}:
            await self.travel.resume(plan_id, context)
        task = self.travel.running.get(plan_id)
        try:
            if task is not None:
                await asyncio.shield(task)
        except asyncio.CancelledError:
            await self.travel.cancel(plan_id)
            raise
        plan = self.travel.get(plan_id)
        if plan["state"] != "completed":
            raise StepFailed("旅行规划未完成")
        return {"plan_id": plan_id, "state": "completed"}

    async def repair_steps(self, job_id, feedback, emit):
        updates = {"step_results": {}, "verifications": {}, "feedback": {}, "retry_counts": {}}
        for step_id, code in feedback.items():
            if not code:
                continue
            job = self.require_job(job_id)
            step = self._step(job, step_id)
            if step.status == JobState.succeeded:
                updates["feedback"][step_id] = ""
                continue
            retry = step.retry_count + 1
            if retry > self.max_retries:
                self._step_failed(job_id, step, "产物未通过校验")
            self._update_step(job_id, step_id, retry_count=retry)
            emit({"type": "step_retrying", "step_id": step_id, "code": code, "retry": retry})
            context, inputs = self._context(job, step), self._inputs(job, step)
            try:
                async def repair():
                    return await self.evaluator.repair(step, inputs, context)
                with self.journal.calls.scope(job_id, f"{step_id}:repair:{retry}"):
                    invocation = self.gateway.execute_plan_step(step, self.account_id, repair, **self.step_authorization(job, step))
                    result = await within_step_timeout(step.action, invocation)
                verified = await self._verified(job, step, context, inputs, result, emit)
                for name, value in verified.items():
                    updates[name].update(value)
                updates["retry_counts"][step_id] = retry
            except (BudgetExceeded, UncertainCall) as exc:
                self._step_failed(job_id, step, str(exc))
            except RepairableValidationError as exc:
                if retry >= self.max_retries:
                    self._step_failed(job_id, step, "修复后仍未通过校验")
                updates["feedback"][step_id] = exc.code
            except Exception:
                self._step_failed(job_id, step, "产物修复失败")
        return updates

    async def _run(self, job_id, approval=None, resume=False):
        started = time.monotonic()
        cost = RunCost()
        meter = run_cost.set(cost)
        job = self.require_job(job_id)
        job.state, job.error = JobState.running, None
        self._save(job)
        self.journal.event(job_id, "state_delta", state=job.state, progress=job.progress)
        try:
            async with self.checkpoints.session() as saver:
                graph = build_job_graph(self, saver)
                config = {"configurable": {"thread_id": job_id},
                          "recursion_limit": 150, "callbacks": []}
                saved = await graph.aget_state(config) if resume else None
                if saved and saved.interrupts and approval is None:
                    input_state = None
                elif saved and saved.interrupts:
                    input_state = Command(resume=approval)
                elif saved and saved.next:
                    input_state = None
                elif saved and (saved.values.get("final_result") or saved.values.get("error")):
                    input_state = None
                else:
                    input_state = {"job_id": job_id, "kind": job.kind,
                                   "account_id": self.store.path.parent.name,
                                   "payload": {"plan_ref": job_id}}
                if not (saved and input_state is None and (saved.interrupts or not saved.next)):
                    async for mode, part in graph.astream(input_state, config,
                                           stream_mode=["updates", "custom"], durability="sync"):
                        if mode == "custom":
                            data = dict(part)
                            await self._publish(job_id, data.pop("type"), **data)
                        if mode == "updates" and any(key != "__interrupt__" for key in part):
                            projected = self.require_job(job_id)
                            await self._publish(job_id, "state_delta", state=projected.state,
                                                progress=projected.progress)
                snapshot = await graph.aget_state(config)
            job = self.require_job(job_id)
            if snapshot.interrupts:
                job.interrupt = snapshot.interrupts[0].value
                job.state = JobState.waiting_confirmation
                await self._publish(job_id, "interrupt_required", **job.interrupt)
            elif snapshot.values.get("error") == "declined":
                job.state, job.error = JobState.cancelled, "用户未批准生成"
            elif snapshot.values.get("final_result"):
                job.state, job.result = JobState.succeeded, self._result(job)
            else:
                raise StepFailed("任务未完成")
        except asyncio.CancelledError:
            job = self.require_job(job_id)
            if self.closing:
                job.state, job.error = JobState.failed, "服务停止中断；请显式恢复任务"
            else:
                job.state, job.error = JobState.cancelled, "用户已取消"
        except Exception as exc:
            job = self.require_job(job_id)
            job.state = JobState.failed
            job.error = str(exc) if isinstance(exc, StepFailed) else "任务执行失败；可从任务中心恢复"
        finally:
            run_cost.reset(meter)
            if job.state != JobState.waiting_confirmation:
                job.interrupt = None
            self._save(job)
            self.journal.finish(job, int((time.monotonic() - started) * 1000), cost.estimate)
            if job.state != JobState.waiting_confirmation:
                await self._publish(job_id, "run_completed" if job.state in
                                    {JobState.succeeded, JobState.cancelled} else "run_failed",
                                    state=job.state, progress=job.progress)
            self.running.pop(job_id, None)

    @staticmethod
    def _result(job):
        if job.kind == "compound":
            return {"results": [{"step_id": step.step_id, "action": step.action,
                                  "result": step.result} for step in job.steps
                                 if step.action not in ("inspect_image", "transcribe", "edit")]}
        selected = {"comic": "collage", "report": "report", "report_text": "report"}.get(job.kind)
        return next((s.result for s in job.steps if s.step_id == selected), job.steps[-1].result)

    async def _publish(self, job_id, event_type, **data):
        self.journal.event(job_id, event_type, **data)
        if self.events:
            await self.events.publish(event_type, {"job_id": job_id, **data})

    def _save(self, job: Job):
        job.updated_at = datetime.now(timezone.utc)
        self.store.save_job(job)

    def apply_overrides(self, job_id, overrides):
        from miaoban.agents.comic_art import LAYOUTS, validate_captions
        if not overrides:
            return
        job = self.require_job(job_id)
        collages = [s for s in job.steps if s.action == "collage"]
        if set(overrides) - {"style", "layout", "captions"} or len(collages) != 1:
            raise ValueError("仅可修改单个漫画的画风、排版或配文")
        style = overrides.get("style")
        if "style" in overrides and (not isinstance(style, str) or not 1 <= len(style.strip()) <= 40):
            raise ValueError("无效画风")
        if "layout" in overrides and (not isinstance(overrides["layout"], str) or overrides["layout"] not in LAYOUTS):
            raise ValueError("不支持的漫画排版")
        if "captions" in overrides:
            overrides = dict(overrides)
            overrides["captions"] = validate_captions(overrides["captions"], len(collages[0].dependencies))
        for step in job.steps:
            if step.action == "edit" and style:
                step.input["style"] = style
        if "layout" in overrides:
            collages[0].input["layout"] = overrides["layout"]
            collages[0].input["anchors"] = None
        if "captions" in overrides:
            collages[0].input["captions"] = overrides["captions"]
        self._save(job)

    def cancel(self, job_id: str) -> Job:
        job = self.require_job(job_id)
        task = self.running.get(job_id)
        if task and not task.done():
            task.cancel()
        elif job.state == JobState.waiting_confirmation:
            job.state, job.error, job.interrupt = JobState.cancelled, "用户已取消", None
            self._save(job)
            self.journal.event(job.id, "run_completed", state=job.state, progress=job.progress)
        return job

    def resume(self, job_id, *, approved=None, overrides=None, answer=None):
        job = self.require_job(job_id)
        if job_id in self.running or job.state not in {JobState.failed, JobState.waiting_confirmation}:
            raise ValueError("任务不在可恢复状态")
        waiting = job.state == JobState.waiting_confirmation
        if waiting and approved is None:
            raise ValueError("请明确批准或拒绝")
        if overrides and (not waiting or approved is not True):
            raise ValueError("仅能在批准时调整预览")
        # Keep private style and caption overrides out of the LangGraph Command/checkpoint.
        if overrides:
            self.apply_overrides(job_id, overrides)
            job = self.require_job(job_id)
        approval = (
            {"approved": approved, **({"answer": answer} if answer is not None else {})}
            if waiting
            else None
        )
        self.running[job_id] = asyncio.create_task(self._run(job_id, approval=approval, resume=True))
        return job

    def retry(self, job_id: str) -> Job:
        original = self.require_job(job_id)
        if original.state not in (JobState.failed, JobState.cancelled):
            raise ValueError("只能重试失败或取消的任务")
        steps = [Step(step_id=s.step_id, agent_id=s.agent_id, action=s.action,
                      input=s.input, dependencies=s.dependencies) for s in original.steps]
        return self.submit(original.kind, Plan(steps=steps))

    def recover_interrupted(self):
        with self.store._db() as db:
            rows = db.execute("SELECT data FROM jobs WHERE state IN ('queued','running')").fetchall()
        for row in rows:
            job = Job.model_validate_json(row[0])
            job.state = JobState.failed
            job.error = "服务重启中断；请显式恢复任务"
            self._save(job)
            self.journal.event(job.id, "run_failed", state=job.state, reason="interrupted")
