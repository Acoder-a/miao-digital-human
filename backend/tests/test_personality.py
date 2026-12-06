import asyncio
import json
import io
import wave
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from miaoban.api import create_app
from miaoban.infra.config import Settings
from miaoban.realtime.companion import CompanionChat, CompanionStore
from miaoban.models.tts import CloudCompanionSpeech
from miaoban.realtime.personality import catalogue, dialogue_style


def test_selection_persists_and_isolated_accounts_apply_to_desktop_turn(tmp_path):
    settings = Settings("https://unused.invalid", "", "token", tmp_path, "flash", "plus", "image")
    app = create_app(settings)
    seen = []
    async def reply(profile, *args, **kwargs):
        seen.append(("text", profile["personality"]))
        return "你这待办都长年轮了，先挑最小的一件，我陪你做。"
    async def speak(text, voice, output, sample=None, **kwargs):
        seen.append(("speech", kwargs["personality"]))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"RIFF" + bytes(40))
    app.state.companion_chat.reply = reply
    app.state.companion_speech.speak = speak
    app.state.companion_speech.ready = lambda: True
    with TestClient(app) as client:
        def account(name):
            token = client.post("/api/v1/auth/register", json={"username": name, "password": "strong-pass-123"}).json()["access_token"]
            return {"Authorization": "Bearer " + token}
        one, two = account("personality_one"), account("personality_two")
        endpoint = "/api/v1/companion/personality"
        assert client.put(endpoint, json={"personality": "sassy"}).status_code == 401
        assert client.put(endpoint, headers=one, json={"personality": "unknown"}).status_code == 400
        assert client.put(endpoint, headers=one, json={"personality": "sassy"}).status_code == 200
        assert client.get("/api/v1/companion/capabilities", headers=one).json()["personality"] == "sassy"
        assert client.get("/api/v1/companion/capabilities", headers=two).json()["personality"] == "gentle"
        cid = client.post("/api/v1/companion/calls", headers=one, json={"profile_id": "miaoban"}).json()["id"]
        turn = f"/api/v1/companion/calls/{cid}/turns"
        assert client.post(turn, headers=one, data={"text": "又拖延了"}).status_code == 200
        assert seen == [("text", "sassy"), ("speech", "sassy")]
        client.put(endpoint, headers=one, json={"personality": "rational"})
        assert client.post(turn, headers=one, data={"text": "现在怎么办"}).status_code == 200
        assert seen[-2:] == [("text", "rational"), ("speech", "rational")]
    db = tmp_path / "persist.db"
    CompanionStore(db).set_personality("shy")
    assert CompanionStore(db).personality() == "shy"


def test_character_prompt_and_tts_really_change(tmp_path):
    async def exercise():
        captured = []
        def respond(request):
            if request.method == "GET":
                buffer = io.BytesIO()
                with wave.open(buffer, "wb") as audio:
                    audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(24000)
                    audio.writeframes(bytes(480))
                return httpx.Response(200, content=buffer.getvalue())
            body = json.loads(request.content); captured.append(body["input"])
            return httpx.Response(200, json={"output": {"audio": {"url": "https://audio.oss-cn-beijing.aliyuncs.com/a.wav"}}})
        speech = CloudCompanionSpeech("key", "https://test.example/api")
        await speech.client.aclose()
        speech.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            for selected in ("gentle", "sassy", "sassy", "sassy"):
                await speech.speak("先做一件小事。", speech.DEFAULT_VOICE, tmp_path / "a.wav",
                                   personality=selected, emotion={2: "comfort", 3: "sad"}.get(len(captured)))
        finally:
            await speech.close()
        assert captured[0]["voice"] == captured[1]["voice"]  # Personality isn't a disguised voice switch.
        assert captured[0]["instruction"] != captured[1]["instruction"]
        assert captured[0]["rate"] < captured[1]["rate"]
        assert captured[2]["rate"] == .95 and "本轮情绪表达优先" in captured[2]["instruction"]
        assert captured[3]["rate"] == .95 and "收起玩笑" in captured[3]["instruction"]
        prompts = []
        async def request(model, messages, **kwargs):
            prompts.append(messages[0]["content"])
            return {"choices": [{"message": {"content": "先做一件小事。"}}]}
        provider = SimpleNamespace(settings=SimpleNamespace(image_api_key="", api_key="key", local_text_only=False, flash="flash"), request=request)
        chat = CompanionChat()
        for selected in ("gentle", "sassy"):
            await chat.reply({"name": "喵伴", "personality": selected}, [], [], "今天不开心", provider)
        assert prompts[0] != prompts[1]
        assert "嘴硬心软" in prompts[1] and "收起毒舌" in prompts[1]
    asyncio.run(exercise())
    assert len(catalogue()) == 6
    assert "轻柔安慰" in dialogue_style("invalid")


def test_realtime_greeting_and_turn_receive_selected_personality(tmp_path):
    app = create_app(Settings("https://unused.invalid", "", "token", tmp_path, "flash", "plus", "image"))
    seen = []
    async def speak(text, voice, output, sample=None, **kwargs):
        seen.append(("speech", kwargs["personality"]))
        output.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(output), "wb") as audio:
            audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(24000)
            audio.writeframes(bytes(480))
    async def reply(profile, *args, **kwargs):
        seen.append(("text", profile["personality"]))
        return "先把最小的一件事搞定，我陪你。"
    app.state.companion_speech.ready = lambda: True
    app.state.companion_speech.speak = speak
    app.state.companion_chat.reply = reply
    headers = {"X-Miaoban-Token": "token"}
    with TestClient(app) as client:
        client.put("/api/v1/companion/personality", headers=headers, json={"personality": "sassy"}).raise_for_status()
        cid = client.post("/api/v1/companion/calls", headers=headers, json={"profile_id": "miaoban"}).json()["id"]
        with client.websocket_connect(f"/api/v1/companion/calls/{cid}/realtime", headers=headers) as ws:
            greeting = None
            while True:
                message = ws.receive()
                if message.get("text"):
                    event = json.loads(message["text"])
                    assert event["type"] != "error", event
                    if event["type"] == "greeting": greeting = event["text"]
                    if event.get("state") == "listening": break
            assert greeting and "吐槽" in greeting
            ws.send_json({"type": "text", "text": "又拖延了"})
            while True:
                message = ws.receive()
                if message.get("text"):
                    event = json.loads(message["text"])
                    assert event["type"] != "error", event
                    if event["type"] == "audio_done": break
            ws.send_json({"type": "end"})
    assert seen == [("speech", "sassy"), ("text", "sassy"), ("speech", "sassy")]
