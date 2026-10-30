"""检查外部 WAV 上传、真实 ASR、报告生成到 DOCX 的完整链路。

仅使用共享的合成问候语，不使用用户录音。
"""
import hashlib
import io
import json
import secrets
import shutil
import sqlite3
import time
from pathlib import Path

import httpx
from docx import Document

username = "report_probe_" + secrets.token_hex(8)
registered = False
try:
    root = Path("/var/lib/miaoban")
    sources = list((root / "companion/greeting-cache").glob("*.wav"))
    if not sources:
        raise RuntimeError("No synthetic greeting cache; no user media will be read")
    content = sources[0].read_bytes()
    assert content[:4] == b"RIFF"
    with httpx.Client(base_url="http://127.0.0.1:18000", timeout=150, trust_env=False) as client:
        assert client.get("/api/v1/health").status_code == 200
        account = client.post("/api/v1/auth/register", json={"username": username, "password": secrets.token_urlsafe(24)})
        account.raise_for_status(); registered = True
        client.headers["Authorization"] = "Bearer " + account.json()["access_token"]
        upload = client.post("/api/v1/recordings", data={"mode": "meeting"},
                             files={"audio": ("synthetic-import.wav", content, "audio/wav")})
        upload.raise_for_status()
        job = client.post("/api/v1/reports/generate", params={"recording_id": upload.json()["id"], "kind": "meeting"})
        job.raise_for_status(); jid = job.json()["id"]
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            state = client.get(f"/api/v1/agent/jobs/{jid}"); state.raise_for_status()
            value = state.json()
            if value["state"] in ("succeeded", "failed"):
                break
            time.sleep(2)
        assert value["state"] == "succeeded", value.get("error", value["state"])
        transcript = value["result"]["transcript"]
        assert len(transcript.strip()) > 5
        doc = client.get(f"/api/v1/reports/{jid}/docx"); doc.raise_for_status()
        document = Document(io.BytesIO(doc.content))
        text = "".join(p.text for p in document.paragraphs)
        assert "录音完整原文" in text
        assert all(part in text for part in transcript.splitlines() if part.strip())
        print(json.dumps({"upload": 200, "job": value["state"], "synthetic_transcript": transcript,
                          "docx_bytes": len(doc.content), "full_transcript_in_docx": True,
                          "one_hour_real_audio_test": False, "physical_phone_test": False}, ensure_ascii=False))
finally:
    if registered:
        assert username.startswith("report_probe_") and len(username) == 29
        with sqlite3.connect("/var/lib/miaoban/auth.db", timeout=20) as db:
            db.execute("DELETE FROM sessions WHERE username=?", (username,))
            db.execute("DELETE FROM accounts WHERE username=?", (username,))
        users = Path("/var/lib/miaoban/users").resolve()
        folder = (users / hashlib.sha256(username.encode()).hexdigest()[:32]).resolve()
        assert folder.parent == users
        if folder.is_dir(): shutil.rmtree(folder)
