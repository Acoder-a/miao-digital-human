"""One paid, end-to-end comic API smoke test with a synthetic image.

Uses a temporary database and media directory, so private user content and
the live server's task history are untouched. Provider keys stay in .env.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import os
import tempfile
import time
from dataclasses import replace
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw


def main() -> None:
    env_path = Path(__file__).resolve().parents[2] / ".env"
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            os.environ[name] = value

    from miaoban.api import create_app
    from miaoban.infra.config import Settings

    image = Image.new("RGB", (512, 512), "#b7daf4")
    draw = ImageDraw.Draw(image)
    draw.ellipse((100, 80, 410, 430), fill="#ecb367")
    draw.ellipse((175, 175, 230, 230), fill="#182536")
    draw.ellipse((290, 175, 345, 230), fill="#182536")
    source = BytesIO()
    image.save(source, "PNG")

    with tempfile.TemporaryDirectory(prefix="miaoban-comic-smoke-") as directory:
        # Windows may hand us an 8.3 temporary path; media validation compares
        # resolved absolute paths, so normalize the root in the same way.
        config = replace(Settings.from_env(), data_dir=Path(directory).resolve())
        app = create_app(config)
        headers = {"X-Miaoban-Token": config.app_token}
        with TestClient(app) as client:
            uploaded = client.post(
                "/api/v1/media/photos", headers=headers,
                files={"image": ("synthetic.png", source.getvalue(), "image/png")},
            )
            uploaded.raise_for_status()
            media_id = uploaded.json()["id"]
            requested = client.post(
                "/api/v1/comics/generate", headers=headers,
                json={"media_ids": [media_id], "style": "治愈水彩"},
            )
            requested.raise_for_status()
            job_id = requested.json()["id"]
            deadline = time.monotonic() + 240
            while time.monotonic() < deadline:
                job_response = client.get(
                    f"/api/v1/comics/jobs/{job_id}", headers=headers)
                job_response.raise_for_status()
                job = job_response.json()
                if job["state"] in ("succeeded", "failed", "cancelled"):
                    break
                time.sleep(2)
            else:
                raise TimeoutError("Comic job did not finish within 240 seconds")
            if job["state"] != "succeeded":
                raise RuntimeError(f"Comic job {job['state']}: {job.get('error')}")

            result = client.get(f"/api/v1/agent/jobs/{job_id}/file", headers=headers)
            result.raise_for_status()
            with Image.open(BytesIO(result.content)) as collage:
                collage.verify()
            with Image.open(BytesIO(result.content)) as collage:
                assert collage.size == (1200, 1200)
                print({
                    "state": job["state"],
                    "progress": job["progress"],
                    "model": config.image,
                    "collage_size": collage.size,
                    "collage_bytes": len(result.content),
                    "image_calls": app.state.store.usage_summary()["calls"],
                })


if __name__ == "__main__":
    main()
