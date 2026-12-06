import asyncio

import pytest

from miaoban.agents.planner import TaskPlanner
from miaoban.runtime.policy import validate_plan
from miaoban.agents.router import (DecisionProviderManager, DecisionResult,
    MockDecisionProvider, RuleBasedDecisionProvider)
from miaoban.tools.gateway import ToolContext, ToolGateway
from miaoban.tools.mcp import MCPClientManager
from miaoban.tools.registry import build_native_skills
from miaoban.runtime.state import Plan, Step


def test_planned_business_workflows_pass_harness():
    planner = TaskPlanner()
    for kind, payload in (
        ("comic", {"media_ids": ["a", "b"]}),
        ("report", {"recording_id": "r", "kind": "meeting"}),
        ("report_text", {"recording_id": "r", "kind": "meeting", "transcript": "会议原文"}),
        ("extract", {"text": "明天提交材料"}),
        ("memory", {"question": "上次说了什么"}),
    ):
        validate_plan(planner.plan(kind, payload))


@pytest.mark.parametrize("steps", [
    [Step(step_id="a", agent_id="comic", action="delete")],
    [Step(step_id="a", agent_id="comic", action="edit", dependencies=["missing"])],
    [Step(step_id="a", agent_id="comic", action="edit", dependencies=["b"]),
     Step(step_id="b", agent_id="comic", action="edit", dependencies=["a"])],
    [Step(step_id="a", agent_id="comic", action="edit"),
     Step(step_id="a", agent_id="comic", action="edit")],
])
def test_harness_rejects_unauthorized_or_unexecutable_plan(steps):
    with pytest.raises(ValueError):
        validate_plan(Plan(steps=steps))


def test_mock_decision_provider_and_permission_gate():
    async def run():
        manager = DecisionProviderManager(MockDecisionProvider(DecisionResult(
            "chat", 0.99, provider="mock")), RuleBasedDecisionProvider())
        assert (await manager.decide("今天天气如何")).provider == "mock"
        class Planner:
            def plan(self, *args): return Plan(steps=[])
        class Scheduler:
            def submit(self, *args): raise AssertionError("must not submit")
        class Store:
            def list_media(self): return []
        registry = build_native_skills(Planner(), Scheduler(), Store())
        gateway = ToolGateway(registry, MCPClientManager())
        denied = await gateway.execute("native:photo_search", {"query": ""},
                                       ToolContext("", "session"))
        assert denied.error_code == "CONFIRMATION_REQUIRED"
    asyncio.run(run())
