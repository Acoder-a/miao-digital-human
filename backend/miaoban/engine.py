import asyncio
from datetime import datetime, timezone
from typing import Any

from .agents import AgentManager, Context
from .evaluator import ExecutionEvaluator
from .harness import validate_plan
from .jev import JevRouter
from .schemas import AgentMessage, Job, JobState, Plan, Step
from .store import Store


class TaskPlanner:
    """关键业务采用固定步骤，确保模型不能直接编造执行计划。"""

    def plan(self, kind: str, payload: dict[str, Any]) -> Plan:
        """将漫画、录音报告、待办和记忆请求拆成有依赖的步骤。"""
        if kind == "comic":
            media_ids = payload.get("media_ids", [])
            if not isinstance(media_ids, list) or not 1 <= len(media_ids) <= 9:
                raise ValueError("请选择1至9张已上传照片")
            steps = []
            for index, media_id in enumerate(media_ids):
                steps.append(Step(step_id=f"inspect_{index}", agent_id="media",
                                  action="inspect_image", input={"media_id": media_id}))
                steps.append(Step(step_id=f"edit_{index}", agent_id="comic",
                                  action="edit", input={"media_id": media_id, "style": payload.get("style", "清新日漫")},
                                  dependencies=[f"inspect_{index}"]))
            steps.append(Step(step_id="collage", agent_id="comic", action="collage",
                              input={"captions": payload.get("captions"), "layout": payload.get("layout", "auto"),
                                     "anchors": payload.get("anchors")},
                              dependencies=[f"edit_{i}" for i in range(len(media_ids))]))
            steps.append(Step(step_id="expression", agent_id="expression", action="event",
                              input={"event": "success"}, dependencies=["collage"]))
            return Plan(steps=steps)
        if kind == "report":
            if payload.get("kind") not in {"meeting", "medical", "class", "memo", "group"}:
                raise ValueError("不支持的报告类型")
            return Plan(steps=[
                Step(step_id="transcribe", agent_id="recording", action="transcribe",
                     input={"recording_id": payload["recording_id"]}),
                Step(step_id="report", agent_id="recording", action="report",
                     input={"kind": payload["kind"], "recording_id": payload["recording_id"]},
                     dependencies=["transcribe"]),
                Step(step_id="tasks", agent_id="task", action="extract",
                     input={"source_id": payload["recording_id"]}, dependencies=["report"]),
            ])
        if kind == "report_text":
            if payload.get("kind") not in {"meeting", "medical", "class", "memo", "group"}:
                raise ValueError("不支持的报告类型")
            if not isinstance(payload.get("transcript"), str) or not payload["transcript"].strip():
                raise ValueError("请提供真实原文")
            return Plan(steps=[
                Step(step_id="report", agent_id="recording", action="report", input=payload),
                Step(step_id="tasks", agent_id="task", action="extract",
                     input={"source_id": payload["recording_id"]}, dependencies=["report"]),
            ])
        if kind == "extract":
            return Plan(steps=[Step(step_id="extract", agent_id="task", action="extract", input=payload)])
        if kind == "memory":
            return Plan(steps=[Step(step_id="search", agent_id="memory", action="search", input=payload)])
        raise ValueError("未注册的任务类型")

    async def plan_complex(self, instruction: str, payload: dict[str, Any], llm, manager: AgentManager,
                           jev: JevRouter | None = None) -> tuple[str, Plan]:
        """先尝试 Jev 路由，再回退监督模型；最终仍走固定计划表。"""
        if not instruction.strip():
            raise ValueError("请填写任务指令")
        kind = await jev.route(instruction) if jev else None
        if kind is None:
            decision = await llm.json(llm.settings.flash, manager.get("supervisor").prompt(), instruction)
            kind = decision.get("kind")
        if kind not in {"comic", "report", "extract", "memory"}:
            raise ValueError("当前 Agent 无法执行该请求")
        checked = dict(payload)
        checked.pop("instruction", None)
        if kind == "memory":
            checked["question"] = instruction
        elif kind == "extract":
            checked["text"] = instruction
        return kind, self.plan(kind, checked)


