"""服务端单次插画提示词试验，不读取或改动用户行程。"""
import asyncio
import os
from pathlib import Path

from miaoban.infra.config import Settings
from miaoban.models import ImageClient, LLMClient
from miaoban.infra.store import Store

for line in Path("/etc/miaoban.env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        name, value = line.split("=", 1)
        if name in {"DASHSCOPE_API_KEY", "DASHSCOPE_IMAGE_ENDPOINT", "MODEL_IMAGE"}:
            os.environ[name] = value.strip().strip('"')

prompt = (
    "A pure panoramic hand-painted watercolor landscape scene in Hangzhou, China: "
    "West Lake, graceful willow trees, a traditional pavilion and distant green hills. "
    "Beautiful anime background painting, rich natural details, gentle daylight, coherent single view. "
    "The entire canvas is scenery. No poster layout, no travel brochure, no journal, "
    "no signboards, no map, no icons, no inset panels, no calligraphy, no handwriting, "
    "no letters, no numbers, no words, no captions, no watermarks."
)


async def main():
    settings = Settings.from_env()
    root = Path("/var/backups/miaoban-travel-validation")
    llm = LLMClient(settings, Store(root / "scene-test.sqlite"))
    try:
        result = await ImageClient(llm).generate(prompt, root / "hangzhou-scene-v2.png")
        print({"bytes": result["bytes"], "file": "hangzhou-scene-v2.png"})
    finally:
        await llm.close()


asyncio.run(main())
