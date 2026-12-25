"""本地肥鱼声音服务（FeiyuVoice-CosyVoice3, http://127.0.0.1:9880）轻量客户端。"""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

import httpx


_DEFAULT_URL = "http://127.0.0.1:9880"
_DEFAULT_KEY_FILE = (
    Path(__file__).resolve().parents[3]
    / "third_party"
    / "feiyu_voice"
    / "server"
    / ".runtime"
    / "voice-service"
    / "api_key.txt"
)


class FeiyuVoiceClient:
    """调用本地部署的 astrbot_plugin_feiyu_voice HTTP 服务生成肥鱼说话 WAV。"""

    def __init__(self, base_url: str = "", api_key: str = ""):
        self.base_url = (
            base_url or os.getenv("FEIYU_VOICE_URL", "") or _DEFAULT_URL
        ).rstrip("/")
        self._explicit_key = (api_key or os.getenv("FEIYU_VOICE_API_KEY", "")).strip()

    def _api_key(self) -> str:
        if self._explicit_key:
            return self._explicit_key
        if _DEFAULT_KEY_FILE.is_file():
            try:
                return _DEFAULT_KEY_FILE.read_text(encoding="utf-8").strip()
            except OSError:
                return ""
        return ""

    async def speak(
        self,
        text: str,
        output: Path,
        *,
        style: str = "cute",
        timeout_seconds: float = 45.0,
    ) -> bool:
        key = self._api_key()
        if not key or not text.strip():
            return False
        headers = {"Authorization": f"Bearer {key}"}
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=httpx.Timeout(15.0, connect=2.0),
                trust_env=False,
            ) as client:
                submit = await client.post(
                    "/v1/speech",
                    json={
                        "voice": "feiyu",
                        "text": text.strip()[:400],
                        "style": "gentle" if style == "gentle" else "cute",
                    },
                )
                if submit.is_error:
                    return False
                job_id = submit.json().get("id") or submit.json().get("job_id")
                if not job_id:
                    return False

                deadline = time.monotonic() + timeout_seconds
                while time.monotonic() < deadline:
                    poll = await client.get(f"/v1/jobs/{job_id}")
                    if poll.is_error:
                        return False
                    status = poll.json().get("status")
                    if status == "success":
                        audio = await client.get(f"/v1/jobs/{job_id}/audio")
                        if (
                            not audio.is_error
                            and len(audio.content) > 44
                            and audio.content[:4] == b"RIFF"
                        ):
                            output.parent.mkdir(parents=True, exist_ok=True)
                            output.write_bytes(audio.content)
                            return True
                        return False
                    if status in ("failed", "interrupted"):
                        return False
                    await asyncio.sleep(0.35)
        except Exception:
            return False
        return False
