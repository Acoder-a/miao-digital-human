"""把 SoulX-FlashHead Lite 接到喵伴现有的本机数字人 HTTP 协议。

这个进程与 MuseTalk 分开启动，共用授权令牌，不会替换语音对话服务。
FlashHead 仅在模型与显存真正可用时返回生成帧；不会播放录制视频充数。
"""

import asyncio
import base64
import gc
import json
import logging
import math
import os
import secrets
import sys
import tempfile
import wave
from collections import deque
from pathlib import Path

import cv2
import librosa
import numpy as np
import torch
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import StreamingResponse


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "third_party" / "SoulX-FlashHead"
MODELS = ROOT / "models" / "flashhead"
WEIGHTS = MODELS / "SoulX-FlashHead-1_3B"
WAV2VEC = MODELS / "wav2vec2-base-960h"
DATA = Path(os.getenv("MIAOBAN_FLASHHEAD_DATA", str(ROOT / "storage" / "flashhead"))).resolve()
TOKEN = os.getenv("MIAOBAN_AVATAR_RUNTIME_TOKEN", "")
DATA.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("FLASHHEAD_COMPILE_MODEL", "0")
os.environ.setdefault("FLASHHEAD_COMPILE_VAE", "0")

app = FastAPI(title="MiaoBan FlashHead Runtime", docs_url=None, redoc_url=None)
_lock = asyncio.Lock()
_engine = None


def _authorized(value: str | None) -> None:
    if not TOKEN or not value or not secrets.compare_digest(value, f"Bearer {TOKEN}"):
        raise HTTPException(401, "unauthorized")


def _valid_id(profile_id: str) -> None:
    if len(profile_id) > 64 or not profile_id.replace("-", "").isalnum():
        raise HTTPException(400, "invalid profile id")


def _image_path(profile_id: str) -> Path:
    return DATA / "portraits" / f"{profile_id}.png"


def _weights_ready() -> bool:
    expected = (
        (WEIGHTS / "Model_Lite" / "config.json", 100),
        (WEIGHTS / "Model_Lite" / "diffusion_pytorch_model.safetensors", 5_000_000_000),
        (WEIGHTS / "VAE_LTX" / "config.json", 100),
        (WEIGHTS / "VAE_LTX" / "diffusion_pytorch_model.safetensors", 1_000_000_000),
        (WAV2VEC / "config.json", 100),
        (WAV2VEC / "preprocessor_config.json", 50),
        (WAV2VEC / "model.safetensors", 300_000_000),
    )
    return SOURCE.is_dir() and all(
        path.is_file() and path.stat().st_size >= minimum
        for path, minimum in expected
    )


@app.get("/healthz")
async def healthz(authorization: str | None = Header(default=None)):
    _authorized(authorization)
    return {
        "ready": _weights_ready() and torch.cuda.is_available(),
        "engine": "flashhead-lite",
        "model_loaded": _engine is not None,
        "gpu_gib": round(torch.cuda.get_device_properties(0).total_memory / 2**30, 2)
        if torch.cuda.is_available() else 0,
    }


async def _save_upload(source: UploadFile, target: Path, limit: int) -> None:
    total = 0
    with target.open("wb") as output:
        while block := await source.read(1024 * 1024):
            total += len(block)
            if total > limit:
                raise HTTPException(413, "file too large")
            output.write(block)
    if not total:
        raise HTTPException(400, "empty file")


