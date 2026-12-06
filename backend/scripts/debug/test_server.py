"""Temporary local test server for the new ASR + adaptive-report pipeline.

Loads .env like run_server.py, then overrides the port and data dir so it does
not collide with any running production instance. Delete after testing.
"""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
os.chdir(BACKEND_DIR)

env_path = BACKEND_DIR / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.isupper():
            os.environ[key] = value.strip()

os.environ["MIAOBAN_PORT"] = "8011"
os.environ["MIAOBAN_DATA_DIR"] = str(BACKEND_DIR / "_test_storage")

import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run("miaoban.api:app", host="0.0.0.0", port=8011, log_level="info")
