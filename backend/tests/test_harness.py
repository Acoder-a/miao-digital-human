import asyncio
from dataclasses import replace

import httpx
import pytest

from miaoban.config import Settings
from miaoban.engine import TaskPlanner
from miaoban.harness import validate_plan
from miaoban.jev import JevRouter
from miaoban.miaoharness.decision import (DecisionProviderManager, DecisionResult,
    JevDecisionProvider, MockDecisionProvider, RuleBasedDecisionProvider, parse_jev_response)
from miaoban.miaoharness.gateway import ToolContext, ToolGateway
from miaoban.miaoharness.mcp import MCPClientManager
from miaoban.miaoharness.skills import build_native_skills
from miaoban.schemas import Plan, Step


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


def _jev_settings():
    return replace(Settings.from_env(), jev_enabled=True,
                   jev_gateway_api_key="mock-key", jev_model="bocha-jev-v1")


def test_jev_router_uses_short_redacted_instruction_and_confidence_gate():
    seen = []

    def responder(request):
        seen.append(request)
        assert request.headers["Authorization"] == "Bearer mock-key"
        body = __import__("json").loads(request.content)
        assert body["state"] == "把这段话里的待办提取出来"
        assert body["model"] == "bocha-jev-v1"
        return httpx.Response(200, json={"answers": {"route": {
            "type": "choice", "choice": "reminder", "confidence": 0.92,
        }}})

    router = JevRouter(_jev_settings(), httpx.MockTransport(responder))
    assert asyncio.run(router.route("把这段话里的待办提取出来")) == "extract"
    assert len(seen) == 1


def test_jev_failure_and_low_confidence_fall_back():
    def low(request):
        return httpx.Response(200, json={"answers": {"route": {
            "choice": "memory_search", "confidence": 0.4,
        }}})

    async def run():
        assert await JevRouter(_jev_settings(), httpx.MockTransport(low)).route("查记忆") == "memory"
        assert await JevRouter(_jev_settings(), httpx.MockTransport(
            lambda request: httpx.Response(503))).route("查记忆") == "memory"
    asyncio.run(run())


def test_jev_parser_rejects_mismatched_model_and_keeps_noul_separate():
    with pytest.raises(ValueError):
        parse_jev_response({"model": "other", "answers": {}}, "bocha-jev-v1")
    result = parse_jev_response({"answers": {
        "route": {"choice": "chat", "confidence": 0.91},
        "explicit_action": {"value": False, "probability": 0.74},
    }}, "bocha-jev-v1")
    assert result.confidence == 0.91
    assert result.additional_judgments["explicit_action"]["probability"] == 0.74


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
