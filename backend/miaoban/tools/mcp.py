"""仅连接服务端白名单内的 stdio 或 Streamable HTTP MCP 工具。

通过授权后才建立连接；模型不能自行指定命令、远程地址或未登记工具。
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

import httpx


@dataclass(frozen=True)
class MCPServerConfig:
    """固定服务端传输方式、可调用工具和写工具集合。"""
    name: str
    transport: str
    command: tuple[str, ...] = ()
    url: str = field(default="", repr=False)
    allowed_tools: frozenset[str] = frozenset()
    write_tools: frozenset[str] = frozenset()
    timeout_seconds: float = 15.0
    use_sdk: bool = False


class MCPError(Exception):
    pass


class MCPClientManager:
    """管理 MCP 初始化、工具发现和调用，所有请求限制在配置白名单内。"""
    def __init__(self, allowlist: dict[str, MCPServerConfig] | None = None):
        self.allowlist = dict(allowlist or {})
        self._catalogue: dict[str, dict[str, dict]] = {}
        self._sessions: dict[str, str] = {}

    def register(self, config: MCPServerConfig) -> None:
        """注册前校验命令或 HTTPS 地址，防止动态注入任意连接。"""
        if config.name in self.allowlist or config.transport not in {"stdio", "streamable_http"}:
            raise ValueError("MCP Server 重复或传输方式无效")
        if config.transport == "stdio" and not config.command:
            raise ValueError("缺少白名单命令")
        if config.transport == "streamable_http" and not config.url.startswith("https://"):
            raise ValueError("远程 MCP 必须使用 HTTPS")
        self.allowlist[config.name] = config

    @staticmethod
    def _validate_arguments(schema: dict, arguments: dict) -> None:
        """按工具声明检查必填项及基础类型，拒绝未声明字段。"""
        if not isinstance(arguments, dict):
            raise MCPError("参数必须为对象")
        if schema.get("type") != "object":
            raise MCPError("不支持的工具参数 Schema")
        allowed = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in arguments:
                raise MCPError(f"缺少参数: {key}")
        if schema.get("additionalProperties") is False and set(arguments) - set(allowed):
            raise MCPError("存在未声明参数")
        types = {"string": str, "integer": int, "number": (int, float),
                 "boolean": bool, "array": list, "object": dict}
        for key, value in arguments.items():
            expected = allowed.get(key, {}).get("type")
            if expected in types and (
                not isinstance(value, types[expected])
                or (expected in {"integer", "number"} and isinstance(value, bool))
            ):
                raise MCPError(f"参数类型错误: {key}")

    async def _request(self, config: MCPServerConfig, method: str, params: dict | None = None) -> dict:
        """分别处理子进程与 HTTP 会话，并限制等待时间。"""
        if config.use_sdk:
            return await self._sdk_request(config, method, params or {})
        request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        if config.transport == "stdio":
            # 子进程命令只取自服务端白名单，直接传参而不经 Shell 解析。
            process = await asyncio.create_subprocess_exec(*config.command,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL)
            try:
                async def exchange() -> dict:
                    assert process.stdin and process.stdout
                    async def send(body):
                        process.stdin.write((json.dumps(body) + "\n").encode())
                        await process.stdin.drain()
                        try:
                            reply = json.loads(await process.stdout.readline())
                        except (UnicodeError, ValueError):
                            raise MCPError("MCP 子进程未返回有效数据") from None
                        if not isinstance(reply, dict):
                            raise MCPError("MCP 子进程返回格式无效")
                        return reply
                    init = await send({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                                       "params": {"protocolVersion": "2025-03-26",
                                                  "capabilities": {}, "clientInfo": {"name": "MiaoHarness", "version": "1.0"}}})
                    if "error" in init:
                        raise MCPError("MCP 初始化失败")
                    process.stdin.write((json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n").encode())
                    await process.stdin.drain()
                    return await send(request)
                response = await asyncio.wait_for(exchange(), config.timeout_seconds)
            finally:
                if process.returncode is None:
                    process.terminate()
                    try:
                        await asyncio.wait_for(process.wait(), 2)
                    except asyncio.TimeoutError:
                        process.kill()
                        await process.wait()
        else:
            headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
            if config.name in self._sessions:
                headers["Mcp-Session-Id"] = self._sessions[config.name]
            async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
                async def post(body):
                    reply = await client.post(config.url, json=body, headers=headers)
                    reply.raise_for_status()
                    session = reply.headers.get("Mcp-Session-Id")
                    if session:
                        self._sessions[config.name] = headers["Mcp-Session-Id"] = session
                    if "text/event-stream" in reply.headers.get("content-type", ""):
                        for line in reply.text.splitlines():
                            if line.startswith("data: "):
                                item = json.loads(line[6:])
                                if item.get("id") == body.get("id"):
                                    return item
                        raise MCPError("MCP SSE 响应缺少匹配结果")
                    return reply.json() if reply.content else {}
                if config.name not in self._catalogue:
                    init = await post({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                                       "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                                  "clientInfo": {"name": "MiaoHarness", "version": "1.0"}}})
                    if "error" in init:
                        raise MCPError("MCP 初始化失败")
                    await post({"jsonrpc": "2.0", "method": "notifications/initialized"})
                response = await post(request)
        if not isinstance(response, dict) or "error" in response:
            raise MCPError("MCP 工具调用失败")
        return response.get("result", {})

    async def discover(self, server_name: str) -> list[dict]:
        """发现后再次过滤工具列表，只暴露允许调用的名称。"""
        config = self.allowlist.get(server_name)
        if not config:
            raise MCPError("MCP Server 不在白名单")
        result = await self._request(config, "tools/list")
        listed = result.get("tools", [])
        self._catalogue[server_name] = {item["name"]: item for item in listed
                                        if isinstance(item, dict) and item.get("name") in config.allowed_tools}
        return list(self._catalogue[server_name].values())

    async def call(self, server_name: str, tool_name: str, arguments: dict) -> dict:
        """确认服务和工具均已登记，再验证参数并发起调用。"""
        config = self.allowlist.get(server_name)
        if not config or tool_name not in config.allowed_tools:
            raise MCPError("工具不在白名单")
        if tool_name not in self._catalogue.get(server_name, {}):
            await self.discover(server_name)
        definition = self._catalogue.get(server_name, {}).get(tool_name)
        if not definition:
            raise MCPError("服务端未声明此工具")
        if not config.use_sdk:
            self._validate_arguments(definition.get("inputSchema", {}), arguments)
        if config.use_sdk:
            try:
                from jsonschema import validate, ValidationError as SchemaError
            except ImportError:
                raise MCPError("缺少 jsonschema 依赖，请按旅行模块文档安装") from None
            try:
                validate(arguments, definition.get("inputSchema", {}))
            except SchemaError:
                raise MCPError("参数不符合远程工具 JSON Schema") from None
        result = await self._request(config, "tools/call", {"name": tool_name, "arguments": arguments})
        if result.get("isError"):
            raise MCPError("远程工具执行失败，请检查地图服务权限、配额及参数")
        return result

    async def _sdk_request(self, config, method, params):
        """百度远程服务使用官方 SDK；不记录含 AK 的 URL 或原始异常。"""
        try:
            from datetime import timedelta
            from mcp import ClientSession
            from mcp.client.streamable_http import streamablehttp_client
        except ImportError:
            raise MCPError("缺少 MCP SDK，请安装 requirements.txt 中声明的依赖") from None
        try:
            async with asyncio.timeout(config.timeout_seconds):
                async with streamablehttp_client(config.url,
                        timeout=timedelta(seconds=config.timeout_seconds)) as (reader, writer, _):
                    async with ClientSession(reader, writer) as session:
                        await session.initialize()
                        if method == "tools/list":
                            items, cursor = [], None
                            for _ in range(20):
                                page = await session.list_tools(cursor=cursor)
                                items.extend(t.model_dump(by_alias=True, mode="json") for t in page.tools)
                                cursor = page.nextCursor
                                if not cursor:
                                    return {"tools": items}
                            raise MCPError("远程工具目录分页过多")
                        result = await session.call_tool(params["name"], params["arguments"])
                        return result.model_dump(by_alias=True, mode="json")
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            raise MCPError("地图 MCP 请求超时，请稍后重试") from None
        except MCPError:
            raise
        except Exception:
            raise MCPError("地图 MCP 连接失败，请检查服务端 AK、网络、权限和配额") from None

    def catalogue(self) -> list[dict]:
        return [{"id": f"mcp:{server}:{tool}", "description": item.get("description", ""),
                 "input_schema": item.get("inputSchema", {})}
                for server, items in self._catalogue.items() for tool, item in items.items()]
