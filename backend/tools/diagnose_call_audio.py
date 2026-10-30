"""通过隔离的旧版通话检查问候语传输，不打印密钥或对话文本。"""
import asyncio
import io
import json
import os
from pathlib import Path
import wave
import struct
import math
import httpx
import websockets


async def main():
    env_file = Path(os.environ.get("DIAGNOSTIC_ENV", "/etc/miaoban.env"))
    values = dict(line.split("=", 1) for line in env_file.read_text(encoding="utf-8-sig").splitlines()
                  if "=" in line and not line.startswith("#"))
    headers = {"X-Miaoban-Token": values["MIAOBAN_APP_TOKEN"]}
    origin = os.environ.get("DIAGNOSTIC_ORIGIN", "http://127.0.0.1:18000")
    async with httpx.AsyncClient(headers=headers, timeout=15, trust_env=False) as client:
        response = await client.post(origin + "/api/v1/companion/calls", json={
            "profile_id": "miaoban", "voice": "longanlingxin_v3.1"})
        response.raise_for_status()
        call_id = response.json()["id"]
        try:
            url = origin.replace("http", "ws", 1) + f"/api/v1/companion/calls/{call_id}/realtime?voice=longanlingxin_v3.1"
            async with websockets.connect(url, additional_headers=headers, max_size=12000000) as ws:
                audio_count = 0
                async with asyncio.timeout(110):
                    async for message in ws:
                        if isinstance(message, bytes):
                            audio_count += 1
                            with wave.open(io.BytesIO(message)) as audio:
                                pcm = audio.readframes(len(message))
                                samples = struct.unpack('<' + 'h' * (len(pcm) // 2), pcm) if audio.getsampwidth() == 2 else ()
                                rms = math.sqrt(sum(x*x for x in samples) / max(1, len(samples)))
                                print(json.dumps({"audio_bytes": len(message), "seconds": audio.getnframes()/audio.getframerate(),
                                                  "sample_rate": audio.getframerate(), "rms": round(rms, 2)}), flush=True)
                            if audio_count == 1 and os.environ.get("DIAGNOSTIC_ROUNDTRIP") == "1":
                                # 仅重放合成问候语，不使用用户录音；短语音探测采用线性重采样即可。
                                assert audio.getnchannels() == 1 and audio.getsampwidth() == 2
                                count = int(len(samples) * 16000 / audio.getframerate())
                                resampled = []
                                for index in range(count):
                                    position = index * audio.getframerate() / 16000
                                    left = int(position)
                                    fraction = position - left
                                    right = min(left + 1, len(samples) - 1)
                                    resampled.append(round(samples[left] * (1 - fraction) + samples[right] * fraction))
                                incoming = struct.pack('<' + 'h' * len(resampled), *resampled)
                                await ws.send(json.dumps({"type": "speech_start"}))
                                for offset in range(0, len(incoming), 2048):
                                    await ws.send(incoming[offset:offset+2048])
                                await ws.send(json.dumps({"type": "commit"}))
                                print(json.dumps({"synthetic_pcm_sent": len(incoming)}), flush=True)
                                for _ in range(min(6, int(os.environ.get("DIAGNOSTIC_ONSETS", "0")))):
                                    await asyncio.sleep(.15)
                                    await ws.send(json.dumps({"type": "speech_start"}))
                                continue
                            await ws.send(json.dumps({"type": "end"}))
                            break
                        event = json.loads(message)
                        print(json.dumps({k: event[k] for k in ("type", "state", "message") if k in event}, ensure_ascii=True), flush=True)
                        if event.get("type") == "error":
                            break
        finally:
            await client.post(origin + f"/api/v1/companion/calls/{call_id}/end")


asyncio.run(main())