def _extract_portrait(video_path: Path, image_path: Path) -> None:
    """从授权视频挑一张清晰正脸，保留头肩供 FlashHead 条件输入。"""
    capture = cv2.VideoCapture(str(video_path))
    detector = cv2.CascadeClassifier(
        str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"))
    try:
        count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not 5 <= count / max(fps, 1) <= 30:
            raise ValueError("Video must be 5–30 seconds")
        best = None
        best_score = -1.0
        for position in np.linspace(0, max(count - 1, 0), min(24, count), dtype=int):
            capture.set(cv2.CAP_PROP_POS_FRAMES, int(position))
            ok, frame = capture.read()
            if not ok or min(frame.shape[:2]) < 256:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = detector.detectMultiScale(gray, 1.1, 5, minSize=(70, 70))
            if len(faces) == 0:
                continue
            x, y, w, h = max(faces, key=lambda face: face[2] * face[3])
            score = w * h * math.log1p(cv2.Laplacian(gray[y:y+h, x:x+w], cv2.CV_64F).var())
            if score > best_score:
                best, best_score = (frame, x, y, w, h), score
        if best is None:
            raise ValueError("视频中未找到清晰的正面人脸")
        frame, x, y, w, h = best
        height, width = frame.shape[:2]
        side = min(round(max(w, h) * 2.6), width, height)
        cx, cy = x + w // 2, y + round(h * .8)
        left = max(0, min(cx - side // 2, width - side))
        top = max(0, min(cy - side // 2, height - side))
        portrait = cv2.resize(frame[top:top+side, left:left+side], (512, 512))
        ok, encoded = cv2.imencode(".png", portrait)
        if not ok:
            raise RuntimeError("portrait encoding failed")
        image_path.parent.mkdir(parents=True, exist_ok=True)
        image_path.write_bytes(encoded.tobytes())
    finally:
        capture.release()


def _load_engine():
    global _engine
    if _engine is not None:
        return _engine
    if not _weights_ready() or not torch.cuda.is_available():
        raise RuntimeError("FlashHead Lite 模型或 CUDA 尚未就绪")
    sys.path.insert(0, str(SOURCE))
    # 上游 infer_params.yaml 按当前目录读取；仅修改本独立进程的工作目录。
    os.chdir(SOURCE)
    from mynah.workers.avatar.flashhead_engine import FlashHeadEngine
    _engine = FlashHeadEngine(str(WEIGHTS), str(WAV2VEC), model_type="lite")
    return _engine


def _activate_portrait(image: Path) -> None:
    engine = _load_engine()
    engine.load_avatar(str(image), use_face_crop=False)


@app.get("/v1/avatars/{profile_id}/status")
async def avatar_status(profile_id: str, authorization: str | None = Header(default=None)):
    _authorized(authorization)
    _valid_id(profile_id)
    if not _image_path(profile_id).is_file():
        raise HTTPException(404, "avatar has not been prepared")
    return {"state": "ready" if _engine is not None else "pending"}


@app.post("/v1/avatars/{profile_id}/prepare")
async def prepare_avatar(profile_id: str, authorization: str | None = Header(default=None),
                         video: UploadFile = File()):
    _authorized(authorization)
    _valid_id(profile_id)
    if not _weights_ready():
        raise HTTPException(503, "FlashHead Lite 权重尚未下载完成")
    if not torch.cuda.is_available():
        raise HTTPException(503, "CUDA 不可用")
    with tempfile.TemporaryDirectory(prefix="miao-flashhead-", dir=DATA) as temporary:
        video_path = Path(temporary) / "source.mp4"
        await _save_upload(video, video_path, 80 * 1024 * 1024)
        try:
            async with _lock:
                image = _image_path(profile_id)
                await asyncio.to_thread(_extract_portrait, video_path, image)
                await asyncio.to_thread(_activate_portrait, image)
            return {"state": "ready", "engine": "flashhead-lite"}
        except Exception as exc:
            logging.exception("FlashHead 人物准备失败：%s", profile_id)
            _image_path(profile_id).unlink(missing_ok=True)
            if isinstance(exc, torch.cuda.OutOfMemoryError):
                gc.collect()
                torch.cuda.empty_cache()
            raise HTTPException(503, f"FlashHead 人物准备失败：{type(exc).__name__}") from exc


@app.get("/v1/avatars/{profile_id}/idle")
async def idle(profile_id: str, authorization: str | None = Header(default=None)):
    _authorized(authorization)
    image = _image_path(profile_id)
    if not image.is_file():
        raise HTTPException(404, "人物尚未准备")
    frame = cv2.imdecode(np.frombuffer(image.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not ok:
        raise HTTPException(500, "待机帧编码失败")

    async def output():
        yield json.dumps({"frame_index": 0,
                          "jpeg": base64.b64encode(encoded).decode("ascii")}) + "\n"
    return StreamingResponse(output(), media_type="application/x-ndjson")


def _decode_audio(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as stream:
        if stream.getnchannels() not in (1, 2) or stream.getsampwidth() not in (2, 4):
            raise ValueError("仅支持 PCM WAV")
        raw = stream.readframes(stream.getnframes())
        rate, channels, width = (stream.getframerate(), stream.getnchannels(),
                                 stream.getsampwidth())
    if not 8000 <= rate <= 48000:
        raise ValueError("不支持的采样率")
    dtype = np.int16 if width == 2 else np.int32
    values = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    values /= 32768.0 if width == 2 else 2147483648.0
    if channels == 2:
        values = values.reshape(-1, 2).mean(axis=1)
    if not 0 < len(values) <= rate * 120:
        raise ValueError("语音长度必须小于 120 秒")
    if rate != 16000:
        values = librosa.resample(values, orig_sr=rate, target_sr=16000)
    return values


def _infer_chunk(engine, window: np.ndarray) -> list[bytes]:
    from flash_head.inference import get_audio_embedding, run_pipeline
    with torch.inference_mode():
        embedding = get_audio_embedding(engine.pipeline, window,
                                        engine.audio_start_idx, engine.audio_end_idx)
        frames = run_pipeline(engine.pipeline, embedding)
        frames = frames[engine.motion_frames_num:].cpu().numpy().astype(np.uint8)
    encoded = []
    for rgb in frames:
        ok, jpeg = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR),
                                [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            raise RuntimeError("FlashHead 帧编码失败")
        encoded.append(jpeg.tobytes())
    return encoded


@app.post("/v1/avatars/{profile_id}/animate")
async def animate(profile_id: str, authorization: str | None = Header(default=None),
                  audio: UploadFile = File()):
    _authorized(authorization)
    _valid_id(profile_id)
    image = _image_path(profile_id)
    if not image.is_file():
        raise HTTPException(404, "人物尚未准备")
    with tempfile.NamedTemporaryFile(suffix=".wav", dir=DATA, delete=False) as temporary:
        audio_path = Path(temporary.name)
    try:
        await _save_upload(audio, audio_path, 20 * 1024 * 1024)
        samples = await asyncio.to_thread(_decode_audio, audio_path)
    except Exception:
        audio_path.unlink(missing_ok=True)
        raise
    audio_path.unlink(missing_ok=True)

    async def output():
        global _engine
        try:
            async with _lock:
                engine = await asyncio.to_thread(_load_engine)
                await asyncio.to_thread(engine.load_avatar, str(image), False)
                history = deque([0.0] * engine.cached_samples,
                                maxlen=engine.cached_samples)
                expected = math.ceil(len(samples) * engine.tgt_fps / engine.sample_rate)
                emitted = 0
                for start in range(0, len(samples), engine.chunk_samples):
                    chunk = samples[start:start+engine.chunk_samples]
                    if len(chunk) < engine.chunk_samples:
                        chunk = np.pad(chunk, (0, engine.chunk_samples - len(chunk)))
                    history.extend(chunk.tolist())
                    frames = await asyncio.to_thread(_infer_chunk, engine,
                                                     np.asarray(history, dtype=np.float32))
                    for jpeg in frames:
                        if emitted >= expected:
                            break
                        yield json.dumps({"frame_index": emitted,
                                          "jpeg": base64.b64encode(jpeg).decode("ascii")},
                                         separators=(",", ":")) + "\n"
                        emitted += 1
        except Exception as exc:
            logging.exception("FlashHead 推理失败：%s", profile_id)
            if isinstance(exc, torch.cuda.OutOfMemoryError):
                _engine = None
                gc.collect()
                torch.cuda.empty_cache()
            yield json.dumps({"error": f"FlashHead 推理失败：{type(exc).__name__}"}) + "\n"
    return StreamingResponse(output(), media_type="application/x-ndjson")
