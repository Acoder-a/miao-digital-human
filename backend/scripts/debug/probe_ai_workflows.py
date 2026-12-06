"""Real AI API smoke checks in an isolated database with synthetic content."""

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


def done(client, headers, job_id):
    for _ in range(180):
        response = client.get(f"/api/v1/agent/jobs/{job_id}", headers=headers)
        response.raise_for_status()
        job = response.json()
        if job["state"] in ("succeeded", "failed", "cancelled"):
            assert job["state"] == "succeeded", f"{job_id}: {job['error']}"
            return job
        time.sleep(1)
    raise AssertionError(f"Job timeout: {job_id}")


def main():
    for line in (Path(__file__).resolve().parents[2] / ".env").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            os.environ[name] = value
    env = Settings.from_env()
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings(env.base_url, env.api_key, "probe-app-token", Path(folder),
                            env.flash, env.plus, env.image, env.image_api_key, env.image_endpoint)
        app = create_app(settings)
        headers = {"X-Miaoban-Token": settings.app_token}
        with TestClient(app) as client:
            health = client.get("/api/v1/health").json()
            assert health["audio_verified"]
            text = "测试会议：明天下午三点开会，记得带上项目资料。"
            response = client.post("/api/v1/reports/from-text", headers=headers,
                json={"kind": "meeting", "transcript": text})
            response.raise_for_status()
            text_job = done(client, headers, response.json()["id"])
            assert text_job["result"]["transcript"] == text

            audio_path = Path(os.environ["TEMP"]) / "miaoban-speech-probe.wav"
            with audio_path.open("rb") as stream:
                response = client.post("/api/v1/recordings", headers=headers,
                    files={"audio": ("probe.wav", stream, "audio/wav")},
                    data={"mode": "meeting"})
            response.raise_for_status()
            recording_id = response.json()["id"]
            response = client.post("/api/v1/reports/generate", headers=headers,
                params={"recording_id": recording_id, "kind": "meeting"})
            response.raise_for_status()
            audio_job = done(client, headers, response.json()["id"])
            assert "项目资料" in audio_job["result"]["transcript"]
            report = client.get(f"/api/v1/reports/{audio_job['id']}", headers=headers)
            report.raise_for_status()
            assert report.json()["data"]["recording_id"] == recording_id

            response = client.post("/api/v1/tasks/extract", headers=headers,
                json={"text": text})
            response.raise_for_status()
            task_job = done(client, headers, response.json()["id"])
            assert task_job["result"]["tasks"]
            task_id = task_job["result"]["tasks"][0]["id"]
            response = client.post(f"/api/v1/tasks/{task_id}/confirm", headers=headers)
            response.raise_for_status()
            assert response.json()["status"] == "confirmed"

            response = client.post("/api/v1/memories/search", headers=headers,
                json={"question": "会议带什么资料？"})
            response.raise_for_status()
            memory_job = done(client, headers, response.json()["id"])
            assert memory_job["result"]["sources"]
            assert memory_job["result"]["answer"]
            response = client.post("/api/v1/expressions/play", headers=headers,
                                   params={"event": "success"})
            response.raise_for_status()
            assert response.json()["expression_id"] == "laugh"
            print(json.dumps({"text_report": text_job["state"],
                "audio_report": audio_job["state"], "task_extract": task_job["state"],
                "memory_search": memory_job["state"], "expression": "succeeded"},
                ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
