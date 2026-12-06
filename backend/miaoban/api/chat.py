from uuid import uuid4

from fastapi import Depends, HTTPException

from miaoban.realtime.persona import PersonaRegistry
from miaoban.runtime.lifecycle import HarnessEvent
from miaoban.tools.gateway import ToolContext

from .schemas import HarnessEventRequest, HarnessToolRequest


def register_chat(app, authorized, gateway, harness, runtime_context):
    @app.get("/api/v1/harness/capabilities", dependencies=[Depends(authorized)])
    async def harness_capabilities():
        """向 App 公布可用技能、MCP 服务与人格配置，不包含密钥。"""
        return {"skills": gateway.native.catalogue(),
                "mcp_servers": sorted(gateway.mcp.allowlist),
                "personas": [p.__dict__ for p in PersonaRegistry().items.values()]}

    @app.post("/api/v1/harness/events", dependencies=[Depends(authorized)])
    async def harness_event(request: HarnessEventRequest):
        """把当前登录账户写入事件上下文，再交由 Harness 编排。"""
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        history = [message.model_dump() for message in request.history] if request.history is not None else None
        event = HarnessEvent(current.username, request.session_id, request.text, request.payload,
                             request.event_id or str(uuid4()), chat_history=history)
        result = await harness.handle(event, ToolContext(current.username, request.session_id),
                                      requested_route="chat" if request.mode == "chat" else None)
        return result.__dict__

    @app.post("/api/v1/harness/tools/execute", dependencies=[Depends(authorized)])
    async def harness_tool(request: HarnessToolRequest):
        """工具调用必须经过统一权限关口，确认标志只对本次请求生效。"""
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        result = await gateway.execute(request.tool_id, request.arguments,
            ToolContext(current.username, request.session_id, request.confirmed))
        return result.__dict__

    @app.post("/api/v1/harness/mcp/{server_name}/discover", dependencies=[Depends(authorized)])
    async def harness_mcp_discover(server_name: str):
        """只发现服务端预先允许的 MCP 工具。"""
        if server_name not in gateway.mcp.allowlist:
            raise HTTPException(404, "MCP Server 不在白名单")
        try:
            return {"tools": await gateway.mcp.discover(server_name)}
        except Exception:
            raise HTTPException(503, "MCP Server 暂时不可用")

    @app.post("/api/v1/harness/events/{event_id}/cancel", dependencies=[Depends(authorized)])
    async def cancel_harness_event(event_id: str):
        return {"cancelled": harness.cancel(event_id)}
