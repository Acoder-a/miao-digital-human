"""用现有合成问候语探测短语音 ASR，不使用用户音频。"""
import asyncio
import base64
import json
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx


async def main():
    values = dict(line.split("=", 1) for line in Path("/etc/miaoban.env").read_text().splitlines()
                  if "=" in line and not line.startswith("#"))
    endpoint = urlsplit(values.get("DASHSCOPE_IMAGE_ENDPOINT", ""))
    url = f"{endpoint.scheme}://{endpoint.netloc}/api/v1/services/aigc/multimodal-generation/generation"
    sample = Path("/var/lib/miaoban/companion/greeting-cache/f5926ee93d47ea88.wav")
    encoded = base64.b64encode(sample.read_bytes()).decode("ascii")
    payload = {"model": "qwen3-asr-flash", "input": {"messages": [
        {"role": "user", "content": [{"audio": "data:audio/wav;base64," + encoded}]}]},
        "parameters": {"asr_options": {"language": "zh", "enable_itn": False}}}
    started = time.monotonic()
    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
        response = await client.post(url, headers={"Authorization": "Bearer " + values["DASHSCOPE_API_KEY"]}, json=payload)
        result = response.json()
        choices = result.get("output", {}).get("choices", [])
        content = choices[0].get("message", {}).get("content", []) if choices else []
        text = "".join(item.get("text", "") for item in content if isinstance(item, dict))
        print(json.dumps({"http_status": response.status_code, "code": result.get("code"),
                          "characters": len(text), "seconds": round(time.monotonic()-started, 2)}))


asyncio.run(main())
