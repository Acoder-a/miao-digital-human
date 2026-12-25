"""现有 Agent 的执行规则，与模型供应商无关。

模型可以建议任务路由，但不能虚构 Agent、工具、动作或依赖关系。
"""

from miaoban.runtime.state import Plan

ALLOWED_ACTIONS = {
    "media": {"inspect_image"},
    "comic": {"edit", "collage"},
    "recording": {"transcribe", "report"},
    "task": {"extract"},
    "memory": {"search"},
    "expression": {"event"},
    "travel": {"plan_travel"},
    "chronicle": {"collect_sources", "compose_narrative", "render_chronicle"},
    "sandbox": {"workspace_task"},
}


def validate_plan(plan: Plan) -> None:
    """检查步骤数、动作白名单及依赖图，入队前拒绝循环依赖。"""
    if not 1 <= len(plan.steps) <= 32:
        raise ValueError("Agent 计划步骤数无效")
    by_id = {step.step_id: step for step in plan.steps}
    if len(by_id) != len(plan.steps):
        raise ValueError("Agent 计划存在重复步骤")
    for step in plan.steps:
        if step.action not in ALLOWED_ACTIONS.get(step.agent_id, set()):
            raise ValueError("Agent 计划包含未授权动作")
        if len(set(step.dependencies)) != len(step.dependencies):
            raise ValueError("Agent 计划存在重复依赖")
        if any(dep not in by_id for dep in step.dependencies):
            raise ValueError("Agent 计划依赖不存在")

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(step_id: str) -> None:
        if step_id in visiting:
            raise ValueError("Agent 计划存在循环依赖")
        if step_id in visited:
            return
        visiting.add(step_id)
        for dependency in by_id[step_id].dependencies:
            visit(dependency)
        visiting.remove(step_id)
        visited.add(step_id)

    for step_id in by_id:
        visit(step_id)


class PolicyEngine:
    """读操作需有账户；写操作还需用户确认，模型判断不能代替授权。"""
    def authorize(self, *, account_id: str, permission: str, confirmed: bool) -> bool:
        if not account_id:
            return False
        return permission == "read" or (permission == "write" and confirmed)

