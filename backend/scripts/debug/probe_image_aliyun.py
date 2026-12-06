"""One paid Qwen-Image-3.0 reference-edit smoke test with synthetic pixels."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import asyncio
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from miaoban.infra.config import Settings
from miaoban.models import ImageClient, LLMClient
from miaoban.infra.store import Store


async def main():
    for line in (Path(__file__).resolve().parents[2] / ".env").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            os.environ[name] = value
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        original = root / "synthetic.png"
        canvas = Image.new("RGB", (512, 512), "#b7daf4")
        painter = ImageDraw.Draw(canvas)
        painter.ellipse((100, 80, 410, 430), fill="#ecb367")
        painter.ellipse((175, 175, 230, 230), fill="#182536")
        painter.ellipse((290, 175, 345, 230), fill="#182536")
        canvas.save(original)
        settings = Settings.from_env()
        llm = LLMClient(settings, Store(root / "test.db"))
        try:
            result = await ImageClient(llm).edit(original,
                "把这张简洁圆形猫脸插画改为柔和的日系水彩动漫风，保持两只眼睛和圆形构图。",
                root / "edited.png")
            with Image.open(result["path"]) as image:
                print({"model": settings.image, "size": image.size,
                       "bytes": result["bytes"], "valid_image": True})
        finally:
            await llm.close()


if __name__ == "__main__":
    asyncio.run(main())
