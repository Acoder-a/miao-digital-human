import asyncio
from pathlib import Path

import httpx

from miaoban.cloud_speech import CloudCompanionSpeech


def test_tts_and_model_bound_voice_enrollment_use_existing_key(tmp_path: Path):
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.headers.get("authorization") == "Bearer image-key" or \
            request.method == "GET"
        if request.url.path.endswith("/SpeechSynthesizer"):
            return httpx.Response(200, json={"output": {"audio": {
                "url": "http://audio.oss-cn-beijing.aliyuncs.com/voice.wav"}}})
        if request.method == "GET":
            import io, wave
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as audio:
                audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(24000)
                audio.writeframes(bytes(480))
            return httpx.Response(200, content=buffer.getvalue())
        if request.url.path.endswith("/customization"):
            body = __import__("json").loads(request.content)
            assert body["model"] == "voice-enrollment"
            assert body["input"]["target_model"] == CloudCompanionSpeech.MODEL
            return httpx.Response(200, json={"output": {
                "voice_id": CloudCompanionSpeech.MODEL + "-example"}})
        raise AssertionError(request.url)

    async def exercise():
        speech = CloudCompanionSpeech(
            "image-key",
            "https://workspace.cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/generation",
            "https://example.com")
        await speech.client.aclose()
        speech.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            voice = await speech.create_voice("https://example.com/sample.wav", "mbsample")
            output = tmp_path / "reply.wav"
            await speech.speak("你好", voice, output)
            assert output.read_bytes().startswith(b"RIFF")
            assert requests[2].url.scheme == "https"
        finally:
            await speech.close()

    asyncio.run(exercise())
