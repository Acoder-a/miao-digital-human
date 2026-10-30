"""原生技能与 MCP 工具的统一入口：白名单、授权和结果格式都在此收口。"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from .core import PolicyEngine
from .mcp import MCPClientManager, MCPError
from .skills import SkillRegistry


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


class ToolGateway:
    """先核对工具来源和写入权限，再调用对应执行器。"""
    def __init__(self, native: SkillRegistry, mcp: MCPClientManager,
                 policy: PolicyEngine | None = None):
        self.native, self.mcp, self.policy = native, mcp, policy or PolicyEngine()

    async def execute(self, tool_id: str, arguments: dict, context: ToolContext) -> ToolResult:
        """本地技能和 MCP 共用此权限关口；任何未知工具均拒绝。"""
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
                data = await self.mcp.call(server, name, arguments)
            else:
                return ToolResult(False, error_code="UNKNOWN_TOOL", error_message="工具来源无效", source=source)
            return ToolResult(True, data=data, source=source,
                              duration_ms=int((time.monotonic() - started) * 1000))
        except (KeyError, ValueError, ValidationError, MCPError) as exc:
            return ToolResult(False, error_code="TOOL_ERROR", error_message=str(exc)[:200], source=source,
                              duration_ms=int((time.monotonic() - started) * 1000))
        except Exception:
            return ToolResult(False, error_code="TOOL_UNAVAILABLE", error_message="工具暂时不可用", source=source,
                              duration_ms=int((time.monotonic() - started) * 1000))
