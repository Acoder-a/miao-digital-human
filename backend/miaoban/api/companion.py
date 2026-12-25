import asyncio
import hashlib
import hmac
import os
import re
import time
from pathlib import Path
from uuid import uuid4

from fastapi import (
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    WebSocket,
)
from fastapi.responses import FileResponse

from miaoban.context.memory import extract_call_facts, profile_call_ids
from miaoban.models import ModelError
from miaoban.models.dafeiyu_rvc import DafeiyuRvcConverter
from miaoban.models.feiyu_tts import FeiyuVoiceClient
from miaoban.models.tts import CloudCompanionSpeech
from miaoban.realtime.call import handle_realtime_call
from miaoban.realtime.companion import CompanionChat, CompanionSpeech
from miaoban.realtime.personality import PERSONALITIES
from miaoban.realtime.personality import catalogue as personality_catalogue

from .schemas import CompanionCallRequest, PersonalityRequest, logger


def register_companion(app, audio, auth, authorized, base_settings, companion, companion_chat, image, llm, registry, runtime_context, settings, speech, store):
    def public_companion_profile(value: dict) -> dict:
        return ({key: value[key] for key in
                 ("id", "name", "voice", "avatar_state", "created_at")}
                | {"has_photo": bool(value["photo_path"]),
                   "has_source_video": bool(value.get("avatar_video_path")),
                   "source_video_state": ("uploaded" if value.get("avatar_video_path") else "none"),
                   "clone_state": value.get("clone_state", "none"),
                   "clone_voice_id": (value.get("clone_voice_id")
                                      if value.get("clone_state") == "ready" else None),
                   "has_cloned_voice": bool(value.get("clone_voice_id"))})

    async def save_companion_upload(upload: UploadFile, kind: str,
                                    allowed: set[str], limit: int) -> Path:
        if upload.content_type not in allowed:
            raise HTTPException(415, "不支持的文件格式")
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
               "audio/mp4": ".m4a", "audio/x-m4a": ".m4a",
               "audio/mpeg": ".mp3", "audio/wav": ".wav",
               "video/mp4": ".mp4", "video/quicktime": ".mov"}[upload.content_type]
        root = settings.data_dir / "companion" / kind
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{uuid4()}{ext}"
        size = 0
        try:
            with path.open("wb") as target:
                while chunk := await upload.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, "素材文件过大")
                    target.write(chunk)
            if not size:
                raise HTTPException(400, "素材文件为空")
            if kind == "photos":
                from PIL import Image
                with Image.open(path) as source:
                    source.verify()
            elif kind == "avatar_videos":
                import av
                with av.open(str(path)) as container:
                    streams = [stream for stream in container.streams if stream.type == "video"]
                    duration = (float(container.duration) / 1_000_000) if container.duration else 0
                    if not streams or not 5 <= duration <= 30:
                        raise HTTPException(400, "数字人视频需为5至30秒，并包含有效画面")
            else:
                import av
                with av.open(str(path)) as container:
                    streams = [stream for stream in container.streams if stream.type == "audio"]
                    duration = (float(container.duration) / 1_000_000) if container.duration else 0
                    minimum = 0.3 if kind == "incoming" else 5
                    if not streams or not minimum <= duration <= 60:
                        raise HTTPException(400, "声音样本需5至60秒；通话发言需有清晰语音")
            return path
        except Exception:
            path.unlink(missing_ok=True)
            raise

    def account_file(raw: str) -> Path:
        path = Path(raw).resolve()
        if not path.is_file() or not path.is_relative_to(settings.data_dir.resolve()):
            raise HTTPException(404, "文件不存在")
        return path

    @app.get("/api/v1/companion/capabilities", dependencies=[Depends(authorized)])
    async def companion_capabilities():
        return {"voices": [{"id": key, "name": label}
                           for key, label in speech.VOICES.items()],
                "personality": companion.personality(),
                "personalities": personality_catalogue(),
                "speech_ready": speech.ready(),
                "speech_local": False,
                "screen_companion": bool(settings.image_api_key and not companion_chat.local_url),
                "speech_model": speech.MODEL,
                "clone_ready": speech.clone_ready(),
                "avatar_ready": bool(settings.image_api_key),
                "chat_ready": bool(companion_chat.local_url or settings.image_api_key or
                                   (settings.api_key and not settings.local_text_only)),
                "call_mode": "realtime_cloud_tts"}

    @app.put("/api/v1/companion/personality", dependencies=[Depends(authorized)])
    async def set_companion_personality(request: PersonalityRequest):
        if request.personality not in PERSONALITIES:
            raise HTTPException(400, "不支持的陪伴性格")
        companion.set_personality(request.personality)
        return {"personality": companion.personality()}

    def normalize_voice(raw: str) -> str:
        if raw.startswith("zf_"):
            return speech.DEFAULT_VOICE
        if raw.startswith("zm_"):
            return "xunanchuan_v3.1"
        return raw

    def sample_scope(runtime) -> str:
        return "legacy" if runtime.username == "_legacy" else hashlib.sha256(
            runtime.username.encode("utf-8")).hexdigest()[:32]

    def signed_sample_url(runtime, path: Path) -> str:
        scope = sample_scope(runtime)
        expires = int(time.time()) + 900
        signature = hmac.new(base_settings.app_token.encode(),
                             f"{scope}:{path.name}:{expires}".encode(),
                             hashlib.sha256).hexdigest()
        return (f"{speech.public_origin}/api/v1/companion/voice-samples/"
                f"{scope}/{path.name}?expires={expires}&signature={signature}")

    @app.get("/api/v1/companion/voice-samples/{scope}/{filename}")
    async def temporary_voice_sample(scope: str, filename: str,
                                     expires: int, signature: str):
        if (not re.fullmatch(r"(?:legacy|[a-f0-9]{32})", scope) or
                not re.fullmatch(r"[a-f0-9-]{36}\.(?:wav|mp3|m4a)", filename) or
                expires < time.time() or expires > time.time() + 900):
            raise HTTPException(404, "声音样本不存在")
        expected = hmac.new(base_settings.app_token.encode(),
                            f"{scope}:{filename}:{expires}".encode(),
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise HTTPException(404, "声音样本不存在")
        account_dir = (base_settings.data_dir / "legacy" if scope == "legacy"
                       else base_settings.data_dir / "users" / scope)
        path = account_dir / "companion" / "voices" / filename
        if not path.is_file():
            raise HTTPException(404, "声音样本不存在")
        return FileResponse(path, media_type={".wav": "audio/wav",
                                              ".mp3": "audio/mpeg",
                                              ".m4a": "audio/mp4"}[path.suffix],
                            headers={"Cache-Control": "private, no-store"})

    @app.get("/api/v1/companion/profiles", dependencies=[Depends(authorized)])
    async def companion_profiles():
        values = companion.profiles()
        for value in values:
            if value.get("clone_state") == "pending" and value.get("clone_voice_id"):
                try:
                    state = await speech.voice_status(value["clone_voice_id"])
                    if state in {"OK", "UNDEPLOYED"}:
                        companion.clone_status(value["id"],
                                               "ready" if state == "OK" else "failed")
                except ModelError as exc:
                    logger.warning("Clone status unavailable profile=%s: %s", value["id"], exc)
        result = []
        for value in values:
            public = public_companion_profile(value)
            result.append(public)
        return result

    avatar_jobs: set[str] = set()

    def queue_avatar(profile: dict) -> None:
        # 生成任务在重启后可重试；进程内运行时避免重复提交。
        photo_path = str(profile["photo_path"])
        if photo_path in avatar_jobs:
            return
        avatar_jobs.add(photo_path)
        profile_id = profile["id"]

        async def generate_avatar():
            dest = settings.data_dir / "companion" / "avatars" / f"{profile_id}.png"
            try:
                await image.edit(Path(photo_path),
                    "将这张人物照片转为温暖的日系动漫正面半身肖像。保留真实人物的发型、眼镜、服装和面部辨识特征；"
                    "单人、正面、脸在画面中央且占主要面积，嘴巴清楚可见，柔和纯色背景。不要添加文字或其他人物。", dest)
                if companion.profile(profile_id):
                    companion.avatar(profile_id, str(dest), "ready")
                else:
                    dest.unlink(missing_ok=True)
            except Exception:
                dest.unlink(missing_ok=True)
                if companion.profile(profile_id):
                    companion.avatar(profile_id, None, "failed")
            finally:
                avatar_jobs.discard(photo_path)

        asyncio.create_task(generate_avatar())

    @app.post("/api/v1/companion/profiles", dependencies=[Depends(authorized)])
    async def create_companion_profile(
        name: str = Form(), voice: str = Form(default=CloudCompanionSpeech.DEFAULT_VOICE),
        consent: bool = Form(default=False), sample: UploadFile | None = File(default=None),
        photo: UploadFile | None = File(default=None),
        avatar_video: UploadFile | None = File(default=None),
    ):
        if not 1 <= len(name.strip()) <= 30:
            raise HTTPException(400, "称呼需为1至30个字")
        voice = normalize_voice(voice)
        if voice not in speech.VOICES:
            if sample:
                # 用户上传样本时，旧 APK 可能提交已下架音色；改用当前默认音色生成源语音，
                # 再将其转换为用户授权的样本音色。
                voice = speech.DEFAULT_VOICE
            else:
                raise HTTPException(400, "不支持的预设音色，请刷新音色列表后重试")
        if (sample or photo or avatar_video) and not consent:
            raise HTTPException(400, "上传真人声音、照片或视频前须确认已获得本人授权")
        sample_path = photo_path = avatar_video_path = None
        clone_voice_id = None
        try:
            if sample:
                if not speech.clone_ready():
                    raise HTTPException(503, "声音复刻服务暂不可用")
                sample_path = await save_companion_upload(
                    sample, "voices", {"audio/mp4", "audio/x-m4a", "audio/mpeg", "audio/wav"},
                    10 * 1024 * 1024)
                runtime = runtime_context.get()
                clone_voice_id = await speech.create_voice(
                    signed_sample_url(runtime, sample_path),
                    "mb" + uuid4().hex[:8])
            if photo:
                photo_path = await save_companion_upload(
                    photo, "photos", {"image/jpeg", "image/png", "image/webp"},
                    8 * 1024 * 1024)
            if avatar_video:
                avatar_video_path = await save_companion_upload(
                    avatar_video, "avatar_videos", {"video/mp4", "video/quicktime"},
                    80 * 1024 * 1024)
                # Decode the uploaded container instead of trusting its filename or
                # client MIME type. Keep source footage user-owned and account scoped.
                import av
                from PIL import Image
                try:
                    with av.open(str(avatar_video_path)) as container:
                        stream = next(s for s in container.streams if s.type == "video")
                        duration = (float(stream.duration * stream.time_base)
                                    if stream.duration and stream.time_base else
                                    float(container.duration / av.time_base)
                                    if container.duration else 0)
                        if not 5 <= duration <= 30:
                            raise HTTPException(400, "人物视频时长须为 5–30 秒")
                        if not (256 <= stream.width <= 1920 and
                                256 <= stream.height <= 1920):
                            raise HTTPException(400, "人物视频尺寸须在 256–1920 像素之间")
                        first_frame = next(container.decode(stream))
                        cover = first_frame.to_ndarray(format="rgb24")
                except HTTPException:
                    raise
                except Exception as exc:
                    raise HTTPException(400, "无法读取人物视频，请选择有效的 MP4 或 MOV 文件") from exc
                # A front-facing single person and their explicit consent are required
                # by the upload flow; this frame is only a cover, never an animation.
                if not photo_path:
                    photo_dir = settings.data_dir / "companion" / "photos"
                    photo_dir.mkdir(parents=True, exist_ok=True)
                    photo_path = photo_dir / f"{uuid4()}.jpg"
                    Image.fromarray(cover).save(photo_path, format="JPEG", quality=90)
            profile = companion.create_profile(name.strip(), voice,
                str(sample_path) if sample_path else None,
                str(photo_path) if photo_path else None, consent,
                avatar_state="pending" if settings.image_api_key else "unavailable",
                clone_voice_id=clone_voice_id,
                clone_state="pending" if clone_voice_id else "none",
                avatar_video_path=str(avatar_video_path) if avatar_video_path else None)
        except Exception as exc:
            if clone_voice_id:
                try:
                    await speech.delete_voice(clone_voice_id)
                except ModelError:
                    logger.warning("Could not remove orphan voice %s", clone_voice_id)
            for path in (sample_path, photo_path, avatar_video_path):
                if path:
                    path.unlink(missing_ok=True)
            if isinstance(exc, ModelError):
                raise HTTPException(503, str(exc)) from exc
            raise
        if photo_path and settings.image_api_key and not avatar_video_path:
            queue_avatar(profile)
        return public_companion_profile(profile)

    @app.post("/api/v1/companion/profiles/{profile_id}/avatar/retry",
              dependencies=[Depends(authorized)])
    async def retry_companion_avatar(profile_id: str):
        profile = companion.profile(profile_id)
        if not profile or not profile["photo_path"]:
            raise HTTPException(404, "此人物还没有照片")
        if not settings.image_api_key:
            raise HTTPException(503, "动漫形象生成服务暂不可用；原照片仍可用于通话")
        companion.avatar(profile_id, None, "pending")
        queue_avatar(profile)
        return public_companion_profile(companion.profile(profile_id))

    @app.get("/api/v1/companion/profiles/{profile_id}/avatar", dependencies=[Depends(authorized)])
    async def companion_avatar(profile_id: str):
        profile = companion.profile(profile_id)
        if not profile:
            raise HTTPException(404, "陪伴人物不存在")
        # 动漫头像未完成时显示已授权原图，避免出现无关的占位人脸。
        portrait = ((profile["avatar_path"] if profile["avatar_state"] == "ready"
                     else None) or profile["photo_path"])
        if not portrait:
            raise HTTPException(404, "此人物还没有形象照片")
        return FileResponse(account_file(portrait))

    @app.get("/api/v1/companion/profiles/{profile_id}/source-video",
             dependencies=[Depends(authorized)])
    async def companion_source_video(profile_id: str):
        """将本人授权视频安全下载到手机，再转发给用户自己的显卡电脑。"""
        profile = companion.profile(profile_id)
        if not profile:
            raise HTTPException(404, "陪伴人物不存在")
        source = profile.get("avatar_video_path")
        if not source:
            raise HTTPException(404, "此人物没有上传驱动视频")
        path = account_file(source)
        media_type = "video/quicktime" if path.suffix.lower() == ".mov" else "video/mp4"
        return FileResponse(path, media_type=media_type,
                            headers={"Cache-Control": "private, no-store"})

    @app.delete("/api/v1/companion/profiles/{profile_id}", dependencies=[Depends(authorized)])
    async def delete_companion_profile(profile_id: str):
        profile = companion.profile(profile_id)
        if profile and profile.get("clone_voice_id"):
            try:
                await speech.delete_voice(profile["clone_voice_id"])
            except ModelError as exc:
                raise HTTPException(503, f"删除复刻音色失败，请稍后重试：{exc}") from exc
        call_ids = profile_call_ids(companion, profile_id)
        paths = companion.delete_profile(profile_id)
        if paths is None:
            raise HTTPException(404, "陪伴人物不存在")
        store.delete_fact_sources(call_ids)
        for raw in paths:
            path = Path(raw).resolve()
            if path.is_relative_to(settings.data_dir.resolve()):
                path.unlink(missing_ok=True)
        return {"status": "deleted"}

    @app.get("/api/v1/companion/profiles/{profile_id}/memories", dependencies=[Depends(authorized)])
    async def companion_memories(profile_id: str):
        if profile_id != "miaoban" and not companion.profile(profile_id):
            raise HTTPException(404, "陪伴人物不存在")
        return companion.memories(profile_id)

    @app.delete("/api/v1/companion/profiles/{profile_id}/memories/{memory_id}",
                dependencies=[Depends(authorized)])
    async def delete_companion_memory(profile_id: str, memory_id: str):
        row = next((item for item in companion.memories(profile_id) if item["id"] == memory_id), None)
        if not companion.delete_memory(profile_id, memory_id):
            raise HTTPException(404, "记忆不存在")
        if row:
            store.delete_fact_sources([row["source_call_id"]])
        return {"status": "deleted"}

    @app.post("/api/v1/companion/calls", dependencies=[Depends(authorized)])
    async def start_companion_call(request: CompanionCallRequest):
        selected_voice = normalize_voice(request.voice)
        profile = (companion.profile(request.profile_id)
                   if request.profile_id != "miaoban" else None)
        if request.profile_id != "miaoban" and not profile:
            raise HTTPException(404, "陪伴人物不存在")
        if profile and profile.get("clone_state") == "pending":
            raise HTTPException(409, "声音正在复刻，请稍后再拨打")
        if selected_voice not in speech.VOICES:
            # 复刻完成的专属音色允许直接拨号，与 set_voice / turns 语义一致。
            cloned = (profile.get("clone_voice_id")
                      if profile and profile.get("clone_state") == "ready" else None)
            if selected_voice != cloned:
                raise HTTPException(400, "不支持的预设音色")
        return companion.start_call(request.profile_id) | {"voice": selected_voice}

    @app.get("/api/v1/companion/calls/{call_id}", dependencies=[Depends(authorized)])
    async def companion_call(call_id: str):
        value = companion.call(call_id)
        if not value:
            raise HTTPException(404, "通话不存在")
        return value | {"turns": [{k: v for k, v in turn.items() if k != "audio_path"}
                                  for turn in companion.turns(call_id)]}

    @app.websocket("/api/v1/companion/calls/{call_id}/realtime")
    async def companion_realtime(websocket: WebSocket, call_id: str,
                                 voice: str = CloudCompanionSpeech.DEFAULT_VOICE):
        return await handle_realtime_call(
            websocket, call_id, voice, auth=auth, base_settings=base_settings,
            normalize_voice=normalize_voice, registry=registry, speech=speech,
            runtime_context=runtime_context, companion_chat=companion_chat, audio=audio)

    @app.post("/api/v1/companion/calls/{call_id}/turns", dependencies=[Depends(authorized)])
    async def companion_turn(call_id: str, voice: str = Form(default=CloudCompanionSpeech.DEFAULT_VOICE),
                             text: str = Form(default=""),
                             character: str = Form(default=""),
                             audio_file: UploadFile | None = File(default=None),
                             screen_image: UploadFile | None = File(default=None)):
        call = companion.call(call_id)
        if not call or call["ended_at"]:
            raise HTTPException(404, "通话不存在或已经结束")
        if bool(text.strip()) == bool(audio_file):
            raise HTTPException(400, "请提供语音或文字中的一种")
        screen = None
        if screen_image is not None:
            if screen_image.content_type != "image/jpeg":
                raise HTTPException(400, "陪看画面必须为JPEG")
            screen = await screen_image.read(500001)
            if len(screen) > 500000 or not screen.startswith(b"\xff\xd8"):
                raise HTTPException(400, "陪看画面无效或过大")
            from io import BytesIO

            from PIL import Image
            try:
                with Image.open(BytesIO(screen)) as image:
                    if image.format != "JPEG" or max(image.size) > 2500:
                        raise ValueError("invalid frame")
                    image.verify()
            except Exception:
                raise HTTPException(400, "陪看画面无法解码")
        profile = (companion.profile(call["profile_id"]) if call["profile_id"] != "miaoban"
                   else {"id": "miaoban", "name": "喵伴", "voice": voice, "sample_path": None})
        if not profile:
            raise HTTPException(404, "陪伴人物已删除")
        profile["personality"] = companion.personality()
        if character == "dafeiyu":
            profile["name"] = "大肥鱼"
        elif character == "miaoban":
            profile["name"] = "喵伴"

        kokoro_dir = os.getenv("MIAOBAN_KOKORO_MODEL_DIR", "").strip()
        if not kokoro_dir or not Path(kokoro_dir).is_dir():
            fallback_dir = Path(__file__).resolve().parents[3] / "models" / "kokoro-zh"
            if fallback_dir.is_dir():
                kokoro_dir = str(fallback_dir)
        local_tts = CompanionSpeech(model_dir=kokoro_dir) if kokoro_dir else None
        local_ready = bool(local_tts and local_tts.ready())
        if not local_ready and not speech.ready():
            raise HTTPException(503, "中文语音模型尚未就绪")
        temp = None
        try:
            if audio_file:
                temp = await save_companion_upload(audio_file, "incoming",
                    {"audio/mp4", "audio/x-m4a", "audio/mpeg", "audio/wav"}, 8 * 1024 * 1024)
                user_text = (await audio.transcribe(temp))["transcript"]
            else:
                user_text = text.strip()[:2000]
            history = companion.turns(call_id)
            memories = companion.related_memories(call["profile_id"], user_text)
            if screen is not None:
                reply = await companion_chat.reply(profile, history, memories,
                    user_text, llm, visual_frame=screen, visual_source="screen")
            else:
                reply = await companion_chat.reply(profile, history, memories, user_text, llm)
            output = settings.data_dir / "companion" / "replies" / f"{uuid4()}.wav"
            actual_voice = (profile.get("clone_voice_id")
                            if profile.get("clone_state") == "ready" else None)
            audio_saved = ""
            # 大肥鱼优先走：本地 Kokoro 基础中文女声 -> HermitST/dafeiyu-rvc 日常说话版 RVC 模型（48k/RMVPE/ContentVec）。
            if character == "dafeiyu" and local_ready and local_tts is not None:
                rvc = DafeiyuRvcConverter.shared()
                if rvc.ready():
                    base_wav = output.with_suffix(".base.wav")
                    try:
                        await local_tts.speak(reply, "zf_001", base_wav)
                        if base_wav.is_file() and base_wav.stat().st_size > 44:
                            if await rvc.convert(base_wav, output):
                                audio_saved = str(output)
                    except Exception:
                        output.unlink(missing_ok=True)
                    finally:
                        base_wav.unlink(missing_ok=True)
            # 若 RVC 不可用，则回退到本地 CosyVoice3 服务。
            if not audio_saved and character == "dafeiyu":
                feiyu_style = "gentle" if profile.get("personality") in ("gentle", "shy", "sleepy") else "cute"
                if await FeiyuVoiceClient().speak(reply, output, style=feiyu_style):
                    audio_saved = str(output)
            # 喵伴（及大肥鱼最终兜底）使用本机 Kokoro 中文语音模型，彻底摆脱云端 TTS 依赖。
            if not audio_saved and local_ready and local_tts is not None:
                local_voice = (
                    voice if voice in CompanionSpeech.VOICES
                    else ("zf_003" if character == "dafeiyu" else "zf_001")
                )
                try:
                    await local_tts.speak(reply, local_voice, output)
                    if output.is_file() and output.stat().st_size > 0:
                        audio_saved = str(output)
                except Exception:
                    output.unlink(missing_ok=True)
            if not audio_saved and speech.ready():
                try:
                    await speech.speak(reply, actual_voice or
                                       (profile["voice"] if profile["id"] != "miaoban" else voice),
                                       output, emotion=companion_chat.emotion_for(user_text, reply)["emotion"],
                                       personality=profile["personality"])
                    audio_saved = str(output)
                except ModelError:
                    output.unlink(missing_ok=True)
            turn = companion.save_turn(call_id, user_text, reply, audio_saved)
            result = ({key: value for key, value in turn.items() if key != "audio_path"} |
                      {"emotion": companion_chat.emotion_for(user_text, reply)})
            suggestion = CompanionChat.suggested_action(user_text, has_visual_input=screen is not None)
            if suggestion:
                result["suggested_action"] = suggestion
            return result
        except ModelError as exc:
            raise HTTPException(503, str(exc)) from exc
        finally:
            if temp:
                temp.unlink(missing_ok=True)

    @app.get("/api/v1/companion/calls/{call_id}/turns/{turn_id}/audio",
             dependencies=[Depends(authorized)])
    async def companion_turn_audio(call_id: str, turn_id: str):
        turn = companion.turn(turn_id)
        if not turn or turn["call_id"] != call_id or not companion.call(call_id):
            raise HTTPException(404, "通话语音不存在")
        return FileResponse(account_file(turn["audio_path"]), media_type="audio/wav")

    @app.post("/api/v1/companion/calls/{call_id}/end", dependencies=[Depends(authorized)])
    async def end_companion_call(call_id: str):
        call = companion.call(call_id)
        if not call:
            raise HTTPException(404, "通话不存在")
        companion.end_call(call_id)
        turns = companion.turns(call_id)
        if (current := runtime_context.get()) is not None:
            await extract_call_facts(current.store, current.companion, call_id)
        return {"status": "ended", "turn_count": len(turns)}

    @app.get("/api/v1/companion/proactive-check", dependencies=[Depends(authorized)])
    async def companion_proactive_check():
        from miaoban.realtime.proactive import proactive_check
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        return await proactive_check(current.store, current.companion, current.travel)
