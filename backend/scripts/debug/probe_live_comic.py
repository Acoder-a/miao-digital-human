"""Exercise the running API with previously uploaded, user-selected comic photos."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import json
import os
import sys
import time
from pathlib import Path

import httpx

from miaoban.infra.config import Settings
from miaoban.infra.store import Store


for line in (Path(__file__).resolve().parents[2] / ".env").read_text(encoding="utf-8").splitlines():
    if line and not line.startswith("#") and "=" in line:
        name, value = line.split("=", 1)
        os.environ[name] = value
settings = Settings.from_env()
count = int(sys.argv[1]) if len(sys.argv) > 1 else 1
source = next(j for j in Store(settings.data_dir / "miaoban.db").jobs()
              if j.kind == "comic" and j.state == "failed" and
              sum(s.action == "inspect_image" for s in j.steps) >= count)
ids = [s.input["media_id"] for s in source.steps if s.action == "inspect_image"]
headers = {"X-Miaoban-Token": settings.app_token}
with httpx.Client(base_url="http://127.0.0.1:8000", headers=headers, timeout=30) as client:
    health = client.get("/api/v1/health")
    health.raise_for_status()
    print("HEALTH=OK", flush=True)
    suggested = client.post("/api/v1/comics/captions", json={"media_ids": ids[:count]})
    suggested.raise_for_status()
    captions = [item["caption"] for item in suggested.json()["suggestions"]]
    print("CAPTIONS", suggested.json()["model"], len(captions), flush=True)
    response = client.post("/api/v1/comics/generate", json={"media_ids": ids[:count],
        "style": "复古漫画", "captions": captions, "layout": "story"})
    response.raise_for_status()
    job_id = response.json()["id"]
    print("JOB_CREATED", count, flush=True)
    for _ in range(240):
        response = client.get(f"/api/v1/comics/jobs/{job_id}")
        response.raise_for_status()
        job = response.json()
        if job["state"] in ("succeeded", "failed", "cancelled"):
            print("JOB", json.dumps({"id": job_id, "state": job["state"],
                                     "progress": job["progress"], "error": job["error"]}, ensure_ascii=False), flush=True)
            if job["state"] == "succeeded":
                result = client.get(f"/api/v1/agent/jobs/{job_id}/file")
                result.raise_for_status()
                print("COLLAGE_BYTES", len(result.content), flush=True)
                captions[0] = "今天真开心~"
                revised = client.patch(f"/api/v1/comics/jobs/{job_id}/composition",
                    json={"captions": captions, "layout": "grid"})
                revised.raise_for_status()
                final = client.get(f"/api/v1/agent/jobs/{job_id}/file")
                final.raise_for_status()
                assert final.content != result.content
                print("RELAYOUT_OK", revised.json()["count"], len(final.content), flush=True)
            break
        time.sleep(3)
    else:
        print("JOB_POLL_TIMEOUT", job_id, flush=True)
