from typing import Any

from miaoban.runtime.policy import validate_plan
from miaoban.runtime.state import Plan, Step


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
        if kind == "travel":
            from miaoban.agents.travel.models import TravelRequest
            return Plan(steps=[Step(step_id="travel", agent_id="travel", action="plan_travel",
                                   input=TravelRequest.model_validate(payload).model_dump(mode="json"))])
        if kind == "chronicle":
            return Plan(steps=[
                Step(step_id="sources", agent_id="chronicle", action="collect_sources", input=payload),
                Step(step_id="narrative", agent_id="chronicle", action="compose_narrative", dependencies=["sources"]),
                Step(step_id="chronicle", agent_id="chronicle", action="render_chronicle", dependencies=["narrative"]),
            ])
        if kind == "sandbox":
            return Plan(steps=[
                Step(step_id="workspace", agent_id="sandbox", action="workspace_task", input=payload),
            ])
        raise ValueError("未注册的任务类型")

    def plan_complex(self, decision, instruction: str, payload: dict[str, Any]) -> tuple[str, Plan]:
        """Only server-owned templates can turn a routing decision into steps."""
        from miaoban.agents.router import ROUTE_TO_JOB

        def subplan(route, intent):
            inputs = dict(payload)
            kind = ROUTE_TO_JOB.get(route)
            if route == "expression":
                return Plan(steps=[Step(step_id="expression", agent_id="expression", action="event",
                                        input={"event": "success"})])
            if route == "travel_plan":
                return self.plan("travel", {"text": intent, **inputs})
            if kind == "report" and not inputs.get("recording_id"):
                raise ValueError("请先选择已上传的录音")
            if kind == "memory":
                inputs["question"] = intent[:1000]
            if kind == "extract":
                inputs["text"] = intent[:4000]
            if kind is None:
                raise ValueError("当前指令没有可执行的任务")
            return self.plan(kind, inputs)

        if not instruction.strip():
            raise ValueError("请填写任务指令")
        if decision.needs_clarification:
            raise ValueError("需要补充任务信息，请确认所用素材和目标")
        if not decision.is_compound:
            plan = subplan(decision.route, instruction)
            validate_plan(plan)
            return ROUTE_TO_JOB.get(decision.route, "travel" if decision.route == "travel_plan" else "expression"), plan

        tasks = decision.sub_tasks
        if not 2 <= len(tasks) <= 3:
            raise ValueError("仅支持二至三个组合任务")
        plans = [subplan(task["route"], task["intent"]) for task in tasks]
        steps = []
        for index, plan in enumerate(plans):
            upstream = []
            for dependency in tasks[index].get("depends_on", []):
                if not isinstance(dependency, int) or isinstance(dependency, bool) or not 0 <= dependency < len(plans):
                    raise ValueError("组合任务依赖无效")
                upstream.extend(f"g{dependency}_{step.step_id}" for step in plans[dependency].steps)
            for step in plan.steps:
                dependencies = ([f"g{index}_{dep}" for dep in step.dependencies]
                                if step.dependencies else upstream)
                steps.append(step.model_copy(update={"step_id": f"g{index}_{step.step_id}",
                                                      "dependencies": dependencies}))
        plan = Plan(steps=steps)
        validate_plan(plan)
        return "compound", plan

