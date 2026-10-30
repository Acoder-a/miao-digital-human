import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    base_url: str
    api_key: str
    app_token: str
    data_dir: Path
    flash: str
    plus: str
    image: str
    image_api_key: str = ""
    image_endpoint: str = "https://llm-v9l93n95c1rthu6e.cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
    local_text_only: bool = False
    jev_enabled: bool = False
    jev_api_url: str = "https://tokendance.space/gateway/typesafe/v1/systemone"
    jev_model: str = "bocha-jev-v1"
    jev_gateway_api_key: str = ""
    jev_timeout_seconds: float = 15.0
    jev_max_retries: int = 1
    jev_confidence_threshold: float = 0.85
    harness_max_steps: int = 32
    harness_timeout_seconds: float = 180.0
    baidu_maps_api_key: str = field(default="", repr=False)
    travel_font_path: str = ""
    avatar_runtime_url: str = ""
    avatar_runtime_token: str = field(default="", repr=False)

    @classmethod
    def from_env(cls) -> "Settings":
        # 读取本机配置但不修改进程环境；系统环境优先，密钥值不可写入日志。
        local: dict[str, str] = {}
        env_file = Path(__file__).resolve().parents[1] / ".env"
        if env_file.is_file():
            for raw in env_file.read_text(encoding="utf-8-sig").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                    value = value[1:-1]
                local[key.strip()] = value

        def get(name: str, default: str = "") -> str:
            return os.environ.get(name, local.get(name, default))

        return cls(
            base_url=get("QNAI_BASE_URL", "https://api.qnaigc.com/v1").rstrip("/"),
            api_key=get("QNAI_API_KEY"),
            app_token=get("MIAOBAN_APP_TOKEN"),
            data_dir=Path(get("MIAOBAN_DATA_DIR", "./storage")).resolve(),
            flash=get("MODEL_FLASH", "qwen/qwen3.7-flash"),
            plus=get("MODEL_PLUS", "qwen/qwen3.7-plus"),
            image=get("MODEL_IMAGE", "qwen-image-3.0"),
            image_api_key=get("DASHSCOPE_API_KEY"),
            image_endpoint=get("DASHSCOPE_IMAGE_ENDPOINT", "https://llm-v9l93n95c1rthu6e.cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"),
            local_text_only=get("MIAOBAN_LOCAL_TEXT_ONLY").strip().lower()
            in {"1", "true", "yes", "on"},
            jev_enabled=get("JEV_ENABLED", "false").lower() in {"1", "true", "yes", "on"},
            jev_api_url=get("JEV_API_URL", "https://tokendance.space/gateway/typesafe/v1/systemone"),
            jev_model=get("JEV_MODEL", "bocha-jev-v1"),
            jev_gateway_api_key=get("JEV_GATEWAY_API_KEY"),
            jev_timeout_seconds=float(get("JEV_TIMEOUT_SECONDS", "15")),
            jev_max_retries=max(0, min(1, int(get("JEV_MAX_RETRIES", "1")))),
            jev_confidence_threshold=float(get("JEV_CONFIDENCE_THRESHOLD", "0.85")),
            harness_max_steps=int(get("HARNESS_MAX_STEPS", "32")),
            harness_timeout_seconds=float(get("HARNESS_TIMEOUT_SECONDS", "180")),
            baidu_maps_api_key=get("BAIDU_MAPS_API_KEY"),
            travel_font_path=get("TRAVEL_FONT_PATH"),
            avatar_runtime_url=get("MIAOBAN_AVATAR_RUNTIME_URL").rstrip("/"),
            avatar_runtime_token=get("MIAOBAN_AVATAR_RUNTIME_TOKEN"),
        )
