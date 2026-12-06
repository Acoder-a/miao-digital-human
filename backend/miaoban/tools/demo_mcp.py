"""只读本地 MCP 示例，仅供服务端白名单启动。

内置样例知识均为公开内容，不包含用户记忆。
"""
import json
import sys
from pathlib import Path


def server_command() -> tuple[str, str]:
    return sys.executable, str(Path(__file__).resolve())

KNOWLEDGE = (
    {"title": "喵伴任务", "text": "录音整理结果可在报告页下载 Word。"},
    {"title": "隐私", "text": "照片和录音由当前账户隔离存储。"},
)

TOOL = {"name": "search_knowledge", "description": "搜索公开的喵伴使用帮助",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}},
                        "required": ["query"], "additionalProperties": False}}


def respond(request: dict) -> dict:
    method = request.get("method")
    if method == "initialize":
        return {"protocolVersion": "2025-03-26", "capabilities": {"tools": {}},
                "serverInfo": {"name": "miaoban-knowledge-demo", "version": "1.0"}}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call" and request.get("params", {}).get("name") == "search_knowledge":
        query = str(request["params"].get("arguments", {}).get("query", ""))[:100]
        found = [item for item in KNOWLEDGE if query and query in item["title"] + item["text"]]
        return {"content": [{"type": "text", "text": json.dumps(found, ensure_ascii=False)}],
                "isError": False}
    return {"content": [{"type": "text", "text": "Unknown tool"}], "isError": True}


def main():
    # MCP 的 stdio JSON-RPC 使用 UTF-8，避免 Windows GBK 控制台乱码。
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if "id" not in request:
                continue
            result = {"jsonrpc": "2.0", "id": request["id"], "result": respond(request)}
        except (ValueError, TypeError, KeyError):
            result = {"jsonrpc": "2.0", "id": None,
                      "error": {"code": -32600, "message": "Invalid request"}}
        print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
