"""MuseTalk GPU 数字人边车服务。

它只负责把已授权人物视频与喵伴生成的 WAV 合成为连续画面帧；对话、声音
克隆和用户认证仍由主 API 负责。首次运行需按 README 配好权重与隔离环境。
"""

import asyncio
import base64
import hashlib
import json
import logging
import math
import os
import queue
import secrets
import shutil
import tempfile
import threading
import wave
from pathlib import Path
from types import ModuleType, SimpleNamespace
from uuid import uuid4

import cv2
import httpx
import librosa
import numpy as np
import torch
from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse

ROOT = Path(__file__).resolve().parents[2]
RUNTIME_ROOT = Path(os.getenv("MIAOBAN_AVATAR_DATA", str(ROOT / "storage" / "avatar-runtime"))).resolve()
MODEL_ROOT = Path(os.getenv("MIAOBAN_MUSETALK_MODEL_DIR", str(RUNTIME_ROOT / "models"))).resolve()
TOKEN = os.getenv("MIAOBAN_AVATAR_RUNTIME_TOKEN", "")
MUSE_BATCH_SIZE = max(1, min(2, int(os.getenv("MIAOBAN_MUSETALK_BATCH_SIZE", "1"))))
OAC_ROOT = Path(os.getenv(
    "MIAOBAN_OPENAVATARCHAT_SRC",
    str(ROOT / "third_party" / "openavatarchat-extract" /
        "OpenAvatarChat-main" / "src"),
)).resolve()
MUSE_DIR = OAC_ROOT / "handlers" / "avatar" / "musetalk"
RUNTIME_ROOT.mkdir(parents=True, exist_ok=True)
app = FastAPI(title="MiaoBan MuseTalk Runtime", docs_url=None, redoc_url=None)
_avatars: dict[str, tuple[str, object]] = {}
_avatar_states: dict[str, str] = {}
_gpu_lock = asyncio.Lock()


def _ensure_model_layout() -> bool:
    """让上游按 ./models/... 查找的预处理器看到挂载的权重目录。"""
    expected = RUNTIME_ROOT / "models"
    if expected.resolve() == MODEL_ROOT:
        return True
    try:
        if expected.is_symlink():
            layout_ready = expected.resolve() == MODEL_ROOT
        elif expected.exists():
            # Windows 的目录 junction 不报告为 symlink，但 samefile 可确认目标。
            layout_ready = expected.samefile(MODEL_ROOT)
        else:
            expected.symlink_to(MODEL_ROOT, target_is_directory=True)
            layout_ready = expected.resolve() == MODEL_ROOT
        s3fd_target = (MUSE_DIR / "MuseTalk" / "musetalk" / "utils" /
                       "face_detection" / "detection" / "sfd" / "s3fd.pth")
        if not s3fd_target.is_file():
            candidates = list((MODEL_ROOT / "musetalk" /
                               "s3fd-619a316812").glob("*.pth"))
            if candidates:
                s3fd_target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    s3fd_target.symlink_to(candidates[0].resolve())
                except OSError:
                    # 普通 Windows 用户通常没有创建 symlink 的权限，同盘硬链接即可。
                    os.link(candidates[0].resolve(), s3fd_target)
        return layout_ready and s3fd_target.is_file()
    except OSError:
        return False


def _authorized(value: str | None) -> None:
    if not TOKEN or not value or not secrets.compare_digest(value, f"Bearer {TOKEN}"):
        raise HTTPException(401, "unauthorized")


