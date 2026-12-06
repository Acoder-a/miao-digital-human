"""用同一音色完成两段合成对话，仅删除本次探测数据。"""
import hashlib
import json
import secrets
import shutil
import sqlite3
from pathlib import Path
import httpx

username = "persona_probe_" + secrets.token_hex(8)
registered = False
try:
    with httpx.Client(base_url="http://127.0.0.1:18000", timeout=150, trust_env=False) as client:
        account = client.post("/api/v1/auth/register", json={"username": username, "password": secrets.token_urlsafe(24)})
        account.raise_for_status(); registered = True
        client.headers["Authorization"] = "Bearer " + account.json()["access_token"]
        results = []
        for selected in ("gentle", "sassy"):
            saved = client.put("/api/v1/companion/personality", json={"personality": selected})
            saved.raise_for_status()
            assert client.get("/api/v1/companion/capabilities").json()["personality"] == selected
            call = client.post("/api/v1/companion/calls", json={"profile_id": "miaoban", "voice": "longanlingxin_v3.1"})
            call.raise_for_status(); cid = call.json()["id"]
            reply = client.post(f"/api/v1/companion/calls/{cid}/turns", data={"text": "我今天又拖到最后一刻才开始做任务，陪我聊两句。", "voice": "longanlingxin_v3.1"})
            reply.raise_for_status(); turn = reply.json()
            audio = client.get(f"/api/v1/companion/calls/{cid}/turns/{turn['id']}/audio")
            audio.raise_for_status()
            assert audio.content[:4] == b"RIFF" and len(audio.content) > 44
            client.post(f"/api/v1/companion/calls/{cid}/end").raise_for_status()
            results.append({"personality": selected, "reply": turn["reply_text"], "audio_bytes": len(audio.content)})
        print(json.dumps({"same_voice": "longanlingxin_v3.1", "results": results, "physical_phone_test": False}, ensure_ascii=False))
finally:
    if registered:
        assert username.startswith("persona_probe_") and len(username) == len("persona_probe_") + 16
        with sqlite3.connect("/var/lib/miaoban/auth.db", timeout=20) as db:
            db.execute("DELETE FROM sessions WHERE username=?", (username,))
            db.execute("DELETE FROM accounts WHERE username=?", (username,))
        root = Path("/var/lib/miaoban/users").resolve()
        folder = (root / hashlib.sha256(username.encode()).hexdigest()[:32]).resolve()
        assert folder.parent == root
        if folder.is_dir(): shutil.rmtree(folder)
