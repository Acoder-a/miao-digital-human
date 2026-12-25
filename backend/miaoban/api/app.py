import asyncio
import contextvars
import hashlib
import hmac
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import ValidationError

from miaoban.agents import Context, ToolRegistry, build_manager
from miaoban.agents.planner import TaskPlanner
from miaoban.agents.router import (
    DecisionProviderManager,
    LLMDecisionProvider,
    RuleBasedDecisionProvider,
)
from miaoban.context.builder import ContextBuilder
from miaoban.context.history import PersistentSessionManager
from miaoban.context.memory import search_memory as retrieve_memory
from miaoban.context.user_persona import UserPersonaStore
from miaoban.context.video_digest import VideoDigestStore
from miaoban.infra.auth import AuthStore
from miaoban.infra.config import Settings
from miaoban.infra.discovery import start_discovery, stop_discovery
from miaoban.infra.observability import AITracer, log_event
from miaoban.infra.store import Store
from miaoban.models import AudioInputAdapter, ImageClient, LLMClient
from miaoban.models.tts import CloudCompanionSpeech
from miaoban.realtime.companion import CompanionChat, CompanionStore
from miaoban.runtime.checkpoint import AccountCheckpoints
from miaoban.runtime.lifecycle import AgentOrchestrator, AgentRuntime
from miaoban.runtime.scheduled_tasks import ScheduledTaskStore, run_scheduler_loop
from miaoban.runtime.scheduler import TaskScheduler
from miaoban.tools.demo_mcp import server_command
from miaoban.tools.gateway import ToolGateway
from miaoban.tools.mcp import MCPClientManager, MCPServerConfig
from miaoban.tools.registry import build_native_skills

from .account import register_account
from .audit import register_audit
from .auth import register_auth
from .chat import register_chat
from .chronicles import register_chronicles
from .comic import register_comic
from .companion import register_companion
from .expressions import register_expressions
from .jobs import register_jobs
from .media import register_media
from .persona_video import register_persona_video
from .reports import register_reports
from .sandbox import register_sandbox
from .scheduled_tasks import register_scheduled_tasks
from .schemas import MemoryArgs, PhotoArgs
from .tasks import register_tasks


