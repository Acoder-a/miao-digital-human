"""Real model workflow test using synthetic meeting text; never prints secrets."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import json
import os
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from miaoban.api import create_app
from miaoban.infra.config import Settings


def main():
    with tempfile.TemporaryDirectory() as folder:
        env = Settings.from_env()
        settings = Settings(env.base_url, env.api_key, "probe-app-token", Path(folder),
                            env.flash, env.plus, env.image)
        app = create_app(settings)
        headers = {"X-Miaoban-Token": settings.app_token}
        with TestClient(app) as client:
            response = client.post("/api/v1/reports/from-text", headers=headers,
                json={"kind": "meeting", "transcript": "测试会议原文：大家决定本周五提交原型图。小王负责整理页面截图。"})
            assert response.status_code == 200, response.text
            job_id = response.json()["id"]
            for _ in range(120):
                job = client.get(f"/api/v1/agent/jobs/{job_id}", headers=headers).json()
                if job["state"] in ("succeeded", "failed"):
                    break
                time.sleep(0.5)
            report = app.state.store.report(job_id)
            tasks = app.state.store.suggestions()
            print(json.dumps({"state": job["state"], "error": job.get("error"),
                              "report_saved": report is not None,
                              "has_transcript": bool(report and report["data"].get("transcript")),
                              "pending_tasks": sum(1 for t in tasks if not t["confirmed"]),
                              "usage": app.state.store.usage_summary()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
