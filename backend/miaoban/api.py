import hmac
import asyncio
import base64
import contextvars
import hashlib
import json
import logging
import os
import re
import time
import wave
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import (Depends, FastAPI, File, Form, Header, HTTPException,
                     Request, UploadFile, WebSocket, WebSocketDisconnect)
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from .agents import Context, ToolRegistry, build_manager
from .avatar_runtime import AvatarRuntimeClient
from .mobile_avatar import MobileAvatarService
from .auth import AuthError, AuthStore
from .comic_art import LAYOUTS, compose_comic, validate_captions, validate_anchors
from .comic_captions import suggest_captions
from .companion import CompanionChat, CompanionStore
from .affect import CallAffectState
from .cloud_speech import CloudCompanionSpeech
from .config import Settings
from .discovery import start_discovery, stop_discovery
from .engine import TaskPlanner, TaskScheduler
from .jev import JevRouter
from .miaoharness.core import AgentOrchestrator, AgentRuntime, HarnessEvent
from .miaoharness.decision import DecisionProviderManager, JevDecisionProvider, RuleBasedDecisionProvider
from .miaoharness.gateway import ToolContext, ToolGateway
from .miaoharness.mcp import MCPClientManager, MCPServerConfig
from .miaoharness.skills import build_native_skills
from .miaoharness.persona import PersonaRegistry
import sys
from .models import AudioInputAdapter, ImageClient, LLMClient, ModelError
from .report_docx import build_report_docx
from .personality import PERSONALITIES, catalogue as personality_catalogue, personality as personality_config
from .schemas import ExtractRequest, RunRequest, SearchRequest
from .store import Store


MAX_UPLOAD = 30 * 1024 * 1024
# 一小时 AAC 通常较小，但部分手机忽略码率设置；录音单独保留较高上传上限。
MAX_RECORDING_UPLOAD = 128 * 1024 * 1024
logger = logging.getLogger("uvicorn.error.miaoban")


class TextReportRequest(BaseModel):
    kind: str
    transcript: str = Field(min_length=1, max_length=30000)


class ComicCaptionRequest(BaseModel):
    media_ids: list[str] = Field(min_length=1, max_length=9)


class ComicCompositionRequest(BaseModel):
    captions: list[str]
    layout: str = "auto"
    anchors: list[list[float]] | None = None


class ReportEditRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=30000)


class PhotoArgs(BaseModel):
    media_id: str


class MemoryArgs(BaseModel):
    question: str
    category: str | None = None


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class CompanionCallRequest(BaseModel):
    profile_id: str = "miaoban"
    voice: str = CloudCompanionSpeech.DEFAULT_VOICE


class PersonalityRequest(BaseModel):
    personality: str = Field(min_length=1, max_length=32)


class HarnessEventRequest(BaseModel):
    event_id: str | None = Field(default=None, min_length=8, max_length=100)
    session_id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=4000)
    payload: dict = Field(default_factory=dict)


class HarnessToolRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    tool_id: str = Field(min_length=1, max_length=150)
    arguments: dict = Field(default_factory=dict)
    confirmed: bool = False


