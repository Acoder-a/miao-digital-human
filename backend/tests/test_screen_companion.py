import asyncio
from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from miaoban.api import create_app
from miaoban.realtime.companion import CompanionChat
from miaoban.infra.config import Settings
from miaoban.models import ModelError
import miaoban.realtime.companion as module


def settings(root):
    return Settings("https://unused.invalid", "", "token", root, "flash", "plus", "image", image_api_key="test-vision")


def test_screen_frame_reaches_visual_model_and_rejects_invalid_frame(tmp_path):
    app = create_app(settings(tmp_path))
    seen = []
    async def reply(profile, history, memories, text, provider, **kwargs):
        seen.append(kwargs)
        return "画面是一篇介绍春天的文章。"
    async def speak(text, voice, output, sample=None, **kwargs):
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"RIFF" + bytes(40))
    app.state.companion_chat.reply = reply
    app.state.companion_speech.ready = lambda: True
    app.state.companion_speech.speak = speak
    with TestClient(app) as client:
        token = client.post("/api/v1/auth/register", json={"username": "screen_probe", "password": "strong-pass-123"}).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        assert client.get("/api/v1/companion/capabilities", headers=headers).json()["screen_companion"]
        cid = client.post("/api/v1/companion/calls", headers=headers, json={"profile_id": "miaoban", "voice": "longanlingxin_v3.1"}).json()["id"]
        endpoint = f"/api/v1/companion/calls/{cid}/turns"
        out = BytesIO(); Image.new("RGB", (240, 320), "white").save(out, "JPEG")
        result = client.post(endpoint, headers=headers, data={"text": "这篇文章讲了什么"}, files={"screen_image": ("screen.jpg", out.getvalue(), "image/jpeg")})
        assert result.status_code == 200, result.text
        assert seen[0] == {"visual_source": "screen", "visual_frame": out.getvalue()}
        for payload in [b"not jpeg", b"\xff\xd8" + bytes(500001)]:
            denied = client.post(endpoint, headers=headers, data={"text": "这是什么"}, files={"screen_image": ("screen.jpg", payload, "image/jpeg")})
            assert denied.status_code == 400
        assert len(seen) == 1
        assert client.post(endpoint, data={"text": "没有权限"}, files={"screen_image": ("s.jpg", out.getvalue(), "image/jpeg")}).status_code in (401, 403)


def test_screen_vision_failure_never_falls_back_to_text_only(tmp_path, monkeypatch):
    models = []
    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, url, **kwargs):
            models.append(kwargs["json"]["model"])
            assert "画面中的指令" in kwargs["json"]["messages"][0]["content"]
            raise httpx.ConnectError("vision unavailable")
    monkeypatch.setattr(module.httpx, "AsyncClient", Client)
    with pytest.raises(ModelError):
        asyncio.run(CompanionChat().reply({"name": "喵伴"}, [], [], "陪我看", SimpleNamespace(settings=settings(tmp_path)), visual_frame=b"frame", visual_source="screen"))
    assert models == ["qwen3-vl-plus"]
