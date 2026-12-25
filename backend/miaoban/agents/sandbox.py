"""混合双引擎自主工作区 Agent：支持 Docker 沙箱 + scode ACP 协议，未启用 Docker 时安全降级为受限本地工作区分析。"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import shutil
from typing import Any

from miaoban.agents.manager import BaseAgent, Context
from miaoban.models import ModelError

# 借鉴 Apeiron SCODE_ALLOWED_TOOLS.md：仅开放最小必要工具白名单，封禁 REPL / Config / LSP 等高风险工具。
SCODE_ALLOWED_TOOLS: tuple[str, ...] = (
    "bash",
    "read_file",
    "read_tool_output",
    "write_file",
    "edit_file",
    "glob_search",
    "grep_search",
    "Skill",
    "AskUserQuestion",
)


class ScodeACPAdapter:
    """通过开放协议 ACP (JSON-RPC 2.0 over stdio) 对接 Docker 沙箱内的 scode 引擎。"""

    def __init__(
        self,
        *,
        docker_image: str | None = None,
        scode_cmd: str | None = None,
        allowed_tools: tuple[str, ...] = SCODE_ALLOWED_TOOLS,
        timeout_seconds: float = 90.0,
    ):
        self.docker_image = (docker_image if docker_image is not None else os.getenv("MIAOBAN_SCODE_DOCKER_IMAGE", "")).strip()
        self.scode_cmd = (scode_cmd if scode_cmd is not None else os.getenv("MIAOBAN_SCODE_CMD", "")).strip()
        self.allowed_tools = allowed_tools
        self.timeout_seconds = timeout_seconds

    def status(self, workspace_dir: Path) -> dict[str, Any]:
        docker_path = shutil.which("docker")
        if self.docker_image and docker_path:
            mode = "scode_acp_docker"
        elif self.scode_cmd:
            mode = "scode_acp_binary"
        else:
            mode = "local_confined_fallback"
        files: list[dict[str, Any]] = []
        if workspace_dir.is_dir():
            for p in sorted(workspace_dir.rglob("*")):
                if p.is_file() and p.resolve().is_relative_to(workspace_dir.resolve()):
                    rel = p.relative_to(workspace_dir).as_posix()
                    files.append({"path": rel, "bytes": p.stat().st_size})
                    if len(files) >= 50:
                        break
        return {
            "engine_mode": mode,
            "docker_available": bool(docker_path),
            "docker_image": self.docker_image or None,
            "allowed_tools": list(self.allowed_tools),
            "workspace_files": files,
        }

    def _build_command(self, workspace_dir: Path) -> list[str] | None:
        tools_arg = " ".join(self.allowed_tools)
        if self.docker_image and shutil.which("docker"):
            return [
                "docker",
                "run",
                "--rm",
                "-i",
                "--network=none",
                "--memory=2g",
                "--cpus=1",
                "-v",
                f"{workspace_dir.resolve()}:/workspace",
                "-w",
                "/workspace",
                self.docker_image,
                "scode",
                "acp",
                "--allowedTools",
                tools_arg,
            ]
        if self.scode_cmd:
            return [*shlex.split(self.scode_cmd), "acp", "--allowedTools", tools_arg]
        return None

    async def run_prompt(self, instruction: str, workspace_dir: Path) -> dict[str, Any] | None:
        cmd = self._build_command(workspace_dir)
        if not cmd:
            return None
        workspace_dir.mkdir(parents=True, exist_ok=True)
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            cwd=str(workspace_dir.resolve()),
        )
        try:
            async def exchange() -> dict[str, Any]:
                assert proc.stdin and proc.stdout

                async def rpc(req_id: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
                    body = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
                    proc.stdin.write((json.dumps(body, ensure_ascii=False) + "\n").encode("utf-8"))
                    await proc.stdin.drain()
                    line = await proc.stdout.readline()
                    if not line:
                        raise RuntimeError("scode ACP 进程提前退出")
                    return json.loads(line.decode("utf-8", errors="replace"))

                await rpc(1, "initialize", {"protocolVersion": 1, "clientCapabilities": {}})
                session = await rpc(2, "session/new", {"cwd": "/workspace" if self.docker_image else str(workspace_dir), "mcpServers": []})
                session_id = (session.get("result") or {}).get("sessionId") or "default"
                reply = await rpc(
                    3,
                    "session/prompt",
                    {"sessionId": session_id, "prompt": [{"type": "text", "text": instruction}]},
                )
                return {
                    "engine": "scode_acp_docker" if self.docker_image else "scode_acp_binary",
                    "session_id": session_id,
                    "raw_result": reply.get("result") or {},
                }

            return await asyncio.wait_for(exchange(), timeout=self.timeout_seconds)
        finally:
            if proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()


class WorkspaceSandboxAgent(BaseAgent):
    """自主工作区 Agent：优先走 Docker + scode ACP 沙箱，未部署容器时走受限目录安全分析。"""

    agent_id = "sandbox"
    capabilities = ("workspace_task",)
    prompt_file = "sandbox.md"

    def __init__(self, adapter: ScodeACPAdapter | None = None):
        self.adapter = adapter or ScodeACPAdapter()

    async def execute(self, action: str, payload: dict, context: Context) -> dict:
        if action != "workspace_task":
            raise ValueError("不支持的工作区动作")
        instruction = str(payload.get("instruction") or "").strip()
        if not instruction:
            raise ValueError("请提供工作区执行指令")

        workspace = (context.settings.data_dir / "workspace").resolve()
        workspace.mkdir(parents=True, exist_ok=True)
        outputs_dir = workspace / "outputs"
        outputs_dir.mkdir(parents=True, exist_ok=True)

        # 1. 若配置了 Docker + scode 镜像或二进制，优先走真实 ACP 沙箱。
        try:
            acp_result = await self.adapter.run_prompt(instruction, workspace)
        except Exception:
            acp_result = None
        if acp_result is not None:
            text = json.dumps(acp_result.get("raw_result") or {}, ensure_ascii=False)[:2000]
            return {
                "engine": acp_result["engine"],
                "instruction": instruction,
                "summary": text or "已在 scode ACP 沙箱中完成执行。",
                "allowed_tools": list(self.adapter.allowed_tools),
                "artifacts": [],
            }

        # 2. 受限本地工作区安全降级（只读当前账号 workspace 文本类文件 + 可选 LLM 总结）。
        scanned: list[dict[str, Any]] = []
        excerpts: list[str] = []
        for path in sorted(workspace.rglob("*")):
            if not path.is_file():
                continue
            resolved = path.resolve()
            if not resolved.is_relative_to(workspace):
                continue
            rel = resolved.relative_to(workspace).as_posix()
            size = resolved.stat().st_size
            scanned.append({"path": rel, "bytes": size})
            if resolved.suffix.lower() in {".txt", ".md", ".csv", ".json", ".log"} and size <= 65536 and len(excerpts) < 5:
                snippet = resolved.read_text(encoding="utf-8", errors="ignore")[:1200]
                excerpts.append(f"[{rel}]\n{snippet}")

        summary = ""
        if context.settings.api_key and not context.settings.local_text_only:
            try:
                user_msg = (
                    f"指令：{instruction}\n"
                    f"工作区文件数：{len(scanned)}\n"
                    + ("\n\n".join(excerpts) if excerpts else "（当前工作区暂无文本文件，请基于指令给出可执行方案与要点）")
                )
                data = await context.llm.request(
                    context.settings.flash,
                    [
                        {"role": "system", "content": self.prompt()},
                        {"role": "user", "content": user_msg[:4000]},
                    ],
                    max_tokens=800,
                )
                summary = data["choices"][0]["message"].get("content", "").strip()
            except (ModelError, KeyError, IndexError, TypeError):
                summary = ""

        if not summary:
            summary = (
                f"已在账号隔离工作区完成受控分析（共扫描 {len(scanned)} 个文件）。"
                f"指令「{instruction[:80]}」已生成归档记录。"
            )

        out_name = f"sandbox-{context.job_id[:8]}.md"
        out_path = (outputs_dir / out_name).resolve()
        if not out_path.is_relative_to(workspace):
            raise ValueError("输出路径越界")
        out_path.write_text(
            f"# 自主工作区执行报告\n\n- 时间：{datetime.now(timezone.utc).isoformat()}\n"
            f"- 引擎：local_confined_fallback\n- 指令：{instruction}\n\n## 结果\n\n{summary}\n",
            encoding="utf-8",
        )
        return {
            "engine": "local_confined_fallback",
            "instruction": instruction,
            "summary": summary,
            "allowed_tools": list(self.adapter.allowed_tools),
            "scanned_files": len(scanned),
            "artifacts": [f"outputs/{out_name}"],
        }
