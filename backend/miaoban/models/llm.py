import asyncio
import json
import time
from datetime import datetime, timezone
from uuid import uuid4

import httpx

from miaoban.infra.config import Settings
from miaoban.infra.store import Store
from miaoban.runtime.idempotency import managed_call, outbound


class ModelError(RuntimeError):
    pass


def _provider_error(response: httpx.Response, service: str) -> ModelError:
    """只暴露供应商错误标识，不泄露请求头、密钥或原始内容。"""
    try:
        body = response.json()
        if isinstance(body, dict):
            code = body.get("code")
            if not code and isinstance(body.get("error"), dict):
                code = body["error"].get("code")
            if isinstance(code, str) and code and len(code) <= 80:
                if service == "图像服务" and code == "AccessDenied.Unpurchased":
                    return ModelError("图像服务尚未开通当前图像模型（HTTP 403）；请在服务商控制台开通，或使用已内置的城市插画")
                if code == "account_billing_suspended":
                    return ModelError("文本模型账户计费已暂停，请在模型服务商控制台恢复后重试（HTTP 403）")
                if code == "InvalidApiKey":
                    return ModelError(f"{service}密钥无效，请检查后端配置（HTTP {response.status_code}）")
    except (ValueError, TypeError):
        pass
    return ModelError(f"{service}返回 HTTP {response.status_code}")


class LLMClient:
    """统一文本模型调用与用量记录，业务 Agent 不直接拼接供应商请求。"""
    def __init__(self, settings: Settings, store: Store, transport=None):
        self.settings = settings
        self.store = store
        self.http = httpx.AsyncClient(timeout=90, transport=transport, trust_env=False)

    async def close(self):
        await self.http.aclose()

    async def request(self, model: str, messages: list[dict], **params) -> dict:
        if not self.settings.api_key:
            raise ModelError("模型 API Key 未在后端环境配置")
        if model == self.settings.flash and "enable_thinking" not in params:
            params["enable_thinking"] = False
        payload = {"model": model, "messages": messages, "stream": False, **params}
        started = time.monotonic()
        attempts = 1 if managed_call() else 3
        for attempt in range(attempts):
            try:
                with outbound("llm", payload):
                    response = await self.http.post(
                        f"{self.settings.base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {self.settings.api_key}"},
                        json=payload,
                    )
                    if response.status_code in (429, 502, 503, 504) and attempt + 1 < attempts:
                        import asyncio
                        await asyncio.sleep(2 ** attempt)
                        continue
                    response.raise_for_status()
                data = response.json()
                if not data.get("choices"):
                    raise ModelError("模型返回缺少 choices")
                usage = data.get("usage") or {}
                rate = {
                    self.settings.flash: (0.0002, 0.0008),
                    self.settings.plus: (0.002, 0.008),
                }.get(model)
                input_tokens = usage.get("prompt_tokens")
                output_tokens = usage.get("completion_tokens")
                estimate = None
                if rate and input_tokens is not None and output_tokens is not None:
                    estimate = round((input_tokens * rate[0] + output_tokens * rate[1]) / 1000, 8)
                self.store.usage(str(uuid4()), model, input_tokens, output_tokens,
                                 estimate, int((time.monotonic()-started)*1000),
                                 datetime.now(timezone.utc).isoformat())
                return data
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if attempt + 1 == attempts:
                    raise ModelError("模型服务连接或响应超时") from exc
            except httpx.HTTPStatusError as exc:
                raise _provider_error(exc.response, "模型服务") from exc
        raise ModelError("模型服务调用失败")

    async def text(self, model: str, system: str, user: str, *, max_tokens: int | None = None) -> str:
        kwargs: dict = {}
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        data = await self.request(model, [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ], **kwargs)
        result = data["choices"][0]["message"].get("content")
        if not isinstance(result, str) or not result.strip():
            raise ModelError("模型没有返回文本内容")
        return result.strip()

    async def json(self, model: str, system: str, user: str, *, max_tokens: int | None = None) -> dict:
        raw = await self.text(model, system + "\n只输出一个有效JSON对象，不要Markdown。", user, max_tokens=max_tokens)
        if raw.startswith("```"):
            raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ModelError("模型返回内容不是有效JSON") from exc
        if not isinstance(value, dict):
            raise ModelError("模型返回必须是JSON对象")
        return value
