import asyncio
from fastapi.testclient import TestClient
from io import BytesIO
from PIL import Image
from types import SimpleNamespace

from miaoban.api import create_app
from miaoban.realtime.companion import CompanionChat, CompanionStore
import miaoban.realtime.companion as companion_module
from miaoban.infra.config import Settings


def _settings(root):
    return Settings("https://api.qnaigc.com/v1", "", "local-token", root,
                    "unused", "unused", "unused")


def test_memories_survive_reopen_and_remain_per_person(tmp_path):
    db = tmp_path / "user-one" / "companion.db"
    store = CompanionStore(db)
    alice = store.create_profile("阿宁", "zf_001", None, None, False)
    bob = store.create_profile("阿远", "zm_009", None, None, False)
    first = store.start_call(alice["id"])
    store.save_turn(first["id"], "我周五要去杭州看妈妈", "一路顺利", None)
    store.end_call(first["id"])

    reopened = CompanionStore(db)
    again = reopened.start_call(alice["id"])
    memories = reopened.related_memories(alice["id"], "周五杭州见妈妈")
    assert len(memories) == 1
    assert "杭州" in memories[0]["content"]
    assert reopened.related_memories(bob["id"], "杭州") == []
    assert CompanionStore(tmp_path / "user-two" / "companion.db").memories(alice["id"]) == []
    assert reopened.delete_memory(alice["id"], memories[0]["id"])
    assert reopened.related_memories(alice["id"], "杭州") == []
    assert reopened.turns(first["id"])[0]["user_text"].startswith("我周五")
    assert reopened.call(again["id"])["ended_at"] is None


def test_companion_api_recalls_and_can_forget_without_cross_account_leak(tmp_path):
    app = create_app(_settings(tmp_path))
    seen = []

    async def fake_reply(profile, history, memories, user_text, provider):
        seen.append((profile["name"], [m["content"] for m in memories]))
        return "我在听，你可以继续说。"

    async def fake_speak(text, voice, output, sample=None, **kwargs):
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"RIFF" + b"\x00" * 40)

    app.state.companion_chat.reply = fake_reply
    app.state.companion_speech.ready = lambda: True
    app.state.companion_speech.speak = fake_speak
    with TestClient(app) as client:
        def account(phone):
            r = client.post("/api/v1/auth/register",
                            json={"username": phone, "password": "strong-pass-123"})
            assert r.status_code == 200, r.text
            return {"Authorization": "Bearer " + r.json()["access_token"]}

        one, two = account("13800000031"), account("13800000032")
        created = client.post("/api/v1/companion/profiles", headers=one,
                              data={"name": "阿宁", "voice": "zf_001"})
        assert created.status_code == 200, created.text
        pid = created.json()["id"]
        assert client.get("/api/v1/companion/profiles", headers=two).json() == []
        denied = client.post("/api/v1/companion/calls", headers=two,
                             json={"profile_id": pid, "voice": "zf_001"})
        assert denied.status_code == 404

        def call_and_say(message):
            start = client.post("/api/v1/companion/calls", headers=one,
                                json={"profile_id": pid, "voice": "zf_001"})
            assert start.status_code == 200, start.text
            cid = start.json()["id"]
            turn = client.post(f"/api/v1/companion/calls/{cid}/turns", headers=one,
                               data={"text": message, "voice": "zf_001"})
            assert turn.status_code == 200, turn.text
            assert client.post(f"/api/v1/companion/calls/{cid}/end",
                               headers=one).status_code == 200

        call_and_say("周五要去杭州看妈妈")
        call_and_say("还记得周五杭州的事吗")
        assert seen[0][1] == []
        assert any("杭州" in entry for entry in seen[1][1])
        memories = client.get(f"/api/v1/companion/profiles/{pid}/memories",
                              headers=one).json()
        assert len(memories) == 2
        for item in memories:
            assert client.delete(
                f"/api/v1/companion/profiles/{pid}/memories/{item['id']}",
                headers=one).status_code == 200
        call_and_say("还记得杭州吗")
        assert seen[2][1] == []
        assert client.get(f"/api/v1/companion/profiles/{pid}/memories",
                          headers=two).status_code == 404


def test_person_photo_is_available_while_anime_service_is_unavailable(tmp_path):
    app = create_app(_settings(tmp_path))
    photo = BytesIO()
    Image.new("RGB", (64, 64), (80, 120, 150)).save(photo, "PNG")
    with TestClient(app) as client:
        token = client.post("/api/v1/auth/register", json={
            "username": "13800000033", "password": "strong-pass-123"
        }).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        response = client.post("/api/v1/companion/profiles", headers=headers,
                               data={"name": "阿宁", "voice": "zf_001", "consent": "true"},
                               files={"photo": ("photo.png", photo.getvalue(), "image/png")})
        assert response.status_code == 200, response.text
        profile = response.json()
        assert profile["has_photo"] is True
        assert profile["avatar_state"] == "unavailable"
        portrait = client.get(f"/api/v1/companion/profiles/{profile['id']}/avatar",
                              headers=headers)
        assert portrait.status_code == 200
        assert portrait.content == photo.getvalue()
        assert client.post(f"/api/v1/companion/profiles/{profile['id']}/avatar/retry",
                           headers=headers).status_code == 503
        # Deletion must not depend on the obsolete avatar inference service.
        removed = client.delete(f"/api/v1/companion/profiles/{profile['id']}",
                                headers=headers)
        assert removed.status_code == 200, removed.text
        assert client.get(f"/api/v1/companion/profiles/{profile['id']}/avatar",
                          headers=headers).status_code == 404


def test_companion_avatar_source_video_is_saved_and_removed_with_profile(tmp_path):
    store = CompanionStore(tmp_path / "companion.sqlite3")
    source_video = tmp_path / "avatar-source.mp4"
    source_video.write_bytes(b"private-avatar-video")

    profile = store.create_profile(
        "阿宁", "longanlingxin_v3.1", None, None, True,
        avatar_video_path=str(source_video),
    )

    assert store.profile(profile["id"])["avatar_video_path"] == str(source_video)
    assert str(source_video) in store.delete_profile(profile["id"])


def test_companion_uses_current_frame_with_vision_model(tmp_path, monkeypatch):
    requests = []

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "我能看到你在微笑。"}}]}

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, **kwargs):
            requests.append((url, kwargs["json"]))
            return Response()

    monkeypatch.setattr(companion_module.httpx, "AsyncClient", Client)
    settings = Settings("https://unused.invalid", "", "token", tmp_path,
                        "flash", "plus", "image",
                        image_api_key="vision-key")
    result = asyncio.run(CompanionChat().reply(
        {"name": "喵伴"}, [], [], "你看得到我吗",
        SimpleNamespace(settings=settings),
        visual_frame=b"\xff\xd8" + b"frame" * 24 + b"\xff\xd9",
    ))

    assert result == "我能看到你在微笑。"
    assert requests[0][1]["model"] == "qwen3-vl-plus"
    content = requests[0][1]["messages"][-1]["content"]
    assert content[0]["type"] == "image_url"
    assert content[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "你看得到我吗" in content[1]["text"]
