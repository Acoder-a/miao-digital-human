


from miaoban.agents.manager import BaseAgent


class SupervisorAgent(BaseAgent):
    """监督端只汇总已完成步骤，不直接执行外部工具。"""
    agent_id = "supervisor"
    capabilities = ("route", "plan")
    prompt_file = "supervisor.md"

    async def execute(self, action, payload, context):
        if action != "summarize":
            raise ValueError("不支持的监督动作")
        return {"completed_steps": payload.get("completed_steps", [])}
