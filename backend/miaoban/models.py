import base64
import asyncio
from functools import lru_cache
from io import BytesIO
import json
import mimetypes
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
from PIL import Image

from .config import Settings
from .store import Store


class ModelError(RuntimeError):
    pass


def _provider_error(response: httpx.Response, service: str) -> ModelError:
    """只暴露供应商错误标识，不泄露请求头、密钥或原始内容。"""
    detail = ""
    try:
        body = response.json()
        if isinstance(body, dict):
            code = body.get("code")
            if not code and isinstance(body.get("error"), dict):
                code = body["error"].get("code")
            if isinstance(code, str) and code and len(code) <= 80:
                if code == "account_billing_suspended":
                    return ModelError("文本模型账户计费已暂停，请在模型服务商控制台恢复后重试（HTTP 403）")
                if code == "InvalidApiKey":
                    return ModelError(f"{service}密钥无效，请检查后端配置（HTTP {response.status_code}）")
                detail = f"（{code}）"
    except (ValueError, TypeError):
        pass
    return ModelError(f"{service}返回 HTTP {response.status_code}{detail}")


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
        payload = {"model": model, "messages": messages, "stream": False, **params}
        started = time.monotonic()
        for attempt in range(3):
            try:
                response = await self.http.post(
                    f"{self.settings.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.settings.api_key}"},
                    json=payload,
                )
                if response.status_code in (429, 502, 503, 504) and attempt < 2:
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
                if attempt == 2:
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