def create_app(settings: Settings | None = None, llm_transport=None) -> FastAPI:
    """装配账户隔离、Agent 任务、实时通话和媒体接口。"""
    base_settings = settings or Settings.from_env()
    from miaoban.agents.travel.provider import configure_baidu
    from miaoban.agents.travel.service import TravelPlanningSkill
    from miaoban.api.travel import travel_router
    base_settings.data_dir.mkdir(parents=True, exist_ok=True)
    auth = AuthStore(base_settings.data_dir / "auth.db")
    audio = AudioInputAdapter()
    planner = TaskPlanner()
    speech = CloudCompanionSpeech(
        base_settings.image_api_key, base_settings.image_endpoint,
        os.getenv("MIAOBAN_PUBLIC_API_ORIGIN", ""))
    companion_chat = CompanionChat(os.getenv("MIAOBAN_COMPANION_LLM_URL", ""))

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
        user_persona: UserPersonaStore
        videos: VideoDigestStore
        scheduled_tasks: ScheduledTaskStore
        tracer: AITracer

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
            user_persona = UserPersonaStore(user_settings.data_dir / "user_persona.db")
            videos = VideoDigestStore(user_settings.data_dir / "video_digest.db")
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
                return await asyncio.to_thread(retrieve_memory, store, question, category)

            # 以下是项目内原生工具，由 Agent 权限标签限制调用；它们不经过 MCP。
            tools.register("inspect_photo", PhotoArgs, inspect_photo, {"media"},
                           "校验已上传照片并读取真实像素尺寸")
            tools.register("search_memory", MemoryArgs, search_memory, {"memory"},
                           "按关键词与类别检索真实SQLite记忆")
            manager = build_manager()
            checkpoints = AccountCheckpoints(user_settings.data_dir)
            scheduler = TaskScheduler(store, manager, lambda job_id: Context(
                user_settings, store, llm, image, audio, tools, job_id),
                checkpoints=checkpoints, account_id=username, max_steps=user_settings.harness_max_steps)
            scheduler.recover_interrupted()
            native_skills = build_native_skills(planner, scheduler, store,
                                                user_settings.harness_max_steps)
            # 演示知识库与百度真实地图相互独立；未配置 AK 时不注册地图服务。
            mcp = MCPClientManager({"knowledge_demo": MCPServerConfig(
                "knowledge_demo", "stdio",
                command=server_command(),
                allowed_tools=frozenset({"search_knowledge"}))})
            gateway = ToolGateway(native_skills, mcp, audit=scheduler.journal.audit)
            configure_baidu(mcp, user_settings.baidu_maps_api_key)
            travel = TravelPlanningSkill(user_settings, store, llm, gateway, companion.personality,
                                         checkpoints=checkpoints, event_callback=scheduler._publish,
                                         journal=scheduler.journal)
            scheduler.gateway, scheduler.travel = gateway, travel
            native_skills.register(travel.native())
            decision = DecisionProviderManager(
                LLMDecisionProvider(llm, timeout_seconds=user_settings.router_timeout_seconds),
                RuleBasedDecisionProvider(), user_settings.router_confidence_threshold)
            context_builder = ContextBuilder(store)

            async def harness_chat(text: str, turns: list[dict]):
                await asyncio.to_thread(user_persona.observe_message, text, source="chat")
                pairs, facts = await asyncio.to_thread(context_builder.chat, text, turns[:-1])
                persona_context = await asyncio.to_thread(user_persona.prompt_context)
                return await companion_chat.reply(
                    {"id": "miaoban", "name": "喵伴", "personality": companion.personality()},
                    pairs, facts, text, llm, user_persona_context=persona_context)
            harness = AgentRuntime(decision, AgentOrchestrator(planner, scheduler, gateway,
                max_steps=user_settings.harness_max_steps),
                max_steps=user_settings.harness_max_steps,
                timeout_seconds=user_settings.harness_timeout_seconds,
                chat_handler=harness_chat, session_manager=PersistentSessionManager(store, username),
                journal=scheduler.journal)
            scheduler.events = harness.events
            runtime = UserRuntime(username, user_settings, store, llm, image,
                                  tools, manager, scheduler, companion, harness, gateway, travel,
                                  user_persona, videos, ScheduledTaskStore(store),
                                  AITracer(user_settings.data_dir))
            self.items[username] = runtime
            return runtime

        async def close(self):
            for runtime in list(self.items.values()):
                await runtime.travel.close()
                runtime.scheduler.closing = True
                tasks = list(runtime.scheduler.running.values())
                for task in tasks:
                    task.cancel()
                if tasks:
                    await asyncio.gather(*tasks, return_exceptions=True)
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
        sched_task = asyncio.create_task(run_scheduler_loop(registry, interval_seconds=30.0))

        async def _prewarm_voice():
            try:
                from miaoban.models.dafeiyu_rvc import DafeiyuRvcConverter
                from miaoban.realtime.companion import CompanionSpeech

                kokoro_dir = os.getenv("MIAOBAN_KOKORO_MODEL_DIR", "").strip()
                if not kokoro_dir or not Path(kokoro_dir).is_dir():
                    fallback = Path(__file__).resolve().parents[3] / "models" / "kokoro-zh"
                    if fallback.is_dir():
                        kokoro_dir = str(fallback)
                if kokoro_dir:
                    tts = CompanionSpeech(model_dir=kokoro_dir)
                    if tts.ready():
                        warm_wav = base_settings.data_dir / "_warmup.wav"
                        await tts.speak("好", "zf_001", warm_wav)
                        warm_wav.unlink(missing_ok=True)
                await DafeiyuRvcConverter.shared().warmup()
            except Exception:
                pass

        prewarm_task = asyncio.create_task(_prewarm_voice())
        yield
        prewarm_task.cancel()
        sched_task.cancel()
        await asyncio.gather(prewarm_task, sched_task, return_exceptions=True)
        if zc is not None:
            await asyncio.to_thread(stop_discovery, zc)
        await speech.close()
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
        request_id = request.headers.get("X-Request-Id") or str(uuid4())
        started_at = asyncio.get_running_loop().time()
        try:
            if marker is not None and request.method in {"POST", "PATCH", "PUT", "DELETE"}:
                request_key = request.headers.get("Idempotency-Key") or request_id
                journal = runtime_context.get().scheduler.journal
                with journal.calls.scope(request_key, request.method + ":" + request.url.path):
                    response = await call_next(request)
            else:
                response = await call_next(request)
            response.headers["X-Request-Id"] = request_id
            elapsed_ms = int((asyncio.get_running_loop().time() - started_at) * 1000)
            if request.url.path.startswith("/api/"):
                log_event(
                    "http_request",
                    request_id=request_id,
                    method=request.method,
                    path=request.url.path,
                    status=response.status_code,
                    duration_ms=elapsed_ms,
                )
            return response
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
        message = "请求字段无效" if isinstance(exc, ValidationError) else str(exc)
        return JSONResponse(status_code=400, content={"error": {"code": "INVALID_INPUT", "message": message}})

    @app.exception_handler(RequestValidationError)
    async def handle_invalid_body(_, exc):
        return JSONResponse(status_code=422, content={"detail": [
            {"type": error.get("type", "invalid"), "msg": "请求字段无效"}
            for error in exc.errors()]})

    @app.get("/api/v1/health")
    async def health():
        return {"status": "ok", "version": "2.0.0", "models": {
            "flash": settings.flash, "plus": settings.plus, "image": settings.image},
            "model_key_configured": bool(settings.api_key),
            "image_key_configured": bool(settings.image_api_key),
            "audio_verified": audio.verified,
            "audio_model_ready": audio.model_ready()}

    @app.get("/download/apk")
    async def download_apk():
        apk = Path(__file__).resolve().parents[3] / "miaoban-latest-release.apk"
        if not apk.is_file():
            raise HTTPException(404, "最新安装包尚未生成")
        return FileResponse(
            apk,
            media_type="application/vnd.android.package-archive",
            filename="miaoban-latest-release.apk",
        )


    def submit(kind: str, payload: dict):
        plan = planner.plan(kind, payload)
        if len(plan.steps) > settings.harness_max_steps:
            raise ValueError("Agent 计划步骤过多")
        return scheduler.submit(kind, plan)


    register_audit(app, authorized, runtime_context)
    register_auth(app, auth, base_settings)
    register_media(app, authorized, settings, store)
    register_companion(app, audio, auth, authorized, base_settings, companion, companion_chat, image, llm, registry, runtime_context, settings, speech, store)
    register_chat(app, authorized, gateway, harness, runtime_context)
    register_jobs(app, authorized, harness, planner, runtime_context, scheduler, settings, store, submit)
    register_chronicles(app, authorized, settings, store, submit)
    register_comic(app, authorized, settings, store, submit)
    register_reports(app, authorized, store, submit)
    register_tasks(app, authorized, store, submit)
    register_expressions(app, audio, authorized, image, llm, manager, settings, store, tools)
    register_account(app, authorized, companion, runtime_context, scheduler, settings, store)
    register_persona_video(app, authorized, runtime_context)
    register_scheduled_tasks(app, authorized, runtime_context)
    register_sandbox(app, authorized, runtime_context, submit)
    return app


app = create_app()
