"""One synthetic-image probe for automatic short comic captions."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import asyncio
import base64
import os
import tempfile
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

from miaoban.infra.config import Settings


async def main():
    for line in (Path(__file__).resolve().parents[2] / ".env").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            os.environ[name] = value
    settings = Settings.from_env()
    endpoint = settings.image_endpoint.split("/api/v1/services/")[0] + "/compatible-mode/v1/chat/completions"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "cat.png"
        image = Image.new("RGB", (384, 384), "#e7bc8a")
        draw = ImageDraw.Draw(image)
        draw.ellipse((50, 50, 334, 334), fill="#b86e45")
        draw.ellipse((120, 150, 155, 185), fill="black")
        draw.ellipse((230, 150, 265, 185), fill="black")
        image.save(path)
        encoded = base64.b64encode(path.read_bytes()).decode()
        async with httpx.AsyncClient(trust_env=False, timeout=90) as client:
            response = await client.post(endpoint,
                headers={"Authorization": f"Bearer {settings.image_api_key}"},
                json={"model": "qwen3-vl-flash", "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}},
                    {"type": "text", "text": "只根据图片内容写一句不超过8个汉字的可爱漫画配文，不确定时写'今天也不错~'。只返回配文。"}]}]})
            if response.status_code != 200:
                try:
                    body = response.json()
                    code = body.get("code") or (body.get("error") or {}).get("code")
                except Exception:
                    code = "unknown"
                print("VISION_ERROR", response.status_code, code)
                return
            content = response.json()["choices"][0]["message"]["content"]
            print("VISION_OK", content[:80])


if __name__ == "__main__":
    asyncio.run(main())
