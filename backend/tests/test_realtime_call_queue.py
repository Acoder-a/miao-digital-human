import asyncio
import base64
import io
import json
import wave

from fastapi.testclient import TestClient

from miaoban.api import create_app
from miaoban.infra.config import Settings
from miaoban.models import AudioInputAdapter


def test_speech_onsets_and_next_commit_do_not_cancel_current_recognition(tmp_path, monkeypatch):
    completed = []
    cancelled = []

    async def transcribe(self, path, **kwargs):
        try:
            await asyncio.sleep(.15)
            assert path.exists()
            completed.append(path.name)
            return {"transcript": "你好喵伴", "engine": "simulated-slow-asr"}
        except asyncio.CancelledError:
            cancelled.append(path.name)
            raise

    monkeypatch.setattr(AudioInputAdapter, "transcribe", transcribe)
    app = create_app(Settings("https://unused.invalid", "", "test-token", tmp_path,
                              "unused", "unused", "unused"))
    speech = app.state.companion_speech
    speech.ready = lambda: True

    async def speak(text, voice, output, sample=None, **kwargs):
        output.parent.mkdir(parents=True, exist_ok=True)
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(24000)
            wav.writeframes(b"\x01\x00" * 2400)
        output.write_bytes(buffer.getvalue())

    async def reply(*args, **kwargs):
        return "你好，我听到了。"

    speech.speak = speak
    app.state.companion_chat.reply = reply
    headers = {"X-Miaoban-Token": "test-token"}
    with TestClient(app) as client:
        call = client.post("/api/v1/companion/calls", headers=headers,
                           json={"profile_id": "miaoban", "voice": speech.DEFAULT_VOICE}).json()
        with client.websocket_connect(
                f"/api/v1/companion/calls/{call['id']}/realtime?voice={speech.DEFAULT_VOICE}",
                headers=headers) as ws:
            while ws.receive_json().get("type") != "greeting":
                pass
            # 读取问候语音频及其末尾的监听状态事件。
            while True:
                message = ws.receive()
                if message.get("text") and '"state":"listening"' in message["text"]:
                    break
            ws.send_json({"type": "speech_start"})
            ws.send_bytes(b"\x20\x03" * 16000)
            ws.send_json({"type": "commit"})
            while ws.receive_json().get("state") != "recognizing":
                pass
            # 模拟实机日志：ASR 完成前可能收到多次语音起始事件。
            for _ in range(6):
                ws.send_json({"type": "speech_start"})
            ws.send_bytes(b"\x20\x03" * 16000)
            ws.send_json({"type": "commit"})
            turns, audio = 0, 0
            while turns < 2 or audio < 2:
                message = ws.receive()
                if message.get("bytes"):
                    audio += 1
                elif message.get("text"):
                    import json
                    event = json.loads(message["text"])
                    assert event["type"] != "error", event
                    turns += event["type"] == "turn"
            ws.send_json({"type": "end"})
        assert len(completed) == 2
        assert cancelled == []


def test_visual_frame_is_consumed_by_the_same_realtime_turn_only(tmp_path):
    app = create_app(Settings("https://unused.invalid", "", "test-token", tmp_path,
                              "unused", "unused", "unused",
                              image_api_key="test-vision-key"))
    speech = app.state.companion_speech
    speech.ready = lambda: True
    seen_frames = []

    async def speak(text, voice, output, sample=None, **kwargs):
        output.parent.mkdir(parents=True, exist_ok=True)
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(24000)
            wav.writeframes(b"\x01\x00" * 1200)
        output.write_bytes(buffer.getvalue())

    async def reply(*args, **kwargs):
        seen_frames.append(kwargs.get("visual_frame"))
        return "我收到这一轮了。"

    speech.speak = speak
    app.state.companion_chat.reply = reply
    headers = {"X-Miaoban-Token": "test-token"}
    jpeg = b"\xff\xd8" + b"camera-frame" * 12 + b"\xff\xd9"

    with TestClient(app) as client:
        call = client.post("/api/v1/companion/calls", headers=headers,
                           json={"profile_id": "miaoban",
                                 "voice": speech.DEFAULT_VOICE}).json()
        with client.websocket_connect(
                f"/api/v1/companion/calls/{call['id']}/realtime?voice={speech.DEFAULT_VOICE}",
                headers=headers) as ws:
            def next_event(kind):
                while True:
                    message = ws.receive()
                    if message.get("text"):
                        event = json.loads(message["text"])
                        if event.get("type") == "error":
                            raise AssertionError(event)
                        if event.get("type") == kind:
                            return event

            next_event("greeting")
            next_event("state")  # synthesizing
            while True:
                event = next_event("state")
                if event.get("state") == "listening":
                    break
            ws.send_json({"type": "visual_frame",
                          "jpeg": base64.b64encode(jpeg).decode("ascii")})
            next_event("visual_ready")
            ws.send_json({"type": "text", "text": "你现在看得到我吗"})
            next_event("turn")
            assert seen_frames == [jpeg]

            # 视频帧只作为当前轮上下文，不写入长期视觉记忆。
            ws.send_json({"type": "text", "text": "下一句"})
            next_event("turn")
            assert seen_frames == [jpeg, None]
            ws.send_json({"type": "end"})
