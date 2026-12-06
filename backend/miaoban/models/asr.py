import asyncio
import json
import os
from functools import lru_cache
from pathlib import Path

from miaoban.models.llm import ModelError
from miaoban.runtime.idempotency import outbound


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
            import tempfile
            import wave as _wave

            import av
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
            with outbound("asr", [wav.stat().st_size, len(chunks)]):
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
