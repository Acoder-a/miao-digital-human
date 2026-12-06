"""Checks Qwen Plus with a locally synthesized, non-private short WAV."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import asyncio
import base64
import json
import os
import sys
import tempfile
from pathlib import Path

import httpx

from miaoban.infra.config import Settings


async def main():
    path = Path(sys.argv[1])
    settings = Settings.from_env()
    if not settings.api_key:
        raise SystemExit("QNAI_API_KEY missing")
    payload = {"model": settings.plus, "stream": False, "messages": [{
        "role": "user", "content": [
            {"type": "text", "text": "请只转写这段音频中的原话，不添加解释。"},
            {"type": "input_audio", "input_audio": {
                "data": base64.b64encode(path.read_bytes()).decode(), "format": "wav"}},
        ]}]}
    async with httpx.AsyncClient(timeout=90, trust_env=False) as client:
        response = await client.post(f"{settings.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {settings.api_key}"}, json=payload)
    body = response.json()
    content = (body.get("choices") or [{}])[0].get("message", {}).get("content", "")
    error = body.get("error") or {}
    print(json.dumps({"status": response.status_code, "content": str(content)[:300],
                      "error_code": error.get("code"), "error_message": str(error.get("message", ""))[:200]}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
