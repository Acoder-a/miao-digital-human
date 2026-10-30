"""离线契约测试；本次注释整理不执行此文件。"""
import asyncio
import sys

from miaoban.miaoharness.core import AgentRuntime, HarnessEvent, AgentOrchestrator
from miaoban.miaoharness.decision import (DecisionProviderManager, DecisionResult,
                                          MockDecisionProvider, RuleBasedDecisionProvider)
from miaoban.miaoharness.gateway import ToolContext, ToolGateway
from miaoban.miaoharness.mcp import MCPClientManager, MCPServerConfig
from miaoban.miaoharness.skills import NativeSkill, SkillOutput, SkillRegistry, ReminderInput


def test_runtime_chat_uses_mock_provider_without_jev_network():
    async def reply(text, turns):
        assert turns[-1]["text"] == text
        return "你好，我在这里。"

    async def run():
        decision = DecisionProviderManager(
            MockDecisionProvider(DecisionResult("chat", 0.99, provider="mock")),
            RuleBasedDecisionProvider())
        gateway = ToolGateway(SkillRegistry(), MCPClientManager())
        runtime = AgentRuntime(decision, AgentOrchestrator(None, None, gateway),
                               chat_handler=reply)
        result = await runtime.handle(HarnessEvent("alice", "call-1", "今天天气如何"),
                                      ToolContext("alice", "call-1"))
        assert result.state == "completed"
        assert result.message == "你好，我在这里。"
        assert result.result["speech"]["text"] == result.message
        assert runtime.sessions.get("bob", "call-1") == []
    asyncio.run(run())


def test_tool_gateway_requires_confirmation_for_write_skill():
    async def write(data, context):
        return SkillOutput(message="written")

    async def run():
        registry = SkillRegistry()
        registry.register(NativeSkill("write_sample", "write", "test", "1.0",
            ReminderInput, SkillOutput, frozenset({"write"}), write))
        gateway = ToolGateway(registry, MCPClientManager())
        denied = await gateway.execute("native:write_sample", {"text": "x"},
                                       ToolContext("alice", "call-1"))
        assert denied.error_code == "CONFIRMATION_REQUIRED"
        allowed = await gateway.execute("native:write_sample", {"text": "x"},
                                        ToolContext("alice", "call-1", confirmed=True))
        assert allowed.success
    asyncio.run(run())


def test_mcp_unknown_tool_does_not_spawn_process():
    async def run():
        mcp = MCPClientManager({"example": MCPServerConfig("example", "stdio",
            command=("missing-executable",), allowed_tools=frozenset({"safe"}))})
        gateway = ToolGateway(SkillRegistry(), mcp)
        result = await gateway.execute("mcp:example:unlisted", {},
                                       ToolContext("alice", "s"))
        assert result.error_code == "NOT_ALLOWED"
    asyncio.run(run())


def test_local_demo_mcp_unicode_stdio():
    async def run():
        mcp = MCPClientManager({"knowledge_demo": MCPServerConfig(
            "knowledge_demo", "stdio",
            command=(sys.executable, "-m", "miaoban.miaoharness.demo_mcp"),
            allowed_tools=frozenset({"search_knowledge"}))})
        assert len(await mcp.discover("knowledge_demo")) == 1
        result = await mcp.call("knowledge_demo", "search_knowledge", {"query": "报告"})
        assert result["isError"] is False
        assert "报告" in result["content"][0]["text"]
    asyncio.run(run())
