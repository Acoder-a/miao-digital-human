"""Miaoban 后端架构门禁静态检查脚本（借鉴 Apeiron backend/scripts/architecture/）。

检查项：
1. api/ 层禁止直接导入 sqlite3（数据访问必须经 Store 或专门领域仓储）；
2. agents/ 层禁止导入 fastapi（领域逻辑与 HTTP 协议层严格解耦）；
3. 所有注册在 AgentManager 的 BaseAgent.prompt_file 引用的 prompts/*.md 必须真实存在；
4. LangGraph 主图 (loop.py) 中所有 action 必须在 runtime/policy.py 的 ALLOWED_ACTIONS 中登记；
5. 源码中禁止硬编码明文 sk- 密钥。
"""
from __future__ import annotations

import ast
from pathlib import Path
import re
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
MIAOBAN_ROOT = BACKEND_ROOT / "miaoban"
SECRET_PATTERN = re.compile(r"['\"]sk-[A-Za-z0-9_-]{16,}['\"]")


def _imports_in(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


def check_layer_boundaries() -> list[str]:
    errors: list[str] = []
    for path in sorted((MIAOBAN_ROOT / "api").glob("*.py")):
        imports = _imports_in(path)
        if "sqlite3" in imports:
            errors.append(f"[Boundary] api/{path.name} 禁止直接导入 sqlite3，请经 Store/仓储访问")
    for path in sorted((MIAOBAN_ROOT / "agents").rglob("*.py")):
        imports = _imports_in(path)
        if "fastapi" in imports:
            rel = path.relative_to(MIAOBAN_ROOT)
            errors.append(f"[Boundary] {rel} 禁止导入 fastapi，Agent 层不得耦合 HTTP 协议")
    return errors


def check_agent_prompts_and_policy() -> list[str]:
    sys.path.insert(0, str(BACKEND_ROOT))
    from miaoban.agents.manager import build_manager
    from miaoban.runtime.policy import ALLOWED_ACTIONS

    errors: list[str] = []
    prompts_dir = MIAOBAN_ROOT / "prompts"
    manager = build_manager()
    for agent_id, agent in manager.agents.items():
        if agent.prompt_file:
            target = prompts_dir / agent.prompt_file
            if not target.is_file():
                errors.append(f"[Prompt] Agent '{agent_id}' 引用的提示词不存在: {agent.prompt_file}")

    loop_source = (MIAOBAN_ROOT / "runtime" / "loop.py").read_text(encoding="utf-8")
    all_allowed = {act for actions in ALLOWED_ACTIONS.values() for act in actions}
    tree = ast.parse(loop_source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "nodes" and isinstance(node.value, ast.Dict):
                    for key in node.value.keys:
                        if isinstance(key, ast.Constant) and isinstance(key.value, str):
                            if key.value not in all_allowed:
                                errors.append(
                                    f"[Policy] loop.py 中的动作 '{key.value}' 未在 runtime/policy.py ALLOWED_ACTIONS 中登记"
                                )
    return errors


def check_no_hardcoded_secrets() -> list[str]:
    errors: list[str] = []
    for path in sorted(MIAOBAN_ROOT.rglob("*.py")):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if SECRET_PATTERN.search(text):
            rel = path.relative_to(MIAOBAN_ROOT)
            errors.append(f"[Secret] {rel} 疑似包含硬编码 sk- 密钥")
    return errors


def main() -> int:
    errors = [
        *check_layer_boundaries(),
        *check_agent_prompts_and_policy(),
        *check_no_hardcoded_secrets(),
    ]
    if errors:
        print("Architecture gate FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("Architecture gate PASSED (layer boundaries, prompts, policy coverage, secret scan).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
