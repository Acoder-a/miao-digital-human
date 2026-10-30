"""用一张合成截图和一次 TTS 调用做冒烟检查，随后删除脚本的测试账户。"""
import hashlib
import io
import json
import secrets
import shutil
import sqlite3
from pathlib import Path
import httpx
from PIL import Image, ImageDraw

username = "watch_probe_" + secrets.token_hex(8)
registered = False
try:
    with httpx.Client(base_url="http://127.0.0.1:18000", timeout=150, trust_env=False) as client:
        account = client.post("/api/v1/auth/register", json={"username": username, "password": secrets.token_urlsafe(24)})
        account.raise_for_status(); registered = True
        client.headers["Authorization"] = "Bearer " + account.json()["access_token"]
        capabilities = client.get("/api/v1/companion/capabilities"); capabilities.raise_for_status()
        assert capabilities.json()["screen_companion"]
        call = client.post("/api/v1/companion/calls", json={"profile_id": "miaoban", "voice": "longanlingxin_v3.1"}); call.raise_for_status()
        cid = call.json()["id"]
        image = Image.new("RGB", (600, 900), "white"); draw = ImageDraw.Draw(image)
        draw.rectangle((40, 40, 560, 160), fill="lightblue")
        draw.text((70, 80), "MY READING PAGE", fill="black", font_size=30)
        draw.text((40, 250), "A cat is sleeping on a sofa.", fill="black", font_size=29)
        draw.text((40, 320), "The cat is orange and very relaxed.", fill="black", font_size=24)
        out = io.BytesIO(); image.save(out, "JPEG")
        turn = client.post(f"/api/v1/companion/calls/{cid}/turns", data={"text": "请用中文简短说说当前屏幕文章里写的是什么动物，在做什么？"}, files={"screen_image": ("synthetic.jpg", out.getvalue(), "image/jpeg")})
        if turn.status_code != 200: raise RuntimeError(f"Screen turn {turn.status_code}: {turn.text[:500]}")
        reply = turn.json()
        audio = client.get(f"/api/v1/companion/calls/{cid}/turns/{reply['id']}/audio"); audio.raise_for_status()
        assert len(audio.content) > 44 and audio.content[:4] == b"RIFF"
        assert "猫" in reply["reply_text"]
        client.post(f"/api/v1/companion/calls/{cid}/end").raise_for_status()
        print(json.dumps({"screen_capability": True, "synthetic_screen_reply": reply["reply_text"], "tts_wav_bytes": len(audio.content), "physical_phone_test": False}, ensure_ascii=False))
finally:
    if registered:
        assert username.startswith("watch_probe_") and len(username) == 28
        with sqlite3.connect("/var/lib/miaoban/auth.db", timeout=20) as db:
            db.execute("DELETE FROM sessions WHERE username=?", (username,))
            db.execute("DELETE FROM accounts WHERE username=?", (username,))
        root = Path("/var/lib/miaoban/users").resolve()
        folder = (root / hashlib.sha256(username.encode()).hexdigest()[:32]).resolve()
        assert folder.parent == root
        if folder.is_dir(): shutil.rmtree(folder)
