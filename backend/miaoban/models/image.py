import base64
import json
import mimetypes
import os
import time
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
from PIL import Image

from miaoban.models.llm import LLMClient, ModelError, _provider_error
from miaoban.runtime.idempotency import outbound


class ImageClient:
    """通过图像模型按参考照片编辑，并保存可验证的生成文件。"""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def generate(self, prompt: str, output: Path) -> dict:
        """用现有通义图像通道生成旅行插画；插画不充当地理数据。"""
        if not self.llm.settings.image_api_key:
            raise ModelError("阿里云图像 API Key 未在后端配置")
        started = time.monotonic()
        try:
            with outbound("image_generate", [prompt, output.name], 180000):
                response = await self.llm.http.post(
                    self.llm.settings.image_endpoint,
                    headers={"Authorization": f"Bearer {self.llm.settings.image_api_key}"},
                    json={"model": self.llm.settings.image,
                          "input": {"messages": [{"role": "user", "content": [{"text": prompt}]}]},
                          "parameters": {"prompt_extend": False, "n": 1,
                                         "size": "1536*1024", "watermark": False}},
                    timeout=300,
                )
                response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            raise _provider_error(exc.response, "图像服务") from exc
        except httpx.TimeoutException as exc:
            raise ModelError("图像服务响应超时") from exc
        choices = (data.get("output") or {}).get("choices") or []
        content = ((choices[0].get("message") or {}).get("content") or []) if choices else []
        result_url = next((x.get("image", "") for x in content if isinstance(x, dict) and x.get("image")), "")
        if not result_url:
            raise ModelError("图像服务没有返回旅行插画")
        if result_url.startswith("data:image/") and ";base64," in result_url:
            raw = base64.b64decode(result_url.split(";base64,", 1)[1], validate=True)
        elif result_url.startswith("https://"):
            response = await self.llm.http.get(result_url, timeout=90)
            response.raise_for_status()
            raw = response.content
        else:
            raise ModelError("图片结果格式未被验证或不安全")
        if len(raw) > 20 * 1024 * 1024:
            raise ModelError("生成图片超过20MB限制")
        with Image.open(BytesIO(raw)) as image:
            image.verify()
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(f"{output.stem}.{uuid4().hex}.tmp")
        temporary.write_bytes(raw)
        os.replace(temporary, output)
        self.llm.store.usage(str(uuid4()), self.llm.settings.image, None, None,
                             0.18, int((time.monotonic()-started)*1000),
                             datetime.now(timezone.utc).isoformat())
        return {"path": str(output), "bytes": len(raw)}

    async def edit(self, original: Path, prompt: str, output: Path) -> dict:
        if not self.llm.settings.image_api_key:
            raise ModelError("阿里云图像 API Key 未在后端配置")
        if original.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("参考图超过 8MB，请先压缩")
        with Image.open(original) as image:
            image.verify()
        mime = mimetypes.guess_type(original.name)[0] or "image/jpeg"
        url = f"data:{mime};base64,{base64.b64encode(original.read_bytes()).decode()}"
        started = time.monotonic()
        try:
            with outbound("image_edit", [original.name, prompt, output.name], 180000):
                response = await self.llm.http.post(
                    self.llm.settings.image_endpoint,
                    headers={"Authorization": f"Bearer {self.llm.settings.image_api_key}"},
                    json={"model": self.llm.settings.image,
                          "input": {"messages": [{"role": "user", "content": [
                              {"image": url}, {"text": prompt}]}]},
                          "parameters": {"prompt_extend": True, "n": 1,
                                         "size": "1024*1024", "watermark": False}},
                    timeout=300,
                )
                response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            raise _provider_error(exc.response, "图像服务") from exc
        except httpx.TimeoutException as exc:
            raise ModelError("图像服务响应超时") from exc
        choices = (data.get("output") or {}).get("choices") or []
        content = ((choices[0].get("message") or {}).get("content") or []) if choices else []
        result_url = next((x.get("image", "") for x in content if isinstance(x, dict) and x.get("image")), "")
        if not result_url:
            raise ModelError("该模型通道没有返回生成图片，不能标记为图生图成功")
        if result_url.startswith("data:image/") and ";base64," in result_url:
            raw = base64.b64decode(result_url.split(";base64,", 1)[1], validate=True)
        elif result_url.startswith("https://"):
            response = await self.llm.http.get(result_url, timeout=90)
            response.raise_for_status()
            raw = response.content
        else:
            raise ModelError("图片结果格式未被验证或不安全")
        if len(raw) > 20 * 1024 * 1024:
            raise ModelError("生成图片超过20MB限制")
        with Image.open(BytesIO(raw)) as image:
            image.verify()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(raw)
        self.llm.store.usage(str(uuid4()), self.llm.settings.image, None, None,
                             0.18, int((time.monotonic()-started)*1000),
                             datetime.now(timezone.utc).isoformat())
        return {"path": str(output), "bytes": len(raw)}