@app.middleware("http")
async def flashhead_local_proxy(request: Request, call_next):
    """复用已开放的 18080 端口，将试验引擎请求转给本机 18081。"""
    if (request.headers.get("x-miaoban-avatar-engine") != "flashhead" or
            request.url.path != "/healthz" and
            not request.url.path.startswith("/v1/avatars/")):
        return await call_next(request)
    if not TOKEN or not secrets.compare_digest(
            request.headers.get("authorization", ""), f"Bearer {TOKEN}"):
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    try:
        body = await request.body()
        if len(body) > 85 * 1024 * 1024:
            return JSONResponse({"detail": "file too large"}, status_code=413)
        target = "http://127.0.0.1:18081" + request.url.path
        if request.url.query:
            target += "?" + request.url.query
        client = httpx.AsyncClient(timeout=httpx.Timeout(600, connect=5),
                                   trust_env=False)
        headers = {"Authorization": f"Bearer {TOKEN}"}
        if "content-type" in request.headers:
            headers["Content-Type"] = request.headers["content-type"]
        outgoing = client.build_request(request.method, target,
                                        headers=headers, content=body)
        response = await client.send(outgoing, stream=True)
    except httpx.HTTPError:
        if "client" in locals():
            await client.aclose()
        return JSONResponse({"detail": "FlashHead 本机服务未启动"}, status_code=503)

    async def relay():
        try:
            async for chunk in response.aiter_raw():
                yield chunk
        finally:
            await response.aclose()
            await client.aclose()

    return StreamingResponse(relay(), status_code=response.status_code,
                             media_type=response.headers.get("content-type"))


def _weights_ready() -> bool:
    expected = (
        MODEL_ROOT / "musetalk" / "musetalkV15" / "unet.pth",
        MODEL_ROOT / "musetalk" / "musetalkV15" / "musetalk.json",
        MODEL_ROOT / "sd-vae" / "config.json",
        MODEL_ROOT / "musetalk" / "whisper" / "config.json",
        MODEL_ROOT / "musetalk" / "whisper" / "preprocessor_config.json",
        MODEL_ROOT / "musetalk" / "whisper" / "pytorch_model.bin",
        MODEL_ROOT / "musetalk" / "dwpose" / "dw-ll_ucoco_384.onnx",
        MODEL_ROOT / "face-parse-bisent" / "79999_iter.pth",
        MODEL_ROOT / "face-parse-bisent" / "resnet18-5c106cde.pth",
    )
    vae_weights = (MODEL_ROOT / "sd-vae" / "diffusion_pytorch_model.bin",
                   MODEL_ROOT / "sd-vae" / "diffusion_pytorch_model.safetensors")
    return (_ensure_model_layout() and torch.cuda.is_available()
            and all(path.is_file() for path in expected)
            and any(path.is_file() for path in vae_weights))


@app.get("/healthz")
async def healthz(authorization: str | None = Header(default=None)):
    _authorized(authorization)
    ready = _weights_ready() and MUSE_DIR.is_dir() and OAC_ROOT.is_dir()
    return {"ready": ready, "engine": "musetalk", "device": "cuda" if torch.cuda.is_available() else "cpu"}


async def _save_upload(source: UploadFile, path: Path, limit: int) -> int:
    total = 0
    with path.open("wb") as target:
        while chunk := await source.read(1024 * 1024):
            total += len(chunk)
            if total > limit:
                raise HTTPException(413, "file too large")
            target.write(chunk)
    if total == 0:
        raise HTTPException(400, "empty file")
    return total


def _decode_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() not in (1, 2) or wav.getsampwidth() not in (2, 4):
            raise ValueError("WAV must be 16-bit or 32-bit mono/stereo PCM")
        rate = wav.getframerate()
        width = wav.getsampwidth()
        channels = wav.getnchannels()
        raw = wav.readframes(wav.getnframes())
    if not 8_000 <= rate <= 48_000:
        raise ValueError("Unsupported WAV sample rate")
    dtype = np.int16 if width == 2 else np.int32
    audio = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    audio /= 32768.0 if width == 2 else 2147483648.0
    if channels == 2:
        audio = audio.reshape((-1, 2)).mean(axis=1)
    if not len(audio) or len(audio) > rate * 120:
        raise ValueError("Audio must be between 1 sample and 120 seconds")
    if rate != 24_000:
        audio = librosa.resample(audio, orig_sr=rate, target_sr=24_000)
    return np.asarray(audio, dtype=np.float32)


