"""将 Jev 决策结果适配到既有 /agent/run 自动路由接口。"""

from .config import Settings
from .miaoharness.decision import (ROUTE_TO_JOB, JevDecisionProvider,
                                   DecisionProviderManager, RuleBasedDecisionProvider)


class JevRouter:
    """Jev 不可用时改用规则判断，最终只返回已注册任务类型。"""
    def __init__(self, settings: Settings | None = None, transport=None):
        self.settings = settings or Settings.from_env()
        self.manager = DecisionProviderManager(
            JevDecisionProvider(self.settings, transport), RuleBasedDecisionProvider(),
            self.settings.jev_confidence_threshold)

    async def route(self, instruction: str) -> str | None:
        if not instruction.strip():
            return None
        decision = await self.manager.decide(instruction)
        return ROUTE_TO_JOB.get(decision.route)