class TaskScheduler:
    """按依赖执行任务并持久化每一步状态，限制并发和单步耗时。"""
    def __init__(self, store: Store, manager: AgentManager, make_context, concurrency: int = 2):
        self.store = store
        self.manager = manager
        self.make_context = make_context
        self.semaphore = asyncio.Semaphore(concurrency)
        self.evaluator = ExecutionEvaluator()
        self.running: dict[str, asyncio.Task] = {}

    def submit(self, kind: str, plan: Plan) -> Job:
        """先校验完整计划，再保存任务并启动后台协程。"""
        validate_plan(plan)
        job = Job(kind=kind, steps=plan.steps)
        self.store.save_job(job)
        self.running[job.id] = asyncio.create_task(self._run(job.id))
        return job

    async def _execute(self, job: Job, step: Step, completed: dict[str, dict]):
        """传递上游真实结果，执行后由校验器确认产物再标记成功。"""
        context: Context = self.make_context(job.id)
        payload = dict(step.input)
        if step.action == "collage":
            payload["edits"] = [completed[name] for name in step.dependencies]
        elif step.action == "report" and "transcribe" in completed:
            payload["transcript"] = completed["transcribe"].get("transcript")
            payload["segments"] = completed["transcribe"].get("segments", [])
        elif step.step_id == "tasks" and "report" in completed:
            report = completed["report"]
            excerpts = [str(report.get("summary", ""))]
            actions = report.get("actions", [])
            if isinstance(actions, list):
                excerpts.extend(str(item) for item in actions)
            payload["text"] = "\n".join(item for item in excerpts if item.strip())
        self.store.message(AgentMessage(task_id=job.id, sender="scheduler", receiver=step.agent_id,
                                        message_type="execute", payload={"step_id": step.step_id}))
        async with self.semaphore:
            step.status = JobState.running
            step.started_at = datetime.now(timezone.utc)
            self._save(job)
            result = await asyncio.wait_for(
                self.manager.get(step.agent_id).execute(step.action, payload, context),
                timeout=(600 if step.agent_id == "comic" and step.action == "edit"
                         else 21600 if step.action == "transcribe"
                         else 1800 if step.action == "report" else 180),
            )
        if not isinstance(result, dict):
            raise TypeError("Agent结果必须为JSON对象")
        step.verification = self.evaluator.validate(step, result, context)
        step.result = result
        step.status = JobState.succeeded
        step.finished_at = datetime.now(timezone.utc)
        self.store.message(AgentMessage(task_id=job.id, sender=step.agent_id, receiver="scheduler",
                                        message_type="result", payload={"step_id": step.step_id, "result": result}))
        self._save(job)
        return step.step_id, result

    async def _run(self, job_id: str):
        """逐层并行执行可运行步骤；任一失败即结束并保留错误状态。"""
        job = self.store.job(job_id)
        assert job is not None
        completed: dict[str, dict] = {}
        job.state = JobState.running
        self._save(job)
        try:
            while len(completed) < len(job.steps):
                ready = [step for step in job.steps if step.step_id not in completed and
                         all(dep in completed for dep in step.dependencies)]
                if not ready:
                    raise RuntimeError("任务依赖无法解析")
                results = await asyncio.gather(
                    *(self._execute(job, step, completed) for step in ready),
                    return_exceptions=True,
                )
                for step, item in zip(ready, results):
                    if isinstance(item, BaseException):
                        step.status = JobState.failed
                        step.error = str(item).split("\n")[0][:300]
                        step.finished_at = datetime.now(timezone.utc)
                        raise item
                    completed[item[0]] = item[1]
                job.progress = int(100 * len(completed) / len(job.steps))
                self._save(job)
            result_step = "collage" if job.kind == "comic" else (
                "report" if job.kind in ("report", "report_text") else job.steps[-1].step_id)
            job.result = completed[result_step]
            job.state = JobState.succeeded
        except asyncio.CancelledError:
            job.state = JobState.cancelled
            job.error = "用户已取消"
        except Exception as exc:
            job.state = JobState.failed
            job.error = str(exc).split("\n")[0][:300]
        finally:
            self._save(job)
            self.running.pop(job_id, None)

    def _save(self, job: Job):
        job.updated_at = datetime.now(timezone.utc)
        self.store.save_job(job)

    def cancel(self, job_id: str) -> Job:
        job = self.store.job(job_id)
        if not job:
            raise KeyError(job_id)
        task = self.running.get(job_id)
        if task and not task.done():
            task.cancel()
        return job

    def retry(self, job_id: str) -> Job:
        """失败或取消后创建新任务，不复用旧步骤的已运行状态。"""
        original = self.store.job(job_id)
        if not original:
            raise KeyError(job_id)
        if original.state not in (JobState.failed, JobState.cancelled):
            raise ValueError("只能重试失败或取消的任务")
        steps = [Step(step_id=s.step_id, agent_id=s.agent_id,
                      action=s.action, input=s.input, dependencies=s.dependencies)
                 for s in original.steps]
        return self.submit(original.kind, Plan(steps=steps))

    def recover_interrupted(self):
        """重启后标记中断任务，避免自动重放可能计费的模型调用。"""
        for job in self.store.jobs():
            if job.state in (JobState.running, JobState.queued):
                # 服务异常退出后只标记失败，不自动重放可能计费的模型调用。
                job.state = JobState.failed
                job.error = "服务重启中断；请检查已有产物后手动重试"
                self.store.save_job(job)
