"""喵伴后端常驻启动脚本。

与 run.ps1 的区别：本脚本自行加载 .env，因此可以被任何方式（计划任务、
WMI、快捷方式）脱离父进程启动，PowerShell 的 stderr 偏好不会误杀它。
用法：E:\\python3.12\\python.exe E:\\毕设设计\\backend\\run_server.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

# 加载 .env（run.ps1 同款规则：仅接受大写 KEY=value）
env_path = BACKEND_DIR / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.isupper():
            # The project's private .env is the source of truth for this
            # standalone server. An inherited stale key must not shadow it.
            os.environ[key] = value.strip()

import uvicorn  # noqa: E402

def main():
    uvicorn.run("miaoban.api:app", host="0.0.0.0",
                port=int(os.getenv("MIAOBAN_BIND_PORT", "8000")))


if __name__ == "__main__":
    main()
