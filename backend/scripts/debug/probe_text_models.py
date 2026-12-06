"""Check only provider availability of the unchanged Flash and Plus models."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import asyncio
import os
import tempfile
from pathlib import Path

from miaoban.infra.config import Settings
from miaoban.models import LLMClient, ModelError
from miaoban.infra.store import Store


async def main():
    for line in (Path(__file__).resolve().parents[2] / ".env").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            os.environ[name] = value
    settings = Settings.from_env()
    with tempfile.TemporaryDirectory() as folder:
        client = LLMClient(settings, Store(Path(folder) / "probe.db"))
        try:
            for name, model in (("flash", settings.flash), ("plus", settings.plus)):
                try:
                    result = await client.text(model, "请简短回答。", "仅回答：测试")
                    print(f"{name}=OK; chars={len(result)}")
                except ModelError as exc:
                    print(f"{name}=ERROR; {exc}")
        finally:
            await client.close()


if __name__ == "__main__":
    asyncio.run(main())
