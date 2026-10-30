"""喵伴数字人视频驱动服务的受控客户端。

GPU 推理由独立运行时承载，避免把 CUDA/MuseTalk 的大型依赖塞进普通 API
进程。运行时逐帧返回 NDJSON；客户端将 JPEG 帧编码成手机端 MAV1 协议。
"""

import base64
import json
import logging
import struct
import time
from collections.abc import AsyncIterator
from pathlib import Path

import httpx

logger = logging.getLogger("uvicorn.error.miaoban.avatar")


class AvatarRuntimeClient:
    def __init__(self, base_url: str = "", token: str = ""):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self._ready_checked_at = 0.0
        self._ready_value = False

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.token)

    async def ready(self) -> bool:
        if not self.configured:
            return False
        now = time.monotonic()
        if now - self._ready_checked_at < 10:
            return self._ready_value
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(3, connect=1), trust_env=False
            ) as client:
                response = await client.get(
                    f"{self.base_url}/healthz", headers=self._headers()
                )
                self._ready_value = (
                    response.is_success and response.json().get("ready") is True
                )
        except (httpx.HTTPError, ValueError):
            self._ready_value = False
        self._ready_checked_at = now
        return self._ready_value

    async def prepare(self, profile_id: str, source_video: Path) -> bool:
        """提前做头像视频预处理，避免首次通话时卡在模型建档。"""
        if not self.configured or not source_video.is_file():
            return False
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(900, connect=8, read=900, write=120),
                trust_env=False,
            ) as client:
                with source_video.open("rb") as video:
                    response = await client.post(
                        f"{self.base_url}/v1/avatars/{profile_id}/prepare",
                        headers=self._headers(),
                        files={"video": (source_video.name, video, "video/mp4")},
                    )
                response.raise_for_status()
                return response.json().get("state") == "ready"
        except (httpx.HTTPError, OSError, ValueError) as exc:
            logger.warning("Avatar preparation failed profile=%s reason=%s",
                           profile_id, type(exc).__name__)
            return False

    async def status(self, profile_id: str) -> str:
        if not self.configured:
            return "unavailable"
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(3, connect=1), trust_env=False
            ) as client:
                response = await client.get(
                    f"{self.base_url}/v1/avatars/{profile_id}/status",
                    headers=self._headers(),
                )
                if response.status_code == 404:
                    return "pending"
                response.raise_for_status()
                return str(response.json().get("state", "pending"))
        except (httpx.HTTPError, ValueError):
            return "unavailable"

    async def delete(self, profile_id: str) -> bool:
        if not self.configured:
            return True
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(180, connect=5), trust_env=False
            ) as client:
                response = await client.delete(
                    f"{self.base_url}/v1/avatars/{profile_id}",
                    headers=self._headers(),
                )
                return response.is_success or response.status_code == 404
        except httpx.HTTPError:
            return False

    async def frames(
        self, profile_id: str, source_video: Path, speech_audio: Path
    ) -> AsyncIterator[bytes]:
        """提交克隆语音和视频，逐行读取 JPEG 并转成 MAV1 二进制帧。"""
        if not self.configured:
            return
        headers = self._headers()
        timeout = httpx.Timeout(180, connect=8, read=180, write=60)
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                with source_video.open("rb") as video, speech_audio.open("rb") as audio:
                    async with client.stream(
                        "POST",
                        f"{self.base_url}/v1/avatars/{profile_id}/animate",
                        headers=headers,
                        files={
                            "video": (source_video.name, video, "video/mp4"),
                            "audio": (speech_audio.name, audio, "audio/wav"),
                        },
                    ) as response:
                        response.raise_for_status()
                        if "application/x-ndjson" not in response.headers.get(
                            "content-type", ""
                        ):
                            raise ValueError("数字人服务返回了不支持的帧格式")
                        async for line in response.aiter_lines():
                            if not line:
                                continue
                            item = json.loads(line)
                            index = int(item["frame_index"])
                            jpeg = base64.b64decode(item["jpeg"], validate=True)
                            if not 0 <= index < 2**64 or not jpeg.startswith(b"\xff\xd8"):
                                raise ValueError("数字人服务返回了无效画面帧")
                            yield b"MAV1" + struct.pack(">Q", index) + jpeg
        except (httpx.HTTPError, OSError, KeyError, TypeError, ValueError) as exc:
            logger.warning(
                "Avatar runtime stream failed profile=%s reason=%s",
                profile_id,
                type(exc).__name__,
            )

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}
