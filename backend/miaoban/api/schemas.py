import logging
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from miaoban.models.tts import CloudCompanionSpeech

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


class HarnessChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=2000)


class HarnessEventRequest(BaseModel):
    event_id: str | None = Field(default=None, min_length=8, max_length=100)
    session_id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=4000)
    payload: dict = Field(default_factory=dict)
    mode: Literal["auto", "chat"] = "auto"
    history: list[HarnessChatMessage] | None = Field(default=None, max_length=12)

    @field_validator("history")
    @classmethod
    def validate_history(cls, history: list[HarnessChatMessage] | None) -> list[HarnessChatMessage] | None:
        if history is not None and (
            len(history) % 2 or any(
                message.role != ("user" if index % 2 == 0 else "assistant")
                for index, message in enumerate(history)
            )
        ):
            raise ValueError("对话历史需要按时间顺序提供完整的问答")
        return history


class HarnessToolRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    tool_id: str = Field(min_length=1, max_length=150)
    arguments: dict = Field(default_factory=dict)
    confirmed: bool = False


class JobResumeRequest(BaseModel):
    approved: bool | None = Field(default=None, strict=True)
    overrides: dict | None = None

