"""云端语音合成、短语音识别和与模型绑定的声音复刻。

密钥仅留在后端；复刻时用短时签名地址提供样音，成功后才保存音色 ID。
"""

from __future__ import annotations

import base64
import io
import time
import wave
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from miaoban.models import ModelError
from miaoban.realtime.personality import personality as personality_config
from miaoban.runtime.idempotency import outbound


class CloudCompanionSpeech:
    """复用后端模型密钥提供通话 TTS、短句 ASR 与复刻接口。"""
    MODEL = "qwen-audio-3.1-tts-flash"
    VOICES = {
        "longanlingxin_v3.1": "知心女声",
        "longanhuan_v3.1": "自然女声",
        "longanfengyue_v3.1": "明亮女声",
        "xunanchuan_v3.1": "温暖男声",
        "longanlingxi_v3.1": "甜美女声",
        "longanyang_v3.1": "阳光男声",
    }
    DEFAULT_VOICE = "longanlingxin_v3.1"

    def __init__(self, api_key: str, image_endpoint: str, public_origin: str = ""):
        self.api_key = api_key.strip()
        parsed = urlsplit(image_endpoint)
        self.endpoint = (f"{parsed.scheme}://{parsed.netloc}/api/v1/services/audio/tts"
                         if parsed.scheme == "https" and parsed.netloc else "")
        self.public_origin = public_origin.strip().rstrip("/")
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5),
                                        trust_env=False)
        self._asr_retry_at = 0.0

    async def close(self):
        await self.client.aclose()

    def ready(self) -> bool:
        return bool(self.api_key and self.endpoint)

    def clone_ready(self) -> bool:
        return self.ready() and self.public_origin.startswith("https://")

    async def recognize_short(self, audio: Path) -> dict | None:
        """短句优先使用云端 ASR；长录音仍走完整分段转写流程。"""
        if not self.ready() or time.monotonic() < self._asr_retry_at:
            return None
        content = audio.read_bytes()
        if len(content) > 2 * 1024 * 1024:
            return None
        parsed = urlsplit(self.endpoint)
        endpoint = (f"{parsed.scheme}://{parsed.netloc}"
                    "/api/v1/services/aigc/multimodal-generation/generation")
        try:
            response = await self.client.post(endpoint,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": "qwen3-asr-flash", "input": {"messages": [
                    {"role": "user", "content": [{"audio": "data:audio/wav;base64," +
                                                   base64.b64encode(content).decode("ascii")}]}]},
                      "parameters": {"asr_options": {"language": "zh", "enable_itn": False}}},
                timeout=httpx.Timeout(6, connect=3))
            response.raise_for_status()
            data = response.json()
            entries = data["output"]["choices"][0]["message"]["content"]
            transcript = "".join(entry.get("text", "") for entry in entries
                                 if isinstance(entry, dict)).strip()
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            # 云端失败后短暂冷却，避免每句话都重复等待失败请求。
            self._asr_retry_at = time.monotonic() + 60
            return None
        if not transcript:
            raise ModelError("没有识别到清晰语音，请靠近手机再说一次")
        return {"transcript": transcript, "engine": "qwen3-asr-flash"}

    @staticmethod
    def playable_wav(content: bytes) -> bytes:
        """按实际 PCM 长度重写 WAV 头，避免 Android 把占位长度当成数小时音频。"""
        try:
            with wave.open(io.BytesIO(content), "rb") as source:
                channels, width, rate = (source.getnchannels(),
                                         source.getsampwidth(), source.getframerate())
                if channels not in (1, 2) or width not in (1, 2, 3, 4) or not 8000 <= rate <= 48000:
                    raise ValueError("unsupported PCM format")
                pcm = source.readframes(len(content) // (channels * width))
            if not pcm or len(pcm) % (channels * width):
                raise ValueError("incomplete PCM data")
            result = io.BytesIO()
            with wave.open(result, "wb") as target:
                target.setnchannels(channels)
                target.setsampwidth(width)
                target.setframerate(rate)
                target.writeframes(pcm)
            return result.getvalue()
        except (wave.Error, EOFError, ValueError) as exc:
            raise ModelError("语音文件格式不完整，请重试") from exc

    async def _request(self, suffix: str, payload: dict, timeout: float = 30) -> dict:
        if not self.ready():
            raise ModelError("云端语音服务未配置")
        try:
            with outbound("cloud_speech", [suffix, payload]):
                response = await self.client.post(
                    f"{self.endpoint}/{suffix}", json=payload,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    timeout=timeout)
                response.raise_for_status()
            data = response.json()
            if data.get("code") or data.get("error"):
                raise ModelError("百炼语音服务拒绝了请求")
            return data
        except httpx.TimeoutException as exc:
            raise ModelError("云端语音服务响应超时") from exc
        except httpx.HTTPStatusError as exc:
            raise ModelError(f"云端语音服务返回 HTTP {exc.response.status_code}") from exc
        except (httpx.TransportError, ValueError) as exc:
            raise ModelError("无法连接云端语音服务") from exc

    async def speak(self, text: str, voice: str, output: Path,
                    sample: str | None = None, *, emotion: str | None = None,
                    personality: str = "gentle"):
        if voice not in self.VOICES and not voice.startswith(f"{self.MODEL}-"):
            raise ModelError("音色与当前语音模型不兼容")
        styles = {
            "happy": ("语气轻快、自然，有分享喜悦的感觉，不要夸张。", 1.03),
            "comfort": ("用温暖、平静、体贴的语气说话，不要哭腔。", .95),
            "sad": ("收起玩笑，用温暖、平静、体贴的语气陪伴，不要哭腔。", .95),
            "sleepy": ("轻柔、放松地说话，适当放慢语速，保持清晰。", .92),
            "serious": ("语气平静认真，吐字清楚，不要严厉。", .98),
            "surprised": ("带一点自然的好奇与惊讶，不要尖叫。", 1.0),
            "embarrassed": ("轻松、柔和、友善地说话。", 1.0),
            "smile": ("温暖自然地交谈，带一点微笑的感觉。", 1.0),
        }
        speech_input = {"text": text, "voice": voice, "format": "wav",
                        "sample_rate": 24000}
        character = personality_config(personality)
        instruction, rate = character["instruction"], character["rate"]
        if emotion in styles:
            mood_instruction, mood_rate = styles[emotion]
            instruction += " 本轮情绪表达优先：" + mood_instruction
            rate = mood_rate if emotion in {"comfort", "sad", "sleepy", "serious"} else min(1.10, rate * mood_rate)
        speech_input.update(instruction=instruction, rate=rate)
        data = await self._request("SpeechSynthesizer", {
            "model": self.MODEL,
            "input": speech_input,
        }, timeout=35)
        audio_url = (data.get("output") or {}).get("audio", {}).get("url")
        parsed = urlsplit(audio_url or "")
        if (parsed.hostname or "").endswith(".aliyuncs.com") and parsed.scheme in {"http", "https"}:
            audio_url = parsed._replace(scheme="https").geturl()
        else:
            raise ModelError("云端语音没有返回可下载的音频")
        try:
            response = await self.client.get(audio_url, timeout=20)
            response.raise_for_status()
            content = response.content
        except httpx.HTTPError as exc:
            raise ModelError("云端语音已生成，但下载失败") from exc
        if len(content) < 44 or len(content) > 12 * 1024 * 1024 or content[:4] != b"RIFF":
            raise ModelError("云端语音返回了无效 WAV 文件")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(self.playable_wav(content))

    async def create_voice(self, url: str, prefix: str) -> str:
        if not self.clone_ready():
            raise ModelError("声音复刻入口尚未准备好")
        data = await self._request("customization", {
            "model": "voice-enrollment",
            "input": {"action": "create_voice", "target_model": self.MODEL,
                      "prefix": prefix, "url": url, "language_hints": ["zh"],
                      "max_prompt_audio_length": 20.0},
        }, timeout=65)
        voice_id = str((data.get("output") or {}).get("voice_id") or "")
        if not voice_id.startswith(f"{self.MODEL}-"):
            raise ModelError("声音复刻没有返回可用于当前模型的音色")
        return voice_id

    async def voice_status(self, voice_id: str) -> str:
        data = await self._request("customization", {
            "model": "voice-enrollment",
            "input": {"action": "query_voice", "voice_id": voice_id},
        })
        return str((data.get("output") or {}).get("status") or "DEPLOYING")

    async def delete_voice(self, voice_id: str):
        await self._request("customization", {
            "model": "voice-enrollment",
            "input": {"action": "delete_voice", "voice_id": voice_id},
        })
