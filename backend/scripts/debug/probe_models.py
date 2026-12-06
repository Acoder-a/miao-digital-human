"""One-off credential-free-in-source smoke test. Never prints responses or tokens."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import asyncio
import json
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from miaoban.infra.config import Settings
from miaoban.models import ImageClient, LLMClient
from miaoban.infra.store import Store


async def main():
    if not os.environ.get("QNAI_API_KEY"):
        raise SystemExit("Set QNAI_API_KEY in the current process")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        settings = Settings.from_env()
        store = Store(root / "probe.db")
        client = LLMClient(settings, store)
        result = {}
        try:
            for name, model in (("flash", settings.flash), ("plus", settings.plus)):
                try:
                    answer = await client.json(model, "只回答JSON。", '返回 {"ready":true}。')
                    result[name] = {"ok": answer.get("ready") is True}
                except Exception as exc:
                    result[name] = {"ok": False, "error_type": type(exc).__name__, "message": str(exc)[:120]}
            original = root / "test.png"
            image = Image.new("RGB", (512, 512), "#d6eefa")
            draw = ImageDraw.Draw(image)
            draw.ellipse((130, 120, 380, 380), fill="#f2ae92")
            image.save(original)
            try:
                output = root / "edited.png"
                await ImageClient(client).edit(original, "将图中的圆形改成柔和日漫风格，保持位置", output)
                result["seedream"] = {"ok": output.is_file(), "bytes": output.stat().st_size if output.exists() else 0}
            except Exception as exc:
                result["seedream"] = {"ok": False, "error_type": type(exc).__name__, "message": str(exc)[:120]}
            result["usage"] = store.usage_summary()
            print(json.dumps(result, ensure_ascii=False))
        finally:
            await client.close()


if __name__ == "__main__":
    asyncio.run(main())
