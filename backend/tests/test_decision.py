import asyncio
import json
from dataclasses import replace

import httpx
import pytest

from miaoban.infra.config import Settings
from miaoban.agents.router import DecisionProviderManager, LLMDecisionProvider, RuleBasedDecisionProvider
from miaoban.models import LLMClient
from miaoban.infra.store import Store


def settings(root):
    return Settings("https://model.example.invalid/v1", "offline-test-key", "test-token",
                    root, "test-flash", "test-plus", "test-image")


def completion(proposal):
    return httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps(proposal)}}],
        "usage": {"prompt_tokens": 25, "completion_tokens": 10},
    })


def test_existing_llm_client_validates_redacted_compound_decision(tmp_path):
    def responder(request):
        payload = json.loads(request.content)
        assert payload["model"] == "test-flash"
        assert payload["messages"][1]["content"] == "先查记忆再提取待办，邮箱是[邮箱]，[已脱敏]"
        assert "sub_tasks" in payload["messages"][0]["content"]
        return completion({"route": "compound", "confidence": 0.95, "is_compound": True,
                           "sub_tasks": [
                               {"route": "memory_search", "intent": "查找复习计划"},
                               {"route": "reminder", "intent": "提取复习待办", "depends_on": [0]},
                           ], "affect_hint": "neutral"})

    async def run():
        llm = LLMClient(settings(tmp_path), Store(tmp_path / "db.sqlite"), httpx.MockTransport(responder))
        try:
            manager = DecisionProviderManager(LLMDecisionProvider(llm), RuleBasedDecisionProvider())
            result = await manager.decide("先查记忆再提取待办，邮箱是probe@example.invalid，令牌：abc")
            assert result.route == "compound"
            assert result.provider == "llm"
            assert result.is_compound
            assert result.sub_tasks[1]["depends_on"] == [0]
        finally:
            await llm.close()

    asyncio.run(run())


@pytest.mark.parametrize("proposal,error", [
    ({"route": "memory_search", "confidence": 0.60}, "low_confidence"),
    ({"route": "delete_account", "confidence": 1}, "invalid_decision"),
    ({"route": "reminder", "confidence": 1, "confirmed": True}, "invalid_decision"),
    ({"route": "chat", "confidence": "0.99"}, "invalid_decision"),
    ({"route": "chat", "confidence": True}, "invalid_decision"),
    ({"route": "compound", "confidence": 0.99, "is_compound": True, "sub_tasks": [
        {"route": "memory_search", "intent": "查记忆", "depends_on": [1]},
        {"route": "reminder", "intent": "做提醒", "depends_on": [0]},
    ]}, "invalid_decision"),
    ({"route": "compound", "confidence": 0.99, "is_compound": True, "sub_tasks": [
        {"route": "memory_search", "intent": "查记忆"},
        {"route": "reminder", "intent": "做提醒", "depends_on": [False]},
    ]}, "invalid_decision"),
])
def test_invalid_or_low_confidence_model_routes_fall_back(tmp_path, proposal, error):
    async def run():
        llm = LLMClient(settings(tmp_path), Store(tmp_path / "db.sqlite"),
                        httpx.MockTransport(lambda _: completion(proposal)))
        try:
            manager = DecisionProviderManager(LLMDecisionProvider(llm), RuleBasedDecisionProvider())
            result = await manager.decide("提醒我提交材料")
            assert (result.route, result.provider, result.error) == ("reminder", "rule", error)
        finally:
            await llm.close()

    asyncio.run(run())


def test_explicit_greeting_without_key_and_local_only_paths_skip_network(tmp_path):
    def unexpected(_request):
        pytest.fail("快路径与本地模式不应调用文本服务")

    async def run():
        defaults = settings(tmp_path)
        for current, expected in ((defaults, "input_too_long"),
                                  (replace(defaults, api_key=""), "not_configured"),
                                  (replace(defaults, local_text_only=True), "local_only")):
            llm = LLMClient(current, Store(tmp_path / "db.sqlite"), httpx.MockTransport(unexpected))
            try:
                manager = DecisionProviderManager(LLMDecisionProvider(llm), RuleBasedDecisionProvider())
                assert (await manager.decide("你好！")).route == "chat"
                assert (await manager.decide("提醒我喝水", requested_route="chat")).provider == "explicit"
                decision = await manager.decide("提醒我喝水" + "。" * 650)
                assert (decision.route, decision.provider, decision.error) == ("reminder", "rule", expected)
            finally:
                await llm.close()

    asyncio.run(run())


def test_timed_out_model_route_falls_back_without_propagating_error(tmp_path):
    async def slow(_request):
        await asyncio.sleep(15)
        pytest.fail("路由应先触发超时保护")

    async def run():
        llm = LLMClient(settings(tmp_path), Store(tmp_path / "db.sqlite"), httpx.MockTransport(slow))
        try:
            manager = DecisionProviderManager(LLMDecisionProvider(llm, timeout_seconds=0.01),
                                              RuleBasedDecisionProvider())
            result = await manager.decide("查记忆")
            assert (result.route, result.provider, result.error) == ("memory_search", "rule", "timeout")
        finally:
            await llm.close()

    asyncio.run(run())