def _load_avatar(profile_id: str, video_path: Path):
    digest_builder = hashlib.sha256()
    with video_path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest_builder.update(chunk)
    digest = digest_builder.hexdigest()
    cached = _avatars.get(profile_id)
    if cached and cached[0] == digest:
        return cached[1]
    for existing_digest, existing_algo in _avatars.values():
        if existing_digest == digest:
            _avatars[profile_id] = (digest, existing_algo)
            _avatar_states[profile_id] = "ready"
            return existing_algo
    if not _weights_ready():
        raise RuntimeError("MuseTalk weights or CUDA runtime are unavailable")
    # OpenAvatarChat 的视频预处理器会从当前目录解析 DWPose 与人脸解析权重。
    os.chdir(RUNTIME_ROOT)
    import sys
    for value in (str(OAC_ROOT), str(MUSE_DIR), str(MUSE_DIR / "MuseTalk")):
        if value not in sys.path:
            sys.path.insert(0, value)
    from handlers.avatar.musetalk.musetalk_algo import MuseTalkAlgoV15

    model_dir = str(MODEL_ROOT)
    avatar_root = RUNTIME_ROOT / "prepared" / digest
    avatar_root.mkdir(parents=True, exist_ok=True)
    algo = MuseTalkAlgoV15(
        avatar_id=f"video_{digest[:16]}",
        video_path=str(video_path), bbox_shift=0, batch_size=MUSE_BATCH_SIZE,
        force_preparation=False, parsing_mode="jaw",
        left_cheek_width=90, right_cheek_width=90,
        audio_padding_length_left=2, audio_padding_length_right=2,
        fps=25, version="v15", result_dir=str(avatar_root), extra_margin=10,
        vae_type="sd-vae",
        unet_model_path=str(Path(model_dir) / "musetalk" / "musetalkV15" / "unet.pth"),
        unet_config=str(Path(model_dir) / "musetalk" / "musetalkV15" / "musetalk.json"),
        whisper_dir=str(Path(model_dir) / "musetalk" / "whisper"), gpu_id=0, debug=False,
    )
    _avatars[profile_id] = (digest, algo)
    _avatar_states[profile_id] = "ready"
    return algo


def _mouth_bank_dir(profile_id: str) -> Path:
    cached = _avatars.get(profile_id)
    if cached is None:
        raise RuntimeError("人物视频尚未预处理")
    return RUNTIME_ROOT / "mouth-banks" / cached[0]


def _mouth_openness(frame: np.ndarray, box) -> float:
    x1, y1, x2, y2 = (int(value) for value in box)
    width, height = x2 - x1, y2 - y1
    mouth = frame[max(0, y1 + int(height * .61)):y1 + int(height * .83),
                  max(0, x1 + int(width * .25)):x1 + int(width * .75)]
    if mouth.size == 0:
        return 0.0
    gray = cv2.cvtColor(mouth, cv2.COLOR_BGR2GRAY)
    return float(np.mean(gray < 85))