class AudioInputAdapter:
    """对上传录音做有来源的转写；云端优先，本地 Whisper 兜底。

    先统一解码为 16 kHz 单声道 WAV，再送入识别器。
    """

    verified = True

    @staticmethod
    def _dashscope_key() -> str:
        return os.getenv("DASHSCOPE_API_KEY", "").strip()

    @staticmethod
    def _normalize_to_wav(audio: Path) -> Path | None:
        """用 PyAV 统一容器、采样率和声道；失败时清理临时文件。"""
        temp: Path | None = None
        try:
            import tempfile
            import av
            from av.audio.resampler import AudioResampler
            container = av.open(str(audio))
            in_stream = next((s for s in container.streams if s.type == "audio"), None)
            if in_stream is None:
                container.close()
                return None
            handle, name = tempfile.mkstemp(suffix=".wav", dir=str(audio.parent))
            os.close(handle)
            temp = Path(name)
            output = av.open(str(temp), "w")
            out_stream = output.add_stream("pcm_s16le", rate=16000)
            out_stream.layout = "mono"
            out_stream.format = "s16"
            resampler = AudioResampler(format="s16", layout="mono", rate=16000)
            for frame in container.decode(in_stream):
                for resampled in resampler.resample(frame):
                    for packet in out_stream.encode(resampled):
                        output.mux(packet)
            for resampled in resampler.resample(None):
                for packet in out_stream.encode(resampled):
                    output.mux(packet)
            for packet in out_stream.encode(None):
                output.mux(packet)
            output.close()
            container.close()
            if temp.stat().st_size == 0:
                raise RuntimeError("normalized WAV is empty")
            return temp
        except Exception:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except Exception:
                    pass
            return None

    @staticmethod
    def _split_wav(wav: Path, chunk_seconds: int = 90) -> list[tuple[Path, float]]:
        """把 WAV 切为标准 RIFF 片段，并保留每段相对原录音的时间偏移。"""
        try:
            import av
            import tempfile
            import wave as _wave
            container = av.open(str(wav))
            in_stream = next((s for s in container.streams if s.type == "audio"), None)
            if in_stream is None:
                container.close()
                return []
            resampler = av.audio.resampler.AudioResampler(
                format="s16", layout="mono", rate=16000)
            pcm = bytearray()
            for frame in container.decode(in_stream):
                for resampled in resampler.resample(frame):
                    pcm += bytes(resampled.planes[0])
            for resampled in resampler.resample(None):
                pcm += bytes(resampled.planes[0])
            container.close()
            rate = 16000
            width = 2
            channels = 1
            bytes_per_frame = width * channels
            total = len(pcm) // bytes_per_frame
            chunk_frames = int(rate * chunk_seconds)
            out: list[tuple[Path, float]] = []
            for start in range(0, total, chunk_frames):
                chunk = pcm[start * bytes_per_frame:(start + chunk_frames) * bytes_per_frame]
                if not chunk:
                    break
                handle, name = tempfile.mkstemp(suffix=".wav", dir=str(wav.parent))
                os.close(handle)
                chunk_path = Path(name)
                with _wave.open(str(chunk_path), "wb") as writer:
                    writer.setnchannels(channels)
                    writer.setsampwidth(width)
                    writer.setframerate(rate)
                    writer.writeframes(bytes(chunk))
                out.append((chunk_path, (start / rate) * 1000.0))
            return out
        except Exception:
            return []

    @staticmethod
    def _recognize_chunk(args: tuple[Path, float]) -> list[dict] | None:
        chunk_path, offset_ms = args
        from dashscope.audio.asr import Recognition, RecognitionCallback
        try:
            recognizer = Recognition(
                model="paraformer-realtime-v2",
                callback=RecognitionCallback(),
                format="wav",
                sample_rate=16000,
            )
            result = recognizer.call(file=str(chunk_path))
            if getattr(result, "status_code", None) != 200:
                return None
            sentences = result.get_sentence() or []
            pieces: list[dict] = []
            for sentence in sentences:
                if not isinstance(sentence, dict):
                    continue
                text = (sentence.get("text") or "").strip()
                if not text:
                    continue
                begin = sentence.get("begin_time") or 0
                end = sentence.get("end_time") or 0
                pieces.append({
                    "start": round((offset_ms + (begin if begin else 0)) / 1000.0, 2),
                    "end": round((offset_ms + (end if end else 0)) / 1000.0, 2),
                    "text": text,
                })
            return pieces
        except Exception:
            return None

    @staticmethod
    def _paraformer(wav: Path) -> dict | None:
        """并发识别分段音频，按时间合并；失败返回空值触发本地兜底。"""
        key = AudioInputAdapter._dashscope_key()
        if not key:
            return None
        os.environ.setdefault("DASHSCOPE_API_KEY", key)
        chunks = AudioInputAdapter._split_wav(wav, chunk_seconds=90)
        if not chunks:
            chunks = [(wav, 0.0)]
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(
                    AudioInputAdapter._recognize_chunk, chunks))
        finally:
            for chunk_path, _ in chunks:
                if chunk_path != wav:
                    try:
                        chunk_path.unlink(missing_ok=True)
                    except Exception:
                        pass
        # 空白片段可能是静音；失败片段不能被忽略，以免漏掉会议或医嘱。
        if any(part is None for part in results):
            return None
        pieces: list[dict] = []
        for part in results:
            pieces.extend(part or [])
        pieces.sort(key=lambda item: item["start"])
        transcript = "".join(item["text"] for item in pieces)
        if not transcript:
            return None
        return {"transcript": transcript, "segments": pieces,
                "language": "zh", "engine": "dashscope-paraformer"}

    @staticmethod
    def _local_model_dir() -> Path | None:
        required = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
        for variable in ("MIAOBAN_WHISPER_MODEL_DIR", "HF_HOME"):
            raw = os.getenv(variable, "").strip()
            if raw:
                path = Path(raw).expanduser()
                if all((path / name).is_file() for name in required):
                    return path
        hub = Path(os.getenv("HF_HUB_CACHE", "").strip() or
                   Path.home() / ".cache" / "huggingface" / "hub")
        snapshots = hub / "models--Systran--faster-whisper-small" / "snapshots"
        if snapshots.is_dir():
            for path in snapshots.iterdir():
                if path.is_dir() and all((path / name).is_file() for name in required):
                    return path
        return None

    @staticmethod
    def model_ready() -> bool:
        return AudioInputAdapter._local_model_dir() is not None

    @staticmethod
    @lru_cache(maxsize=1)
    def _whisper_model():
        from faster_whisper import WhisperModel
        # 模型权重放在应用数据目录；生产环境的 systemd 用户可能不能写主目录。
        model_dir = AudioInputAdapter._local_model_dir()
        if model_dir is not None:
            source = str(model_dir)
            kwargs: dict = {}
        else:
            source = "small"
            cache_root = Path(os.getenv("HF_HOME", "")).expanduser()
            kwargs = (
                {"download_root": str(cache_root)}
                if str(cache_root) not in {"", "."}
                else {}
            )
        return WhisperModel(source, device="cpu", compute_type="int8", **kwargs)

    def _whisper_transcribe(self, audio: Path, fast: bool = False) -> dict:
        model = self._whisper_model()
        fast_options = ({"temperature": 0.0, "best_of": 1,
                         "condition_on_previous_text": False,
                         "without_timestamps": True} if fast else {})
        segments, info = model.transcribe(
            str(audio), language="zh", beam_size=1 if fast else 5,
            vad_filter=not fast, **fast_options)
        pieces = [{"start": round(item.start, 2), "end": round(item.end, 2),
                   "text": item.text.strip()} for item in segments if item.text.strip()]
        transcript = "".join(item["text"] for item in pieces)
        if not transcript:
            raise ModelError("录音中未识别到清晰语音，未生成报告")
        return {"transcript": transcript, "segments": pieces,
                "language": info.language, "engine": "faster-whisper-small"}

    async def transcribe(self, audio: Path,
                         cloud_timeout: float | None = None,
                         prefer_local: bool = False) -> dict:
        if not audio.is_file() or audio.stat().st_size == 0:
            raise ModelError("录音文件不存在或为空")
        if prefer_local and self.model_ready():
            try:
                return await asyncio.to_thread(self._whisper_transcribe, audio, True)
            except ModelError:
                raise
            except Exception:
                # 本地模型无法解码本句时再尝试云端识别。
                pass
        # 云端识别前先标准化音频，避免不同手机编码造成格式错误。
        wav = self._normalize_to_wav(audio)
        if wav is not None:
            try:
                task = asyncio.to_thread(self._paraformer, wav)
                if cloud_timeout is None:
                    data = await task
                else:
                    try:
                        data = await asyncio.wait_for(task, cloud_timeout)
                    except TimeoutError:
                        data = None
            finally:
                try:
                    wav.unlink(missing_ok=True)
                except Exception:
                    pass
            if data and data.get("transcript"):
                return data
        # 云端不可用时回退本地 Whisper。
        try:
            return await asyncio.to_thread(self._whisper_transcribe, audio)
        except ModelError:
            raise
        except Exception as exc:
            raise ModelError("录音转写失败，请检查音频格式或本地模型") from exc
