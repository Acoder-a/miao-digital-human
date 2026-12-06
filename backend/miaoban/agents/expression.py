


from miaoban.agents.manager import BaseAgent


class ExpressionAgent(BaseAgent):
    """把任务生命周期事件映射到有限的表情资源。"""
    agent_id = "expression"
    capabilities = ("expression",)
    prompt_file = "expression.md"
    events = {"idle": "smile", "thinking": "ponder", "listening": "leisure",
              "success": "laugh", "failure": "question", "comfort": "peaceful"}

    async def execute(self, action, payload, context):
        if action != "event":
            raise ValueError("不支持的表情动作")
        event = payload["event"]
        return {"expression_id": self.events.get(event, "smile"),
                "duration_ms": 4000 if event != "idle" else 0}
