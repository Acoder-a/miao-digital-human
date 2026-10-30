import asyncio
import io
import json
import wave

import httpx

from miaoban.cloud_speech import CloudCompanionSpeech


def _sample(tmp_path):
    target = tmp_path / "sample.wav"
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x01\x00" * 16000)
    target.write_bytes(buffer.getvalue())
    return target


def test_cloud_call_asr_accepts_native_result_and_keeps_existing_key(tmp_path):
    async def check():
        speech = CloudCompanionSpeech("private-test-key", "https://workspace.example/api/v1/images")
        await speech.client.aclose()

        def respond(request):
            assert request.headers["Authorization"] == "Bearer private-test-key"
            body = json.loads(request.content)
            assert body["model"] == "qwen3-asr-flash"
            assert body["input"]["messages"][0]["content"][0]["audio"].startswith("data:audio/wav;base64,")
            return httpx.Response(200, json={"output": {"choices": [
                {"message": {"content": [{"text": "今天有点累"}]}}]}})

        speech.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            result = await speech.recognize_short(_sample(tmp_path))
            assert result == {"transcript": "今天有点累", "engine": "qwen3-asr-flash"}
        finally:
            await speech.close()
    asyncio.run(check())


def test_cloud_failure_requests_local_fallback_without_repeated_delay(tmp_path):
    async def check():
        attempts = []
        speech = CloudCompanionSpeech("test-key", "https://workspace.example/api/v1/images")
        await speech.client.aclose()

        def unavailable(request):
            attempts.append(request)
            raise httpx.ReadTimeout("simulated outage", request=request)

        speech.client = httpx.AsyncClient(transport=httpx.MockTransport(unavailable))
        try:
            sample = _sample(tmp_path)
            assert await speech.recognize_short(sample) is None
            assert await speech.recognize_short(sample) is None
            assert len(attempts) == 1
        finally:
            await speech.close()
    asyncio.run(check())
