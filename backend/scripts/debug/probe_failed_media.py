"""Retry one authorized photo from the most recent failed comic in isolation."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import asyncio
import os
import tempfile
from pathlib import Path

from miaoban.infra.config import Settings
from miaoban.models import ImageClient, LLMClient, ModelError
from miaoban.infra.store import Store


async def main():
    for line in (Path(__file__).resolve().parents[2] / ".env").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            os.environ[name] = value
    settings = Settings.from_env()
    live_store = Store(settings.data_dir / "miaoban.db")
    job = next(job for job in live_store.jobs() if job.kind == "comic" and job.state == "failed")
    step = next(step for step in job.steps if step.agent_id == "comic" and step.action == "edit")
    media = live_store.get_media(step.input["media_id"])
    with tempfile.TemporaryDirectory() as temp:
        llm = LLMClient(settings, Store(Path(temp) / "probe.db"))
        try:
            await ImageClient(llm).edit(Path(media["path"]),
                "将这张照片转换为柔和的动漫水彩风，保留主体和场景。", Path(temp) / "result.png")
            print("FAILED_MEDIA_RETRY=SUCCESS")
        except ModelError as exc:
            print(f"FAILED_MEDIA_RETRY={exc}")
        finally:
            await llm.close()


if __name__ == "__main__":
    asyncio.run(main())
