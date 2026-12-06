"""覆盖运行时和工具权限的离线契约测试。"""
import asyncio
import sys

import pytest

from miaoban.runtime.lifecycle import AgentRuntime, HarnessEvent, AgentOrchestrator
from miaoban.agents.router import (DecisionProviderManager, DecisionResult,
                                          MockDecisionProvider, RuleBasedDecisionProvider)
from miaoban.tools.gateway import ToolContext, ToolGateway
from miaoban.tools.mcp import MCPClientManager, MCPError, MCPServerConfig
from miaoban.tools.registry import NativeSkill, SkillOutput, SkillRegistry, ReminderInput


def test_runtime_chat_uses_mock_provider_offline():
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


@pytest.mark.parametrize("kind", ["integer", "number"])
def test_mcp_numeric_argument_rejects_boolean(kind):
    schema = {"type": "object", "properties": {"count": {"type": kind}}, "required": ["count"]}
    MCPClientManager._validate_arguments(schema, {"count": 1})
    with pytest.raises(MCPError, match="参数类型错误"):
        MCPClientManager._validate_arguments(schema, {"count": True})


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
    from miaoban.tools.demo_mcp import server_command

    async def run():
        mcp = MCPClientManager({"knowledge_demo": MCPServerConfig(
            "knowledge_demo", "stdio",
            command=server_command(),
            allowed_tools=frozenset({"search_knowledge"}))})
        assert len(await mcp.discover("knowledge_demo")) == 1
        result = await mcp.call("knowledge_demo", "search_knowledge", {"query": "报告"})
        assert result["isError"] is False
        assert "报告" in result["content"][0]["text"]
    asyncio.run(run())
