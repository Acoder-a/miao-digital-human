"""原生技能与 MCP 工具的统一入口：白名单、授权和结果格式都在此收口。"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from miaoban.runtime.policy import ALLOWED_ACTIONS
from miaoban.runtime.policy import PolicyEngine
from miaoban.tools.mcp import MCPClientManager, MCPError
from miaoban.tools.registry import SkillRegistry


@dataclass
class ToolContext:
    """调用者身份及该次操作是否得到明确确认。"""
    account_id: str
    session_id: str
    confirmed: bool = False


@dataclass
class ToolResult:
    """统一封装成功数据、失败原因和耗时，避免向上层抛出工具异常。"""
    success: bool
    data: dict[str, Any] = field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    source: str = ""
    duration_ms: int = 0


from miaoban.runtime.idempotency import outbound


class ToolGateway:
    """先核对工具来源和写入权限，再调用对应执行器。"""
    def __init__(self, native: SkillRegistry, mcp: MCPClientManager,
                 policy: PolicyEngine | None = None, audit=None):
        self.audit = audit
        self.native, self.mcp, self.policy = native, mcp, policy or PolicyEngine()

    async def execute_plan_step(self, step, account_id, executor, *, permission="read", confirmed=False):
        """Check server-owned workflow actions at execution, including on resume."""
        if (step.action not in ALLOWED_ACTIONS.get(step.agent_id, set())
                or not self.policy.authorize(account_id=account_id, permission=permission, confirmed=confirmed)):
            raise PermissionError("此任务步骤未获授权")
        return await executor()

    async def execute_baidu_intercity(self, context: ToolContext, executor):
        """Server-only adapter for the fixed, date-aware Baidu transport endpoint."""
        if ("baidu_maps" not in self.mcp.allowlist or not self.policy.authorize(
                account_id=context.account_id, permission="read", confirmed=False)):
            raise PermissionError("跨城交通查询未获授权")
        return await executor()

    async def execute(self, tool_id: str, arguments: dict, context: ToolContext) -> ToolResult:
        """本地技能和 MCP 共用此权限关口；任何未知工具均拒绝。"""
        result = await self._execute(tool_id, arguments, context)
        if self.audit is not None:
            with self.audit.store._db() as db:
                event = ("tool_allowed" if result.success else "tool_denied"
                         if result.error_code in {"NOT_ALLOWED", "CONFIRMATION_REQUIRED", "UNKNOWN_TOOL"}
                         else "tool_failed")
                self.audit.append(db, context.session_id, event)
        return result

    async def _execute(self, tool_id, arguments, context):
        started = time.monotonic()
        source = tool_id.split(":", 1)[0]
        try:
            if source == "native":
                skill = self.native.get(tool_id.split(":", 1)[1])
                permission = "write" if "write" in skill.permissions else "read"
                if not self.policy.authorize(account_id=context.account_id, permission=permission,
                                             confirmed=context.confirmed):
                    return ToolResult(False, error_code="CONFIRMATION_REQUIRED",
                        error_message="此操作需要用户确认", source=source)
                data = await self.native.execute(skill.id, arguments, context)
            elif source == "mcp":
                _, server, name = tool_id.split(":", 2)
                config = self.mcp.allowlist.get(server)
                if not config or name not in config.allowed_tools:
                    return ToolResult(False, error_code="NOT_ALLOWED", error_message="工具不在白名单", source=source)
                permission = "write" if name in config.write_tools else "read"
                if not self.policy.authorize(account_id=context.account_id, permission=permission,
                                             confirmed=context.confirmed):
                    return ToolResult(False, error_code="CONFIRMATION_REQUIRED",
                        error_message="此操作需要用户确认", source=source)
                with outbound("mcp", [server, name, arguments]):
                    data = await self.mcp.call(server, name, arguments)
            else:
                return ToolResult(False, error_code="UNKNOWN_TOOL", error_message="工具来源无效", source=source)
            return ToolResult(True, data=data, source=source,
                              duration_ms=int((time.monotonic() - started) * 1000))
        except (KeyError, ValueError, MCPError):
            return ToolResult(False, error_code="TOOL_ERROR", error_message="工具参数无效或调用未成功", source=source,
                              duration_ms=int((time.monotonic() - started) * 1000))
        except Exception:
            return ToolResult(False, error_code="TOOL_UNAVAILABLE", error_message="工具暂时不可用", source=source,
                              duration_ms=int((time.monotonic() - started) * 1000))
