"""人格与载体指令协议；实时语音和动画不经过 Jev 决策网关。"""
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class PersonaPackage:
    """把语言风格、情绪策略和表情映射固定为可复用配置。"""
    id: str
    name: str
    personality: str
    language_style: str
    interaction_preferences: dict[str, Any] = field(default_factory=dict)
    emotional_strategy: dict[str, Any] = field(default_factory=dict)
    expression_map: dict[str, str] = field(default_factory=dict)
    action_map: dict[str, str] = field(default_factory=dict)
    idle_behavior: str = "smile"


MIAOBAN = PersonaPackage(
    id="miaoban", name="喵伴", personality="温柔、好奇、尊重边界",
    language_style="自然简短，先回应用户感受，再提供帮助",
    expression_map={"idle": "smile", "happy": "laugh", "sad": "sad",
                    "angry": "angry", "surprised": "shocked", "sleepy": "asleep"},
    action_map={"happy": "wave", "sad": "comfort"})


class PersonaRegistry:
    """管理内置及后续注册的人格配置。"""
    def __init__(self):
        self.items = {MIAOBAN.id: MIAOBAN}

    def register(self, persona: PersonaPackage):
        self.items[persona.id] = persona

    def get(self, persona_id: str) -> PersonaPackage:
        return self.items[persona_id]


class EmbodimentAdapter(Protocol):
    """不同载体共用的表情、语音和交互事件接口。"""
    def send_expression(self, emotion: str, intensity: float, duration: float,
                        animation_id: str | None = None) -> dict: ...
    def send_speech(self, text: str) -> dict: ...
    def update_state(self, state: str) -> dict: ...
    def handle_user_event(self, event: dict) -> dict: ...


class FlutterAdapter:
    """生成可序列化指令，交由现有 Flutter 动画与 TTS 层播放。"""
    def send_expression(self, emotion, intensity, duration, animation_id=None):
        return {"event": "expression.play", "emotion": emotion,
                "intensity": intensity, "duration": duration, "animation_id": animation_id}

    def send_speech(self, text):
        return {"event": "speech.speak", "text": text}

    def update_state(self, state):
        return {"event": "state.update", "state": state}

    def handle_user_event(self, event):
        return {"event": "user.event", "payload": event}


class DesktopAdapter(EmbodimentAdapter, Protocol):
    pass


class DigitalHumanAdapter(EmbodimentAdapter, Protocol):
    pass


class RobotAdapter(EmbodimentAdapter, Protocol):
    pass
