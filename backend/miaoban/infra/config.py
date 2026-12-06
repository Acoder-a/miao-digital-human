import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    base_url: str
    api_key: str = field(repr=False)
    app_token: str = field(repr=False)
    data_dir: Path
    flash: str
    plus: str
    image: str
    image_api_key: str = field(default="", repr=False)
    image_endpoint: str = "https://llm-v9l93n95c1rthu6e.cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
    local_text_only: bool = False
    router_timeout_seconds: float = 8.0
    router_confidence_threshold: float = 0.75
    harness_max_steps: int = 32
    harness_timeout_seconds: float = 180.0
    baidu_maps_api_key: str = field(default="", repr=False)
    travel_font_path: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        # 读取本机配置但不修改进程环境；系统环境优先，密钥值不可写入日志。
        local: dict[str, str] = {}
        env_file = Path(__file__).resolve().parents[2] / ".env"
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
            router_timeout_seconds=max(0.1, min(30.0, float(get("MIAOBAN_ROUTER_TIMEOUT_SECONDS", "8")))),
            router_confidence_threshold=max(0.75, min(1.0, float(get("MIAOBAN_ROUTER_CONFIDENCE_THRESHOLD", "0.75")))),
            harness_max_steps=int(get("HARNESS_MAX_STEPS", "32")),
            harness_timeout_seconds=float(get("HARNESS_TIMEOUT_SECONDS", "180")),
            baidu_maps_api_key=get("BAIDU_MAPS_API_KEY"),
            travel_font_path=get("TRAVEL_FONT_PATH"),
        )