def _jpeg_frame(frame: np.ndarray) -> bytes:
    height, width = frame.shape[:2]
    if width > 1080:
        frame = cv2.resize(frame, (1080, max(1, round(height * 1080 / width))),
                           interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise RuntimeError("JPEG 帧编码失败")
    return encoded.tobytes()


def _build_mouth_bank(profile_id: str, algo) -> None:
    """首次为人物生成一组固定口型；随后每句对话无需再次运行慢速 UNet。"""
    directory = _mouth_bank_dir(profile_id)
    manifest = directory / "bank.json"
    if manifest.is_file():
        return
    seed = MUSE_DIR / "MuseTalk" / "data" / "audio" / "yongen.wav"
    if not seed.is_file():
        raise RuntimeError("缺少口型素材语音")
    directory.mkdir(parents=True, exist_ok=True)
    chunks = _speech_chunks(algo, seed)
    count = min(12, len(chunks))
    if count < 4:
        raise RuntimeError("口型素材语音不足")
    records = []
    for start in range(0, count, MUSE_BATCH_SIZE):
        frames = _render_speech_batch(algo, chunks[start:start + MUSE_BATCH_SIZE], start)
        for offset, frame in enumerate(frames):
            index = start + offset
            filename = f"mouth-{index:02d}.jpg"
            (directory / filename).write_bytes(_jpeg_frame(frame))
            box = algo.coord_list_cycle[index % len(algo.coord_list_cycle)]
            records.append({"name": filename, "openness": _mouth_openness(frame, box)})
    records.sort(key=lambda item: item["openness"])
    (directory / "idle.jpg").write_bytes(_jpeg_frame(algo.generate_idle_frame(0)))
    manifest.write_text(json.dumps(records), encoding="utf-8")


def _fast_mouth_frames(profile_id: str, samples: np.ndarray):
    directory = _mouth_bank_dir(profile_id)
    manifest = directory / "bank.json"
    if not manifest.is_file():
        raise RuntimeError("人物口型素材尚未就绪")
    records = json.loads(manifest.read_text(encoding="utf-8"))
    cached = _avatars.get(profile_id)
    if cached is None:
        raise RuntimeError("人物动作素材尚未加载")
    algo = cached[1]
    source_frames = algo.frame_list_cycle
    source_boxes = algo.coord_list_cycle
    if not source_frames or not source_boxes:
        raise RuntimeError("人物视频没有可播放的人脸帧")

    source_height, source_width = source_frames[0].shape[:2]
    display_width = min(1080, source_width)
    scale = display_width / source_width
    display_height = max(1, round(source_height * scale))

    def mouth_rect(box, width: int, height: int):
        x1, y1, x2, y2 = (float(value) for value in box)
        face_w, face_h = x2 - x1, y2 - y1
        left = max(0, min(width - 1, round((x1 + face_w * .18) * scale)))
        right = max(left + 1, min(width, round((x1 + face_w * .82) * scale)))
        top = max(0, min(height - 1, round((y1 + face_h * .54) * scale)))
        bottom = max(top + 1, min(height, round((y1 + face_h * .91) * scale)))
        return left, top, right, bottom

    patches = []
    for record in records:
        frame = cv2.imdecode(np.frombuffer(
            (directory / record["name"]).read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        bank_index = int(record["name"].split("-")[1].split(".")[0])
        x1, y1, x2, y2 = mouth_rect(
            source_boxes[bank_index % len(source_boxes)], frame.shape[1], frame.shape[0])
        patches.append(frame[y1:y2, x1:x2])
    idle_frame = cv2.imdecode(np.frombuffer(
        (directory / "idle.jpg").read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    x1, y1, x2, y2 = mouth_rect(source_boxes[0], idle_frame.shape[1], idle_frame.shape[0])
    idle_patch = idle_frame[y1:y2, x1:x2]
    energy = [float(np.sqrt(np.mean(chunk * chunk)))
              for chunk in (samples[i:i + 960] for i in range(0, len(samples), 960))]
    peak = max(max(energy, default=0.0), 0.015)
    # 平滑音量包络，避免每 40 毫秒按瞬时强弱跳到另一张口型。
    smoothed = 0.0
    pose = 0
    last_change = -4
    frames = []
    for index, rms in enumerate(energy):
        # 原视频逐帧前进，保留眼神、头部和身体动作；仅嘴部随新语音替换。
        base_index = index % len(source_frames)
        base = source_frames[base_index]
        if scale != 1:
            base = cv2.resize(base, (display_width, display_height),
                              interpolation=cv2.INTER_AREA)
        else:
            base = base.copy()
        smoothed = .72 * smoothed + .28 * rms
        intensity = min(1.0, math.sqrt(smoothed / peak))
        target = 0 if smoothed < max(.004, peak * .07) else min(
            4, 1 + int(intensity * 3.5))
        if target != pose and index - last_change >= 4:
            pose = target
            last_change = index
        patch = idle_patch if pose == 0 else patches[
            round((len(patches) - 1) * pose / 4)]
        left, top, right, bottom = mouth_rect(
            source_boxes[base_index % len(source_boxes)], display_width, display_height)
        width, height = right - left, bottom - top
        if width > 1 and height > 1 and patch.size:
            resized = cv2.resize(patch, (width, height), interpolation=cv2.INTER_LINEAR)
            edge_x = np.minimum(np.arange(width), np.arange(width)[::-1])
            edge_y = np.minimum(np.arange(height), np.arange(height)[::-1])
            alpha_x = np.clip(edge_x / max(width * .14, 1), 0, 1)
            alpha_y = np.clip(edge_y / max(height * .20, 1), 0, 1)
            alpha = (alpha_y[:, None] * alpha_x[None, :])[..., None]
            region = base[top:bottom, left:right]
            # 缩小替换权重，保留原视频的肤色和光照，减少拼接口型的闪烁。
            alpha *= .72
            region[:] = (region * (1 - alpha) + resized * alpha).astype(np.uint8)
        frames.append(_jpeg_frame(base))
    return frames


@app.get("/v1/avatars/{profile_id}/idle")
async def idle_motion(profile_id: str, authorization: str | None = Header(default=None)):
    """返回已烘焙的闭口待机帧，避免倾听时误播原视频口型。"""
    _authorized(authorization)
    cached = _avatars.get(profile_id)
    if not cached or _avatar_states.get(profile_id) != "ready":
        raise HTTPException(404, "人物视频尚未预处理")
    def read_frame():
        return _jpeg_frame(cached[1].generate_idle_frame(0))

    idle_frame = await asyncio.to_thread(read_frame)

    async def output():
        yield json.dumps({"frame_index": 0,
                          "jpeg": base64.b64encode(idle_frame).decode("ascii")},
                             separators=(",", ":")) + "\n"

    return StreamingResponse(output(), media_type="application/x-ndjson")


@app.get("/v1/avatars/{profile_id}/status")
async def avatar_status(profile_id: str, authorization: str | None = Header(default=None)):
    _authorized(authorization)
    state = _avatar_states.get(profile_id)
    if state is None:
        raise HTTPException(404, "avatar has not been prepared")
    return {"state": state}


@app.delete("/v1/avatars/{profile_id}")
async def delete_avatar(profile_id: str, authorization: str | None = Header(default=None)):
    _authorized(authorization)
    if len(profile_id) > 64 or not profile_id.replace("-", "").isalnum():
        raise HTTPException(400, "invalid profile id")
    async with _gpu_lock:
        cached = _avatars.pop(profile_id, None)
        _avatar_states.pop(profile_id, None)
        source = RUNTIME_ROOT / "sources" / f"{profile_id}.mp4"
        digest = cached[0] if cached else None
        if source.is_file() and digest is None:
            hasher = hashlib.sha256()
            with source.open("rb") as content:
                while chunk := content.read(1024 * 1024):
                    hasher.update(chunk)
            digest = hasher.hexdigest()
        source.unlink(missing_ok=True)
        if digest:
            shared = any(value[0] == digest for value in _avatars.values())
            if not shared:
                for other in (RUNTIME_ROOT / "sources").glob("*.mp4"):
                    with other.open("rb") as content:
                        if hashlib.file_digest(content, "sha256").hexdigest() == digest:
                            shared = True
                            break
            if not shared:
                prepared = (RUNTIME_ROOT / "prepared" / digest / "v15" /
                            "avatars" / f"video_{digest[:16]}")
                shutil.rmtree(prepared, ignore_errors=True)
                shutil.rmtree(RUNTIME_ROOT / "mouth-banks" / digest, ignore_errors=True)
    return {"status": "deleted"}


@app.post("/v1/avatars/{profile_id}/prepare")
async def prepare_avatar(
    profile_id: str,
    authorization: str | None = Header(default=None),
    video: UploadFile = File(),
):
    _authorized(authorization)
    if len(profile_id) > 64 or not profile_id.replace("-", "").isalnum():
        raise HTTPException(400, "invalid profile id")
    if not _weights_ready():
        raise HTTPException(503, "MuseTalk GPU runtime is not ready")
    source = RUNTIME_ROOT / "sources" / f"{profile_id}.mp4"
    source.parent.mkdir(parents=True, exist_ok=True)
    staged = source.with_suffix(".uploading")
    _avatar_states[profile_id] = "processing"
    try:
        await _save_upload(video, staged, 80 * 1024 * 1024)
        capture = cv2.VideoCapture(str(staged))
        try:
            fps = capture.get(cv2.CAP_PROP_FPS)
            count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
            width = capture.get(cv2.CAP_PROP_FRAME_WIDTH)
            height = capture.get(cv2.CAP_PROP_FRAME_HEIGHT)
        finally:
            capture.release()
        if not 5 <= count / max(fps, 1) <= 30 or min(width, height) < 256:
            raise HTTPException(400, "Video must be 5–30 seconds and at least 256px")
        staged.replace(source)
        async with _gpu_lock:
            algo = await asyncio.to_thread(_load_avatar, profile_id, source)
            await asyncio.to_thread(_build_mouth_bank, profile_id, algo)
        return {"state": "ready"}
    except HTTPException:
        _avatar_states[profile_id] = "failed"
        staged.unlink(missing_ok=True)
        raise
    except Exception as exc:
        _avatar_states[profile_id] = "failed"
        staged.unlink(missing_ok=True)
        logging.exception("数字人人物预处理失败：%s", profile_id)
        raise HTTPException(503, f"avatar preparation failed: {type(exc).__name__}") from exc


def _make_processor(algo, emit_frame, finish):
    import sys

    # OAC 的处理器只把这个类作为类型注解使用；运行时配置由本服务精简提供，
    # 因此无需把 OpenAvatarChat 整套对话框架和它的额外依赖装进数字人进程。
    config_module_name = "handlers.avatar.musetalk.musetalk_config"
    if config_module_name not in sys.modules:
        config_module = ModuleType(config_module_name)
        config_module.AvatarMuseTalkConfig = object
        sys.modules[config_module_name] = config_module
    from handlers.avatar.musetalk.musetalk_data_models import (
        MuseTalkProcessorCallbacks, MuseTalkSpeechAudio,
    )
    from handlers.avatar.musetalk.musetalk_processor import AvatarMuseTalkProcessor

    config = SimpleNamespace(
        algo_audio_sample_rate=16_000,
        output_audio_sample_rate=24_000,
        fps=25,
        batch_size=MUSE_BATCH_SIZE,
        multi_thread_inference=False,
        debug=False,
    )
    processor = AvatarMuseTalkProcessor(algo, config)
    processor.set_callbacks(MuseTalkProcessorCallbacks(
        on_video_frame=emit_frame,
        on_speech_end=lambda _speech_id: finish(),
    ))
    processor.start()
    return processor, MuseTalkSpeechAudio


def _speech_chunks(algo, audio_path: Path):
    features, audio_length = algo.audio_processor.get_audio_feature(
        str(audio_path), weight_dtype=algo.weight_dtype,
    )
    return algo.audio_processor.get_whisper_chunk(
        features, algo.device, algo.weight_dtype, algo.whisper, audio_length,
        fps=25,
        audio_padding_length_left=algo.audio_padding_length_left,
        audio_padding_length_right=algo.audio_padding_length_right,
    )


def _render_speech_batch(algo, chunks, start: int):
    results = algo.generate_frames(chunks, start, len(chunks))
    return [algo.res2combined(result[0], start + index)
            for index, result in enumerate(results)]


@app.post("/v1/avatars/{profile_id}/animate")
async def animate(
    profile_id: str,
    authorization: str | None = Header(default=None),
    audio: UploadFile = File(),
    video: UploadFile | None = File(default=None),
    quality: str = "fast",
):
    _authorized(authorization)
    if len(profile_id) > 64 or not profile_id.replace("-", "").isalnum():
        raise HTTPException(400, "invalid profile id")
    temp = Path(tempfile.mkdtemp(prefix="miao-avatar-", dir=RUNTIME_ROOT))
    video_path = temp / "source.mp4" if video is not None else RUNTIME_ROOT / "sources" / f"{profile_id}.mp4"
    audio_path = temp / "voice.wav"
    try:
        if video is not None:
            await _save_upload(video, video_path, 80 * 1024 * 1024)
        elif not video_path.is_file():
            raise HTTPException(404, "人物视频尚未预处理")
        await _save_upload(audio, audio_path, 20 * 1024 * 1024)
        try:
            capture = cv2.VideoCapture(str(video_path))
            try:
                fps = capture.get(cv2.CAP_PROP_FPS)
                count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
                width = capture.get(cv2.CAP_PROP_FRAME_WIDTH)
                height = capture.get(cv2.CAP_PROP_FRAME_HEIGHT)
            finally:
                capture.release()
            if not 5 <= count / max(fps, 1) <= 30 or min(width, height) < 256:
                raise ValueError("Video must be 5–30 seconds and at least 256px")
            samples = await asyncio.to_thread(_decode_wav, audio_path)
        except (OSError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc
        if not _weights_ready():
            raise HTTPException(503, "数字人 GPU 推理环境或模型权重尚未就绪")

        async def output_frames():
            try:
                if quality != "accurate":
                    frames = await asyncio.to_thread(_fast_mouth_frames, profile_id, samples)
                    for index, encoded in enumerate(frames):
                        yield json.dumps({
                            "frame_index": index,
                            "jpeg": base64.b64encode(encoded).decode("ascii"),
                        }, separators=(",", ":")) + "\n"
                    return
                async with _gpu_lock:
                    algo = await asyncio.to_thread(_load_avatar, profile_id, video_path)
                    chunks = await asyncio.to_thread(_speech_chunks, algo, audio_path)
                    if len(chunks) == 0:
                        raise ValueError("没有生成可用的语音特征")
                    # 离线特征保证每个输出帧都有对应的音频位置，不会把无限待机帧当口型发送。
                    for start in range(0, len(chunks), MUSE_BATCH_SIZE):
                        frames = await asyncio.to_thread(
                            _render_speech_batch, algo,
                            chunks[start:start + MUSE_BATCH_SIZE], start,
                        )
                        for offset, frame in enumerate(frames):
                            height, width = frame.shape[:2]
                            if width > 1080:
                                frame = cv2.resize(
                                    frame, (1080, max(1, round(height * 1080 / width))),
                                    interpolation=cv2.INTER_AREA,
                                )
                            ok, encoded = cv2.imencode(
                                ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88]
                            )
                            if not ok:
                                raise RuntimeError("JPEG 帧编码失败")
                            yield json.dumps({
                                "frame_index": start + offset,
                                "jpeg": base64.b64encode(encoded.tobytes()).decode("ascii"),
                            }, separators=(",", ":")) + "\n"
            except Exception as exc:
                logging.exception("数字人视频帧生成失败：%s", profile_id)
                yield json.dumps({"error": f"数字人帧生成失败：{type(exc).__name__}"}) + "\n"
            finally:
                shutil.rmtree(temp, ignore_errors=True)

        return StreamingResponse(output_frames(), media_type="application/x-ndjson")
    except HTTPException:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(temp, ignore_errors=True)
        raise HTTPException(503, f"数字人推理初始化失败：{type(exc).__name__}") from exc