def create_app(settings: Settings | None = None, llm_transport=None) -> FastAPI:
    """装配账户隔离、Agent 任务、实时通话和媒体接口。"""
    base_settings = settings or Settings.from_env()
    from .travel.provider import configure_baidu
    from .travel.service import TravelPlanningSkill
    from .travel.api import travel_router
    base_settings.data_dir.mkdir(parents=True, exist_ok=True)
    auth = AuthStore(base_settings.data_dir / "auth.db")
    audio = AudioInputAdapter()
    planner = TaskPlanner()
    jev_router = JevRouter(base_settings)
    speech = CloudCompanionSpeech(
        base_settings.image_api_key, base_settings.image_endpoint,
        os.getenv("MIAOBAN_PUBLIC_API_ORIGIN", ""))
    companion_chat = CompanionChat(os.getenv("MIAOBAN_COMPANION_LLM_URL", ""))
    avatar_runtime = AvatarRuntimeClient(
        base_settings.avatar_runtime_url, base_settings.avatar_runtime_token)
    mobile_avatar = MobileAvatarService()

    @dataclass
    class UserRuntime:
        username: str
        settings: Settings
        store: Store
        llm: LLMClient
        image: ImageClient
        tools: ToolRegistry
        manager: object
        scheduler: TaskScheduler
        companion: CompanionStore
        harness: AgentRuntime
        gateway: ToolGateway
        travel: TravelPlanningSkill

    class RuntimeRegistry:
        def __init__(self):
            self.items: dict[str, UserRuntime] = {}

        def get(self, username: str = "_legacy") -> UserRuntime:
            existing = self.items.get(username)
            if existing is not None:
                return existing
            if username == "_legacy":
                data_dir = base_settings.data_dir / "legacy"
            else:
                account_id = hashlib.sha256(username.encode("utf-8")).hexdigest()[:32]
                data_dir = base_settings.data_dir / "users" / account_id
            user_settings = replace(base_settings, data_dir=data_dir.resolve())
            store = Store(user_settings.data_dir / "miaoban.db")
            companion = CompanionStore(user_settings.data_dir / "companion.db")
            llm = LLMClient(user_settings, store, llm_transport)
            image = ImageClient(llm)
            tools = ToolRegistry(store)

            async def inspect_photo(media_id: str):
                from PIL import Image
                media = store.get_media(media_id)
                if not media or media["kind"] != "photo":
                    raise ValueError("照片不存在")
                path = Path(media["path"]).resolve()
                if not path.is_relative_to(user_settings.data_dir):
                    raise ValueError("照片路径越界")
                with Image.open(path) as photo:
                    width, height = photo.size
                return {"media_id": media_id, "width": width, "height": height}

            async def search_memory(question: str, category: str | None = None):
                return store.search(question, category)

            # 以下是项目内原生工具，由 Agent 权限标签限制调用；它们不经过 MCP。
            tools.register("inspect_photo", PhotoArgs, inspect_photo, {"media"},
                           "校验已上传照片并读取真实像素尺寸")
            tools.register("search_memory", MemoryArgs, search_memory, {"memory"},
                           "按关键词与类别检索真实SQLite记忆")
            manager = build_manager()
            scheduler = TaskScheduler(store, manager, lambda job_id: Context(
                user_settings, store, llm, image, audio, tools, job_id))
            scheduler.recover_interrupted()
            native_skills = build_native_skills(planner, scheduler, store,
                                                user_settings.harness_max_steps)
            # 演示知识库与百度真实地图相互独立；未配置 AK 时不注册地图服务。
            mcp = MCPClientManager({"knowledge_demo": MCPServerConfig(
                "knowledge_demo", "stdio",
                command=(sys.executable, "-m", "miaoban.miaoharness.demo_mcp"),
                allowed_tools=frozenset({"search_knowledge"}))})
            gateway = ToolGateway(native_skills, mcp)
            configure_baidu(mcp, user_settings.baidu_maps_api_key)
            travel = TravelPlanningSkill(user_settings, store, llm, gateway, companion.personality)
            native_skills.register(travel.native())
            decision = DecisionProviderManager(
                JevDecisionProvider(user_settings), RuleBasedDecisionProvider(),
                user_settings.jev_confidence_threshold)
            async def harness_chat(text: str, turns: list[dict]):
                pairs = []
                pending = None
                for turn in turns[:-1]:
                    if turn["role"] == "user":
                        pending = turn["text"]
                    elif turn["role"] == "assistant" and pending:
                        pairs.append({"user_text": pending, "reply_text": turn["text"]})
                        pending = None
                return await companion_chat.reply(
                    {"id": "miaoban", "name": "喵伴", "personality": companion.personality()},
                    pairs[-8:], [], text, llm)
            harness = AgentRuntime(decision, AgentOrchestrator(planner, scheduler, gateway,
                max_steps=user_settings.harness_max_steps),
                max_steps=user_settings.harness_max_steps,
                timeout_seconds=user_settings.harness_timeout_seconds,
                chat_handler=harness_chat)
            runtime = UserRuntime(username, user_settings, store, llm, image,
                                  tools, manager, scheduler, companion, harness, gateway, travel)
            self.items[username] = runtime
            return runtime

        async def close(self):
            for runtime in list(self.items.values()):
                await runtime.travel.close()
                for task in list(runtime.scheduler.running.values()):
                    task.cancel()
                await runtime.llm.close()

    registry = RuntimeRegistry()
    runtime_context: contextvars.ContextVar[UserRuntime | None] = contextvars.ContextVar(
        "miaoban_runtime", default=None)

    class RuntimeProxy:
        def __init__(self, field: str):
            object.__setattr__(self, "field", field)

        def _target(self):
            runtime = runtime_context.get() or registry.get()
            return getattr(runtime, object.__getattribute__(self, "field"))

        def __getattr__(self, name):
            return getattr(self._target(), name)

        def __setattr__(self, name, value):
            setattr(self._target(), name, value)

    settings = RuntimeProxy("settings")
    store = RuntimeProxy("store")
    llm = RuntimeProxy("llm")
    image = RuntimeProxy("image")
    tools = RuntimeProxy("tools")
    manager = RuntimeProxy("manager")
    scheduler = RuntimeProxy("scheduler")
    companion = RuntimeProxy("companion")
    harness = RuntimeProxy("harness")
    gateway = RuntimeProxy("gateway")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not base_settings.app_token:
            raise RuntimeError("MIAOBAN_APP_TOKEN 未设置；拒绝启动私人媒体服务")
        registry.get()
        zc = await asyncio.to_thread(
            start_discovery, int(os.getenv("MIAOBAN_PORT", "8000")))
        yield
        if zc is not None:
            await asyncio.to_thread(stop_discovery, zc)
        await speech.close()
        await mobile_avatar.close()
        await registry.close()

    app = FastAPI(title="喵伴 Agent API", version="2.0.0", lifespan=lifespan)
    app.state.store = store
    app.state.auth = auth
    app.state.scheduler = scheduler
    app.state.settings = settings
    app.state.llm = llm
    app.state.image = image
    app.state.runtime_registry = registry
    app.state.companion = companion
    app.state.companion_speech = speech
    app.state.companion_chat = companion_chat
    app.state.avatar_runtime = avatar_runtime
    app.state.harness = harness

    @app.middleware("http")
    async def bind_account_runtime(request: Request, call_next):
        authorization = request.headers.get("authorization", "")
        bearer = authorization[7:] if authorization.startswith("Bearer ") else ""
        username = auth.authenticate(bearer) if bearer else None
        if not username:
            legacy = request.headers.get("x-miaoban-token", "")
            if (base_settings.app_token and legacy and
                    hmac.compare_digest(legacy, base_settings.app_token)):
                username = "_legacy"
        marker = runtime_context.set(registry.get(username)) if username else None
        try:
            return await call_next(request)
        finally:
            if marker is not None:
                runtime_context.reset(marker)

    async def authorized(x_miaoban_token: str | None = Header(default=None),
                         authorization: str | None = Header(default=None)):
        bearer = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
        if bearer and auth.authenticate(bearer):
            return
        if (base_settings.app_token and x_miaoban_token and
                hmac.compare_digest(x_miaoban_token, base_settings.app_token)):
            return
        raise HTTPException(401, "登录已失效，请重新登录")

    app.include_router(travel_router(lambda: runtime_context.get(), authorized))

    @app.exception_handler(HTTPException)
    async def handle_http(_, exc):
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": str(exc.status_code), "message": str(exc.detail)}})

    @app.exception_handler(ValueError)
    async def handle_value(_, exc):
        return JSONResponse(status_code=400, content={"error": {"code": "INVALID_INPUT", "message": str(exc)}})

    @app.get("/api/v1/health")
    async def health():
        return {"status": "ok", "version": "2.0.0", "models": {
            "flash": settings.flash, "plus": settings.plus, "image": settings.image},
            "model_key_configured": bool(settings.api_key),
            "image_key_configured": bool(settings.image_api_key),
            "audio_verified": audio.verified,
            "audio_model_ready": audio.model_ready()}

    @app.get("/api/v1/auth/status")
    async def auth_status():
        return {"setup_required": auth.setup_required()}

    @app.post("/api/v1/auth/setup")
    async def setup_account(request: Credentials,
                            x_miaoban_setup_token: str | None = Header(default=None)):
        if (not base_settings.app_token or not x_miaoban_setup_token or
                not hmac.compare_digest(x_miaoban_setup_token, base_settings.app_token)):
            raise HTTPException(403, "首次创建账号需要后端初始化口令")
        try:
            token = auth.setup(request.username, request.password)
        except AuthError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"username": request.username.strip().casefold(), "access_token": token}

    @app.post("/api/v1/auth/register")
    async def register(request: Credentials):
        try:
            token = auth.register(request.username, request.password)
        except AuthError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"username": request.username.strip().casefold(), "access_token": token}

    @app.post("/api/v1/auth/login")
    async def login(request: Credentials):
        try:
            token = auth.login(request.username, request.password)
        except AuthError as exc:
            raise HTTPException(401, str(exc)) from exc
        return {"username": request.username.strip().casefold(), "access_token": token}

    @app.get("/api/v1/auth/me")
    async def me(authorization: str | None = Header(default=None)):
        bearer = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
        username = auth.authenticate(bearer)
        if not username:
            raise HTTPException(401, "登录已失效")
        return {"username": username}

    @app.post("/api/v1/auth/logout")
    async def logout(authorization: str | None = Header(default=None)):
        bearer = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
        if bearer:
            auth.logout(bearer)
        return {"status": "logged_out"}

    @app.get("/api/v1/auth/exists")
    async def account_exists(username: str):
        return {"exists": auth.exists(username)}

    @app.post("/api/v1/auth/reset")
    async def reset_password(request: Credentials):
        try:
            auth.reset_password(request.username, request.password)
        except AuthError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"username": request.username.strip().casefold(), "status": "reset"}

    @app.post("/api/v1/media/photos", dependencies=[Depends(authorized)])
    async def upload_photo(image_file: UploadFile = File(alias="image")):
        return await save_upload(image_file, "photo", {"image/jpeg", "image/png", "image/webp"})

    @app.post("/api/v1/media/videos", dependencies=[Depends(authorized)])
    async def upload_video(video: UploadFile = File()):
        return await save_upload(video, "video", {"video/mp4", "video/quicktime"})

    @app.post("/api/v1/recordings", dependencies=[Depends(authorized)])
    async def upload_recording(audio_file: UploadFile = File(alias="audio"), mode: str = Form(default="memo")):
        if mode not in {"meeting", "group", "medical", "class", "memo"}:
            raise HTTPException(400, "不支持的录音类型")
        return await save_upload(audio_file, "recording", {"audio/mp4", "audio/aac", "audio/mpeg", "audio/wav", "audio/x-m4a"})

    async def save_upload(upload: UploadFile, kind: str, allowed: set[str]):
        if upload.content_type not in allowed:
            raise HTTPException(415, "不支持的文件格式")
        media_id = str(uuid4())
        extension = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
                     "video/mp4": ".mp4", "video/quicktime": ".mov", "audio/mp4": ".m4a",
                     "audio/aac": ".aac", "audio/mpeg": ".mp3", "audio/wav": ".wav",
                     "audio/x-m4a": ".m4a"}[upload.content_type]
        folder = settings.data_dir / "uploads" / kind
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{media_id}{extension}"
        count = 0
        try:
            with path.open("wb") as output:
                while chunk := await upload.read(1024 * 1024):
                    count += len(chunk)
                    limit = MAX_RECORDING_UPLOAD if kind == "recording" else MAX_UPLOAD
                    if count > limit:
                        label = "128MB" if kind == "recording" else "30MB"
                        raise HTTPException(413, f"上传文件不能超过{label}")
                    output.write(chunk)
            if kind == "photo":
                from PIL import Image
                with Image.open(path) as real_image:
                    real_image.verify()
            if kind == "recording":
                # 以音轨时长判断录音；格式错误仍交给转写流程明确报错。
                duration = None
                try:
                    import av
                    with av.open(str(path)) as container:
                        track = next((s for s in container.streams if s.type == "audio"), None)
                        if track is not None and track.duration is not None and track.time_base is not None:
                            duration = float(track.duration * track.time_base)
                        elif container.duration is not None:
                            duration = container.duration / av.time_base
                except Exception:
                    pass
                if duration is not None and duration > 3600.1:
                    raise HTTPException(422, "音频最长支持1小时，请先分段后再上传")
            now = datetime.now(timezone.utc).isoformat()
            store.media(media_id, kind, str(path), upload.filename or kind, now)
            store.add_memory(str(uuid4()), kind, upload.filename or kind, media_id, now)
            return {"id": media_id, "kind": kind, "bytes": count, "created_at": now}
        except Exception:
            path.unlink(missing_ok=True)
            raise

    def public_companion_profile(value: dict) -> dict:
        return ({key: value[key] for key in
                 ("id", "name", "voice", "avatar_state", "created_at")}
                | {"has_photo": bool(value["photo_path"]),
                   "has_source_video": bool(value.get("avatar_video_path")),
                   "source_video_state": ("uploaded" if value.get("avatar_video_path") else "none"),
                   "mouth_ready": bool(value.get("avatar_talking_path")),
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
        avatar_available = await avatar_runtime.ready()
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
                "digital_human_ready": avatar_available,
                "avatar_engine": "musetalk" if avatar_available else "unavailable",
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

    def sample_scope(runtime: UserRuntime) -> str:
        return "legacy" if runtime.username == "_legacy" else hashlib.sha256(
            runtime.username.encode("utf-8")).hexdigest()[:32]

    def signed_sample_url(runtime: UserRuntime, path: Path) -> str:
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

    avatar_prepare_jobs: set[str] = set()

    @app.get("/api/v1/companion/mobile-models", dependencies=[Depends(authorized)])
    async def mobile_models():
        return mobile_avatar.model_manifest()

    @app.get("/api/v1/companion/mobile-models/archive", dependencies=[Depends(authorized)])
    async def mobile_model_archive():
        if not mobile_avatar.model_manifest().get("available"):
            raise HTTPException(503, "手机口型模型尚未发布")
        return FileResponse(mobile_avatar.models / "models.zip", media_type="application/zip")

    def mobile_profile(profile_id: str):
        profile = companion.profile(profile_id)
        if not profile:
            raise HTTPException(404, "陪伴人物不存在")
        return profile

    @app.get("/api/v1/companion/profiles/{profile_id}/mobile-avatar", dependencies=[Depends(authorized)])
    async def mobile_avatar_status(profile_id: str):
        mobile_profile(profile_id)
        return mobile_avatar.status(settings.data_dir, profile_id)

    @app.post("/api/v1/companion/profiles/{profile_id}/mobile-avatar", dependencies=[Depends(authorized)])
    async def prepare_mobile_avatar(profile_id: str):
        profile = mobile_profile(profile_id)
        if mobile_avatar.status(settings.data_dir, profile_id)["state"] == "ready":
            return mobile_avatar.status(settings.data_dir, profile_id)
        try:
            return mobile_avatar.queue(settings.data_dir, profile)
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.get("/api/v1/companion/profiles/{profile_id}/mobile-avatar/archive", dependencies=[Depends(authorized)])
    async def mobile_avatar_archive(profile_id: str):
        mobile_profile(profile_id)
        if mobile_avatar.status(settings.data_dir, profile_id)["state"] != "ready":
            raise HTTPException(409, "人物素材尚未制作完成")
        return FileResponse(mobile_avatar.directory(settings.data_dir, profile_id) / "avatar.zip",
                            media_type="application/zip", headers={"Cache-Control": "private, no-store"})

    def queue_avatar_prepare(profile: dict) -> None:
        video_path = profile.get("avatar_video_path")
        profile_id = profile["id"]
        if not video_path or profile_id in avatar_prepare_jobs or not avatar_runtime.configured:
            return
        avatar_prepare_jobs.add(profile_id)

        async def prepare():
            try:
                await avatar_runtime.prepare(profile_id, Path(video_path))
            finally:
                avatar_prepare_jobs.discard(profile_id)

        asyncio.create_task(prepare())

    @app.get("/api/v1/companion/profiles", dependencies=[Depends(authorized)])
    async def companion_profiles():
        values = companion.profiles()
        runtime_ready = await avatar_runtime.ready()
        avatar_states: dict[str, str] = {}
        for value in values:
            if value.get("clone_state") == "pending" and value.get("clone_voice_id"):
                try:
                    state = await speech.voice_status(value["clone_voice_id"])
                    if state in {"OK", "UNDEPLOYED"}:
                        companion.clone_status(value["id"],
                                               "ready" if state == "OK" else "failed")
                except ModelError as exc:
                    logger.warning("Clone status unavailable profile=%s: %s", value["id"], exc)
            if value.get("avatar_video_path"):
                avatar_state = (await avatar_runtime.status(value["id"])
                                if runtime_ready else "unavailable")
                avatar_states[value["id"]] = avatar_state
                if avatar_state == "pending":
                    queue_avatar_prepare(value)
        result = []
        for value in values:
            public = public_companion_profile(value)
            public["digital_human_state"] = avatar_states.get(value["id"], "none")
            if value.get("avatar_video_path") or value.get("photo_path"):
                public["mobile_avatar"] = mobile_avatar.status(settings.data_dir, value["id"])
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
            talking = settings.data_dir / "companion" / "avatars" / f"{profile_id}-talking.png"
            try:
                await image.edit(Path(photo_path),
                    "将这张人物照片转为温暖的日系动漫正面半身肖像。保留真实人物的发型、眼镜、服装和面部辨识特征；"
                    "单人、正面、脸在画面中央且占主要面积，嘴巴清楚可见，柔和纯色背景。不要添加文字或其他人物。", dest)
                if companion.profile(profile_id):
                    companion.avatar(profile_id, str(dest), "ready")
                    try:
                        await image.edit(dest,
                            "保持这张动漫肖像的人物身份、发型、五官、表情、服装、背景、构图和尺寸完全一致；"
                            "只让人物嘴巴自然地微微张开，像正在说话。不要重新设计整张图，不要添加其他内容。",
                            talking)
                        if companion.profile(profile_id):
                            companion.talking_avatar(profile_id, str(talking))
                        else:
                            talking.unlink(missing_ok=True)
                    except Exception as exc:
                        talking.unlink(missing_ok=True)
                        logger.warning("Talking portrait unavailable profile=%s: %s",
                                       profile_id, exc)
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
                # 视频可单独创建档案：提取首帧作为列表封面，驱动素材仍使用原视频。
                if not photo_path:
                    import av
                    from PIL import Image
                    with av.open(str(avatar_video_path)) as container:
                        stream = next(s for s in container.streams if s.type == "video")
                        first_frame = next(container.decode(stream))
                        cover = first_frame.to_ndarray(format="rgb24")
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
        queue_avatar_prepare(profile)
        if photo_path or avatar_video_path:
            try:
                mobile_avatar.queue(settings.data_dir, profile)
            except ValueError:
                logger.warning("Mobile avatar preparation not configured")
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

    @app.post("/api/v1/companion/profiles/{profile_id}/digital-human/retry",
              dependencies=[Depends(authorized)])
    async def retry_companion_digital_human(profile_id: str):
        profile = companion.profile(profile_id)
        if not profile:
            raise HTTPException(404, "陪伴人物不存在")
        if not profile.get("avatar_video_path"):
            raise HTTPException(400, "此人物没有上传驱动视频")
        if not await avatar_runtime.ready():
            raise HTTPException(503, "数字人推理服务或模型权重尚未就绪")
        queue_avatar_prepare(profile)
        return public_companion_profile(profile) | {"digital_human_state": "processing"}

    @app.get("/api/v1/companion/profiles/{profile_id}/avatar", dependencies=[Depends(authorized)])
    async def companion_avatar(profile_id: str, frame: str = "base"):
        profile = companion.profile(profile_id)
        if not profile:
            raise HTTPException(404, "陪伴人物不存在")
        # 动漫头像未完成时显示已授权原图，避免出现无关的占位人脸。
        if frame not in {"base", "talking"}:
            raise HTTPException(400, "不支持的形象帧")
        portrait = (profile.get("avatar_talking_path") if frame == "talking"
                    else ((profile["avatar_path"] if profile["avatar_state"] == "ready"
                           else None) or profile["photo_path"]))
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
        if profile and profile.get("avatar_video_path"):
            if not await avatar_runtime.delete(profile_id):
                raise HTTPException(503, "数字人推理服务暂不可用，请稍后重试删除人物")
        if profile and profile.get("clone_voice_id"):
            try:
                await speech.delete_voice(profile["clone_voice_id"])
            except ModelError as exc:
                raise HTTPException(503, f"删除复刻音色失败，请稍后重试：{exc}") from exc
        paths = companion.delete_profile(profile_id)
        if paths is None:
            raise HTTPException(404, "陪伴人物不存在")
        await mobile_avatar.delete(settings.data_dir, profile_id)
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
        if not companion.delete_memory(profile_id, memory_id):
            raise HTTPException(404, "记忆不存在")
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
        """实时陪伴通话：客户端本地断句，经认证连接收发 PCM 和语音回复。

        每段语音以 commit 结束；同一连接返回文字、状态和 WAV，免去逐句上传。
        """
        authorization = websocket.headers.get("authorization", "")
        bearer = authorization[7:] if authorization.startswith("Bearer ") else ""
        username = auth.authenticate(bearer) if bearer else None
        if not username:
            legacy = websocket.headers.get("x-miaoban-token", "")
            if (base_settings.app_token and legacy and
                    hmac.compare_digest(legacy, base_settings.app_token)):
                username = "_legacy"
        if not username:
            await websocket.close(code=4401, reason="登录已失效")
            return
        voice = normalize_voice(voice)
        runtime = registry.get(username)
        if voice not in speech.VOICES:
            # 允许人物复刻完成的专属音色直接接通，与 set_voice 语义一致。
            call = runtime.companion.call(call_id) if runtime else None
            profile_id = str(call.get("profile_id") or "") if call else ""
            profile = (runtime.companion.profile(profile_id)
                       if runtime and profile_id and profile_id != "miaoban" else None)
            cloned = (profile.get("clone_voice_id")
                      if profile and profile.get("clone_state") == "ready" else None)
            if voice != cloned:
                await websocket.close(code=4400, reason="不支持的预设音色")
                return

        marker = runtime_context.set(runtime)
        await websocket.accept()
        send_lock = asyncio.Lock()
        utterance = bytearray()
        processing: asyncio.Task | None = None
        pending_turns: asyncio.Queue[dict] = asyncio.Queue(maxsize=3)
        response_stage = "greeting"
        suppress_audio = False
        active_voice = voice
        latest_visual_emotion: dict | None = None
        latest_visual_emotion_at = 0.0
        latest_visual_frame: bytes | None = None
        latest_visual_frame_at = 0.0
        affect_state = CallAffectState()
        max_pcm_bytes = 16000 * 2 * 60

        async def send_json(payload: dict):
            try:
                async with send_lock:
                    await websocket.send_json(payload)
            except Exception:
                # 挂断时清理仍在识别或合成的后台任务，避免留下孤立协程。
                return False
            return True

        async def send_bytes(payload: bytes):
            try:
                async with send_lock:
                    await websocket.send_bytes(payload)
            except Exception:
                return False
            return True

        def call_profile() -> tuple[dict, dict]:
            call = runtime.companion.call(call_id)
            if not call or call["ended_at"]:
                raise ModelError("通话不存在或已经结束")
            profile = (runtime.companion.profile(call["profile_id"])
                       if call["profile_id"] != "miaoban" else
                       {"id": "miaoban", "name": "喵伴", "voice": active_voice,
                        "sample_path": None})
            if not profile:
                raise ModelError("陪伴人物已删除")
            profile["personality"] = runtime.companion.personality()
            return call, profile

        async def process_greeting():
            """接通后由喵伴先播报问候语。"""
            try:
                _, profile = call_profile()
                if not speech.ready():
                    raise ModelError("云端语音服务尚未就绪")
                effective_voice = active_voice
                greeting = f"你好，我是{profile['name']}。" + personality_config(profile["personality"])["greeting"]
                await send_json({"type": "greeting", "text": greeting,
                                 "voice": effective_voice,
                                 "emotion": {"emotion": "happy", "intensity": 0.72,
                                             "repeat_count": 2,
                                             "return_state": "listening"}})
                await send_json({"type": "state", "state": "synthesizing"})

                # 预设问候语共享缓存，减少下次接通的合成等待。
                if profile.get("clone_voice_id") and profile.get("clone_state") == "ready":
                    output = (runtime.settings.data_dir / "companion" / "greetings" /
                              f"{uuid4()}.wav")
                else:
                    digest = hashlib.sha256(
                        f"cloud-persona-v1:{speech.MODEL}:{effective_voice}:{profile['personality']}:{greeting}".encode("utf-8")
                    ).hexdigest()[:16]
                    output = (base_settings.data_dir / "companion" / "greeting-cache" /
                              f"{digest}.wav")
                if not output.is_file() or output.stat().st_size == 0:
                    started = time.monotonic()
                    await speech.speak(greeting, effective_voice, output,
                                       profile["sample_path"], personality=profile["personality"])
                    logger.info("Companion greeting TTS ready voice=%s duration=%.2fs bytes=%s",
                                effective_voice, time.monotonic() - started,
                                output.stat().st_size)
                # 旧缓存也需修正 WAV 头，避免手机误判播放时长。
                greeting_audio = speech.playable_wav(output.read_bytes())
                greeting_frames = None
                first_greeting_frame = None
                if (profile.get("avatar_video_path") and await avatar_runtime.ready()
                        and await avatar_runtime.status(profile["id"]) == "ready"):
                    greeting_frames = avatar_runtime.frames(
                        profile["id"], Path(profile["avatar_video_path"]), output)
                    first_greeting_frame = await anext(greeting_frames, None)
                if suppress_audio:
                    if greeting_frames:
                        await greeting_frames.aclose()
                elif await send_bytes(greeting_audio):
                    if first_greeting_frame and greeting_frames:
                        if not suppress_audio and await send_bytes(first_greeting_frame):
                            async for frame in greeting_frames:
                                if suppress_audio or not await send_bytes(frame):
                                    break
                        else:
                            await greeting_frames.aclose()
                    await send_json({"type": "audio_done", "greeting": True})
                elif greeting_frames:
                    await greeting_frames.aclose()
                await send_json({"type": "state", "state": "listening"})
            except asyncio.CancelledError:
                await send_json({"type": "state", "state": "listening"})
                raise
            except (ModelError, ValueError) as exc:
                logger.warning("Companion greeting TTS failed: %s", exc, exc_info=True)
                await send_json({"type": "error",
                                 "message": f"问候语播放失败：{exc}"})
                await send_json({"type": "state", "state": "listening"})
            except Exception:
                logger.exception("Unexpected companion greeting failure")
                await send_json({"type": "error",
                                 "message": "问候语暂时无法播放，请直接开始说话"})
                await send_json({"type": "state", "state": "listening"})

        async def process_turn(pcm: bytes | None = None, text: str = ""):
            incoming: Path | None = None
            output: Path | None = None
            saved = False
            reply_sent = False
            try:
                nonlocal latest_visual_emotion, latest_visual_emotion_at
                nonlocal latest_visual_frame, latest_visual_frame_at
                nonlocal response_stage, suppress_audio
                suppress_audio = False
                visual_hint = (latest_visual_emotion
                               if time.monotonic() - latest_visual_emotion_at <= 4.0
                               else None)
                latest_visual_emotion = None
                latest_visual_emotion_at = 0.0
                visual_frame = (latest_visual_frame
                                if time.monotonic() - latest_visual_frame_at <= 5.0
                                else None)
                latest_visual_frame = None
                latest_visual_frame_at = 0.0
                call, profile = call_profile()
                if not speech.ready():
                    raise ModelError("云端语音服务尚未就绪")

                response_stage = "recognizing" if pcm is not None else "thinking"
                await send_json({"type": "state", "state": response_stage})
                if pcm is not None:
                    if len(pcm) < 16000 * 2 // 4:
                        await send_json({"type": "state", "state": "listening"})
                        return
                    folder = runtime.settings.data_dir / "companion" / "incoming"
                    folder.mkdir(parents=True, exist_ok=True)
                    incoming = folder / f"{uuid4()}.wav"
                    with wave.open(str(incoming), "wb") as writer:
                        writer.setnchannels(1)
                        writer.setsampwidth(2)
                        writer.setframerate(16000)
                        writer.writeframes(pcm)
                    asr_started = time.monotonic()
                    async def recognize_call_audio():
                        transcription = await speech.recognize_short(incoming)
                        if transcription is not None:
                            return transcription
                        return await audio.transcribe(incoming, cloud_timeout=6,
                                                      prefer_local=True)
                    try:
                        transcription = await asyncio.wait_for(
                            recognize_call_audio(),
                            timeout=35,
                        )
                    except TimeoutError as exc:
                        raise ModelError("语音识别超时，请再说一次") from exc
                    user_text = transcription["transcript"]
                    logger.info("Companion ASR call=%s engine=%s duration=%.2fs",
                                call_id, transcription.get("engine"),
                                time.monotonic() - asr_started)
                    await send_json({"type": "transcript", "text": user_text})
                else:
                    user_text = text.strip()[:2000]
                    if not user_text:
                        return

                response_stage = "thinking"
                await send_json({"type": "state", "state": "thinking"})

                history = runtime.companion.turns(call_id)
                memories = runtime.companion.related_memories(
                    call["profile_id"], user_text)
                chat_started = time.monotonic()
                emotion = affect_state.advance(user_text, visual_hint,
                                               companion_chat.emotion_for)
                try:
                    reply = await asyncio.wait_for(
                        companion_chat.reply(
                            profile, history, memories, user_text, runtime.llm,
                            visual_emotion=visual_hint, affect=emotion,
                            visual_frame=visual_frame),
                        timeout=65,
                    )
                except TimeoutError as exc:
                    raise ModelError("AI 回复超时，请再说一次") from exc
                logger.info("Companion chat call=%s duration=%.2fs",
                            call_id, time.monotonic() - chat_started)
                turn = runtime.companion.save_turn(
                    call_id, user_text, reply, None)
                saved = True
                public_turn = {key: value for key, value in turn.items()
                               if key != "audio_path"}
                public_turn["emotion"] = emotion
                public_turn["type"] = "turn"
                public_turn["audio_pending"] = True
                await send_json(public_turn)
                reply_sent = True
                response_stage = "synthesizing"
                await send_json({"type": "state", "state": "synthesizing"})
                output = (runtime.settings.data_dir / "companion" / "replies" /
                          f"{uuid4()}.wav")
                tts_voice = active_voice
                started = time.monotonic()
                await speech.speak(
                    reply,
                    tts_voice,
                    output,
                    profile["sample_path"],
                    emotion=emotion["emotion"],
                    personality=profile["personality"],
                )
                logger.info("Companion reply TTS ready call=%s voice=%s duration=%.2fs bytes=%s",
                            call_id, tts_voice, time.monotonic() - started,
                            output.stat().st_size)
                runtime.companion.attach_turn_audio(turn["id"], str(output))
                if not suppress_audio:
                    frame_stream = None
                    first_frame = None
                    if (profile.get("avatar_video_path") and
                            await avatar_runtime.ready() and
                            await avatar_runtime.status(profile["id"]) == "ready"):
                        frame_stream = avatar_runtime.frames(
                            profile["id"], Path(profile["avatar_video_path"]), output)
                        # 先等首帧就绪，再同时启动手机音频和画面，避免嘴型整体落后。
                        first_frame = await anext(frame_stream, None)
                    if suppress_audio:
                        if frame_stream:
                            await frame_stream.aclose()
                    else:
                        audio_sent = await send_bytes(output.read_bytes())
                        if audio_sent:
                            # 手机上的原生播放器播放合成音频；视频逐帧跟随同一 WAV。
                            if first_frame and frame_stream:
                                if not suppress_audio and await send_bytes(first_frame):
                                    async for frame in frame_stream:
                                        if suppress_audio or not await send_bytes(frame):
                                            break
                                else:
                                    await frame_stream.aclose()
                        elif frame_stream:
                            await frame_stream.aclose()
                await send_json({"type": "audio_done", "turn_id": turn["id"]})
                await send_json({"type": "state", "state": "listening"})
            except asyncio.CancelledError:
                await send_json({"type": "state", "state": "listening"})
                raise
            except (ModelError, ValueError) as exc:
                logger.warning("Companion call failed call=%s: %s", call_id, exc,
                               exc_info=True)
                message = str(exc)
                if reply_sent:
                    message = f"文字回复已生成，但语音播放失败：{message}"
                await send_json({"type": "error", "message": message})
                await send_json({"type": "state", "state": "listening"})
            except Exception:
                logger.exception("Unexpected companion call failure call=%s", call_id)
                await send_json({"type": "error", "message": "实时陪伴暂时中断，请稍后重试"})
                await send_json({"type": "state", "state": "listening"})
            finally:
                response_stage = "listening"
                if incoming:
                    incoming.unlink(missing_ok=True)
                if output and output.is_file() and not saved:
                    output.unlink(missing_ok=True)

        async def process_call_queue():
            # 新的语音起点不能取消识别线程；原生推理不会随协程取消而停止。
            await process_greeting()
            while True:
                turn_input = await pending_turns.get()
                try:
                    await process_turn(**turn_input)
                finally:
                    pending_turns.task_done()

        async def enqueue_turn(turn_input: dict):
            try:
                pending_turns.put_nowait(turn_input)
                await send_json({"type": "input_received",
                                 "pending": pending_turns.qsize()})
            except asyncio.QueueFull:
                await send_json({"type": "error",
                                 "message": "正在处理前面的语音，请等喵伴回复后再说"})

        try:
            call = runtime.companion.call(call_id)
            if not call or call["ended_at"]:
                await send_json({"type": "error", "message": "通话不存在或已经结束"})
                await websocket.close(code=4404)
                return
            profile = (runtime.companion.profile(call["profile_id"])
                       if call["profile_id"] != "miaoban" else None)
            if profile and profile.get("clone_state") == "ready" and profile.get("clone_voice_id"):
                active_voice = profile["clone_voice_id"]
            await send_json({"type": "ready", "sample_rate": 16000,
                             "channels": 1, "encoding": "pcm_s16le",
                             "voice": active_voice,
                             "speech_model": speech.MODEL,
                             "vision": bool(not companion_chat.local_url and
                                            runtime.settings.image_api_key)})
            processing = asyncio.create_task(process_call_queue())
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                chunk = message.get("bytes")
                if chunk is not None:
                    if len(utterance) + len(chunk) <= max_pcm_bytes:
                        utterance.extend(chunk)
                    else:
                        await send_json({"type": "error",
                                         "message": "单次说话请控制在60秒以内"})
                        utterance.clear()
                    continue
                raw = message.get("text")
                if raw is None:
                    continue
                try:
                    command = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                kind = command.get("type")
                if kind == "visual_emotion":
                    mood = str(command.get("emotion", ""))
                    confidence = command.get("confidence", 0)
                    if (mood in {"neutral", "happy", "sad", "sleepy", "serious", "surprised"}
                            and isinstance(confidence, (int, float))
                            and 0 <= confidence <= 1):
                        # 仅接收本轮粗略情绪标签，视频和关键点留在手机端。
                        latest_visual_emotion = {"emotion": mood,
                                                 "confidence": float(confidence)}
                        latest_visual_emotion_at = time.monotonic()
                elif kind == "visual_frame":
                    encoded = command.get("jpeg")
                    if isinstance(encoded, str) and len(encoded) <= 220000:
                        try:
                            frame_bytes = base64.b64decode(encoded, validate=True)
                        except (ValueError, TypeError):
                            frame_bytes = b""
                        if (100 <= len(frame_bytes) <= 160000 and
                                frame_bytes.startswith(b"\xff\xd8") and
                                frame_bytes.endswith(b"\xff\xd9")):
                            # 当前轮次临时使用这一帧，不写入通话数据库或文件。
                            latest_visual_frame = frame_bytes
                            latest_visual_frame_at = time.monotonic()
                            await send_json({"type": "visual_ready"})
                elif kind == "visual_clear":
                    latest_visual_emotion = None
                    latest_visual_emotion_at = 0.0
                    latest_visual_frame = None
                    latest_visual_frame_at = 0.0
                elif kind == "speech_start":
                    logger.info("Companion microphone speech-start call=%s", call_id)
                    if response_stage == "synthesizing":
                        suppress_audio = True
                    utterance.clear()
                elif kind == "commit":
                    pcm = bytes(utterance)
                    logger.info("Companion microphone commit call=%s bytes=%s seconds=%.2f",
                                call_id, len(pcm), len(pcm) / 32000)
                    utterance.clear()
                    if len(pcm) >= 8000:
                        await enqueue_turn({"pcm": pcm})
                elif kind == "text":
                    value = str(command.get("text", ""))
                    if value.strip():
                        await enqueue_turn({"text": value})
                elif kind == "interrupt":
                    if response_stage == "synthesizing":
                        suppress_audio = True
                elif kind == "set_voice":
                    requested_voice = normalize_voice(str(command.get("voice", "")))
                    _, current_profile = call_profile()
                    cloned = (current_profile.get("clone_voice_id")
                              if current_profile.get("clone_state") == "ready" else None)
                    if requested_voice not in speech.VOICES and requested_voice != cloned:
                        await send_json({"type": "error",
                                         "message": "不支持这个音色"})
                    else:
                        active_voice = requested_voice
                        await send_json({"type": "voice_changed",
                                         "voice": active_voice,
                                         "name": speech.VOICES.get(active_voice, "复刻声音")})
                elif kind == "end":
                    break
        except WebSocketDisconnect:
            pass
        finally:
            if processing and not processing.done():
                processing.cancel()
            runtime_context.reset(marker)

    @app.post("/api/v1/companion/calls/{call_id}/turns", dependencies=[Depends(authorized)])
    async def companion_turn(call_id: str, voice: str = Form(default=CloudCompanionSpeech.DEFAULT_VOICE),
                             text: str = Form(default=""),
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
            from PIL import Image
            from io import BytesIO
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
        if not speech.ready():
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
            await speech.speak(reply, actual_voice or
                               (profile["voice"] if profile["id"] != "miaoban" else voice),
                               output, emotion=companion_chat.emotion_for(user_text, reply)["emotion"],
                               personality=profile["personality"])
            turn = companion.save_turn(call_id, user_text, reply, str(output))
            return ({key: value for key, value in turn.items() if key != "audio_path"} |
                    {"emotion": companion_chat.emotion_for(user_text, reply)})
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
        return {"status": "ended", "turn_count": len(turns)}

    def submit(kind: str, payload: dict):
        return scheduler.submit(kind, planner.plan(kind, payload))

    @app.get("/api/v1/harness/capabilities", dependencies=[Depends(authorized)])
    async def harness_capabilities():
        """向 App 公布可用技能、MCP 服务与人格配置，不包含密钥。"""
        return {"skills": gateway.native.catalogue(),
                "mcp_servers": sorted(gateway.mcp.allowlist),
                "personas": [p.__dict__ for p in PersonaRegistry().items.values()]}

    @app.post("/api/v1/harness/events", dependencies=[Depends(authorized)])
    async def harness_event(request: HarnessEventRequest):
        """把当前登录账户写入事件上下文，再交由 Harness 编排。"""
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        event = HarnessEvent(current.username, request.session_id, request.text, request.payload,
                             request.event_id or str(uuid4()))
        result = await harness.handle(event, ToolContext(current.username, request.session_id))
        return result.__dict__

    @app.post("/api/v1/harness/tools/execute", dependencies=[Depends(authorized)])
    async def harness_tool(request: HarnessToolRequest):
        """工具调用必须经过统一权限关口，确认标志只对本次请求生效。"""
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        result = await gateway.execute(request.tool_id, request.arguments,
            ToolContext(current.username, request.session_id, request.confirmed))
        return result.__dict__

    @app.post("/api/v1/harness/mcp/{server_name}/discover", dependencies=[Depends(authorized)])
    async def harness_mcp_discover(server_name: str):
        """只发现服务端预先允许的 MCP 工具。"""
        if server_name not in gateway.mcp.allowlist:
            raise HTTPException(404, "MCP Server 不在白名单")
        try:
            return {"tools": await gateway.mcp.discover(server_name)}
        except Exception:
            raise HTTPException(503, "MCP Server 暂时不可用")

    @app.post("/api/v1/harness/events/{event_id}/cancel", dependencies=[Depends(authorized)])
    async def cancel_harness_event(event_id: str):
        return {"cancelled": harness.cancel(event_id)}

    @app.post("/api/v1/agent/run", dependencies=[Depends(authorized)])
    async def run_agent(request: RunRequest):
        if request.kind == "auto":
            instruction = str(request.input.get("instruction", ""))
            kind, plan = await planner.plan_complex(instruction, request.input, llm, manager, jev_router)
            return scheduler.submit(kind, plan)
        return submit(request.kind, request.input)

    @app.get("/api/v1/agent/jobs", dependencies=[Depends(authorized)])
    async def jobs():
        return store.jobs()

    @app.get("/api/v1/agent/jobs/{job_id}", dependencies=[Depends(authorized)])
    async def job(job_id: str):
        value = store.job(job_id)
        if not value:
            raise HTTPException(404, "任务不存在")
        return value

    @app.post("/api/v1/agent/jobs/{job_id}/cancel", dependencies=[Depends(authorized)])
    async def cancel(job_id: str):
        try:
            return scheduler.cancel(job_id)
        except KeyError:
            raise HTTPException(404, "任务不存在")

    @app.post("/api/v1/agent/jobs/{job_id}/retry", dependencies=[Depends(authorized)])
    async def retry(job_id: str):
        try:
            return scheduler.retry(job_id)
        except KeyError:
            raise HTTPException(404, "任务不存在")

    @app.get("/api/v1/agent/jobs/{job_id}/file", dependencies=[Depends(authorized)])
    async def job_file(job_id: str, step_id: str = "collage"):
        value = store.job(job_id)
        if not value:
            raise HTTPException(404, "任务不存在")
        step = next((s for s in value.steps if s.step_id == step_id), None)
        if not step or not step.result or not step.result.get("path"):
            raise HTTPException(404, "结果文件尚不可用")
        path = Path(step.result["path"]).resolve()
        if not path.is_relative_to(settings.data_dir) or not path.is_file():
            raise HTTPException(404, "结果文件不存在")
        return FileResponse(path)

    @app.get("/api/v1/media/{media_id}/file", dependencies=[Depends(authorized)])
    async def media_file(media_id: str):
        media = store.get_media(media_id)
        if not media:
            raise HTTPException(404, "媒体不存在")
        path = Path(media["path"]).resolve()
        if not path.is_relative_to(settings.data_dir) or not path.is_file():
            raise HTTPException(404, "媒体文件不存在")
        return FileResponse(path)

    @app.get("/api/v1/media", dependencies=[Depends(authorized)])
    async def list_media():
        """列出当前账户媒体，供新设备与服务端资料对齐。"""
        items = []
        for m in store.list_media():
            raw_path = m.get("path") or ""
            ext = Path(raw_path).suffix.lstrip(".") or "bin"
            size = 0
            try:
                size = Path(raw_path).resolve().stat().st_size
            except (OSError, ValueError):
                size = 0
            items.append(
                {
                    "id": m["id"],
                    "kind": m["kind"],
                    "name": m.get("name") or m["id"],
                    "created_at": m.get("created_at") or "",
                    "bytes": size,
                    "ext": ext,
                }
            )
        return {"media": items}

    @app.post("/api/v1/comics/generate", dependencies=[Depends(authorized)])
    async def comic(request: Request, style: str = "清新日漫"):
        """兼容旧数组请求体与当前具名对象请求体。"""
        raw = await request.body()
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            raise HTTPException(400, "漫画请求不是有效JSON")
        if isinstance(payload, list):
            media_ids = payload
        elif isinstance(payload, dict):
            media_ids = payload.get("media_ids", payload.get("mediaIds"))
            style = payload.get("style", style)
        else:
            media_ids = None
        if (not isinstance(media_ids, list) or
                not 1 <= len(media_ids) <= 9 or
                not all(isinstance(value, str) and value.strip() for value in media_ids)):
            raise HTTPException(400, "media_ids必须包含1至9个照片ID")
        if len(set(media_ids)) != len(media_ids):
            raise HTTPException(400, "每个画面需要选择不同的原始照片")
        if not isinstance(style, str) or len(style) > 40 or not style.strip():
            raise HTTPException(400, "无效画风")
        captions = payload.get("captions") if isinstance(payload, dict) else None
        layout = payload.get("layout", "auto") if isinstance(payload, dict) else "auto"
        anchors = payload.get("anchors") if isinstance(payload, dict) else None
        if captions is not None:
            try:
                captions = validate_captions(captions, len(media_ids))
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
        if layout not in LAYOUTS:
            raise HTTPException(400, "不支持的漫画排版")
        try:
            anchors = validate_anchors(anchors, len(media_ids), layout)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return submit("comic", {"media_ids": media_ids, "style": style,
                                "captions": captions, "layout": layout,
                                "anchors": [list(point) for point in anchors] if anchors else None})

    @app.post("/api/v1/comics/captions", dependencies=[Depends(authorized)])
    async def comic_captions(request: ComicCaptionRequest):
        paths = []
        for media_id in request.media_ids:
            media = store.get_media(media_id)
            if not media or media["kind"] != "photo":
                raise HTTPException(404, "照片不存在")
            path = Path(media["path"]).resolve()
            if not path.is_relative_to(settings.data_dir) or not path.is_file():
                raise HTTPException(404, "照片文件不存在")
            paths.append(path)
        return await asyncio.to_thread(suggest_captions, paths)

    @app.get("/api/v1/comics/jobs/{job_id}", dependencies=[Depends(authorized)])
    async def comic_job(job_id: str):
        value = store.job(job_id)
        if not value or value.kind != "comic":
            raise HTTPException(404, "漫画任务不存在")
        return value

    @app.patch("/api/v1/comics/jobs/{job_id}/composition", dependencies=[Depends(authorized)])
    async def edit_comic_composition(job_id: str, request: ComicCompositionRequest):
        job = store.job(job_id)
        if not job or job.kind != "comic":
            raise HTTPException(404, "漫画任务不存在")
        if job.state != "succeeded":
            raise HTTPException(409, "只能修改已完成的漫画")
        edits = [step for step in job.steps if step.action == "edit"]
        try:
            captions = validate_captions(request.captions, len(edits))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if request.layout not in LAYOUTS:
            raise HTTPException(400, "不支持的漫画排版")
        try:
            anchors = validate_anchors(request.anchors, len(edits), request.layout)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        paths = []
        for step in edits:
            if not step.result or not step.result.get("path"):
                raise HTTPException(409, "单图结果缺失，不能重新排版")
            path = Path(step.result["path"]).resolve()
            if not path.is_relative_to(settings.data_dir) or not path.is_file():
                raise HTTPException(404, "单图文件不存在")
            paths.append(path)
        result = await asyncio.to_thread(compose_comic, paths, captions, request.layout,
                                         settings.data_dir / "generated" / f"{job_id}-collage.jpg",
                                         [list(point) for point in anchors] if anchors else None)
        collage = next(step for step in job.steps if step.step_id == "collage")
        collage.result = result
        collage.input = {"captions": captions, "layout": request.layout,
                         "anchors": [list(point) for point in anchors] if anchors else None}
        job.result = result
        job.updated_at = datetime.now(timezone.utc)
        store.save_job(job)
        return result

    @app.post("/api/v1/reports/generate", dependencies=[Depends(authorized)])
    async def report(recording_id: str, kind: str):
        return submit("report", {"recording_id": recording_id, "kind": kind})

    @app.get("/api/v1/reports", dependencies=[Depends(authorized)])
    async def reports(kind: str | None = None):
        return store.reports(kind)

    @app.get("/api/v1/reports/{report_id}", dependencies=[Depends(authorized)])
    async def get_report(report_id: str):
        value = store.report(report_id)
        if not value:
            raise HTTPException(404, "报告不存在")
        return value

    @app.get("/api/v1/reports/{report_id}/docx", dependencies=[Depends(authorized)])
    async def download_report_docx(report_id: str):
        value = store.report(report_id)
        if not value:
            raise HTTPException(404, "报告不存在")
        job_value = store.job(report_id)
        created_at = job_value.created_at if job_value else None
        content = await asyncio.to_thread(
            build_report_docx, value["data"], kind=value["kind"], created_at=created_at)
        safe_kind = {"meeting": "会议", "group": "组会", "medical": "就诊嘱托",
                     "class": "课堂", "memo": "语音备忘"}.get(value["kind"], "录音")
        filename = f"{safe_kind}报告-{report_id[:8]}.docx"
        from urllib.parse import quote
        disposition = f"attachment; filename=report-{report_id[:8]}.docx; filename*=UTF-8''{quote(filename)}"
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": disposition, "Content-Length": str(len(content))},
        )

    @app.post("/api/v1/reports/from-text", dependencies=[Depends(authorized)])
    async def report_from_text(request: TextReportRequest):
        source_id = str(uuid4())
        store.add_memory(source_id, "transcript", request.transcript, source_id,
                         datetime.now(timezone.utc).isoformat())
        return submit("report_text", {"kind": request.kind, "recording_id": source_id,
                                      "transcript": request.transcript})

    @app.patch("/api/v1/reports/{report_id}", dependencies=[Depends(authorized)])
    async def edit_report(report_id: str, request: ReportEditRequest):
        value = store.report(report_id)
        if not value:
            raise HTTPException(404, "报告不存在")
        data = value["data"]
        data["title"] = request.title
        data["summary"] = request.summary
        data["edited_by_user"] = True
        store.save_report(report_id, value["kind"], value["recording_id"], data)
        return store.report(report_id)

    @app.post("/api/v1/tasks/extract", dependencies=[Depends(authorized)])
    async def extract(request: ExtractRequest):
        return submit("extract", request.model_dump())

    @app.post("/api/v1/tasks/{task_id}/confirm", dependencies=[Depends(authorized)])
    async def confirm(task_id: str):
        value = store.suggestion(task_id)
        if not value:
            raise HTTPException(404, "任务建议不存在")
        store.confirm_suggestion(task_id)
        return {"id": task_id, "status": "confirmed", "task": value["data"]}

    @app.get("/api/v1/tasks", dependencies=[Depends(authorized)])
    async def tasks():
        return store.suggestions()

    @app.post("/api/v1/memories/search", dependencies=[Depends(authorized)])
    async def search(request: SearchRequest):
        return submit("memory", request.model_dump())

    @app.get("/api/v1/expressions", dependencies=[Depends(authorized)])
    async def expressions():
        path = Path(__file__).parents[2] / "miaoban_app" / "assets" / "emotes" / "catalog.json"
        return {"catalog": json.loads(path.read_text(encoding="utf-8")) if path.exists() else [],
                "states": manager.get("expression").events}

    @app.post("/api/v1/expressions/play", dependencies=[Depends(authorized)])
    async def play(event: str):
        return await manager.get("expression").execute("event", {"event": event},
            Context(settings, store, llm, image, audio, tools, "manual"))

    @app.get("/api/v1/usage", dependencies=[Depends(authorized)])
    async def usage():
        return store.usage_summary()

    @app.delete("/api/v1/data", dependencies=[Depends(authorized)])
    async def clear_data(confirm: str):
        if confirm != "DELETE_MY_DATA":
            raise HTTPException(400, "需要明确的清理确认")
        current = runtime_context.get()
        if current is not None:
            await current.travel.clear()
        active = list(scheduler.running.values())
        for task in active:
            task.cancel()
        if active:
            await asyncio.gather(*active, return_exceptions=True)
        for folder in (settings.data_dir / "uploads", settings.data_dir / "generated"):
            if folder.is_dir():
                for file in folder.rglob("*"):
                    if file.is_file() and file.resolve().is_relative_to(settings.data_dir):
                        file.unlink()
        store.clear_data()
        for raw in companion.clear():
            path = Path(raw).resolve()
            if path.is_relative_to(settings.data_dir.resolve()):
                path.unlink(missing_ok=True)
        return {"status": "cleared", "backups_preserved": True}

    return app


app = create_app()
