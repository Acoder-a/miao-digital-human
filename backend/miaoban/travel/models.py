"""表单与模型提取共用约束；明确填写的表单字段优先于自然语言推断。"""
from datetime import date
from pydantic import BaseModel, Field


class TravelRequest(BaseModel):
    text: str = Field(default="", max_length=3000)
    origin: str | None = Field(default=None, max_length=80)
    destination: str | None = Field(default=None, max_length=80)
    start_date: date | None = None
    days: int | None = Field(default=None, ge=1, le=7)
    people: int | None = Field(default=None, ge=1, le=20)
    budget: float | None = Field(default=None, gt=0, le=1000000)
    hotel_budget: float | None = Field(default=None, gt=0, le=100000)
    transport_mode: str | None = Field(default=None, max_length=20)
    preferences: list[str] | None = Field(default=None, max_length=10)


class TravelPreferences(BaseModel):
    origin: str | None = Field(default=None, max_length=80)
    destination: str = Field(min_length=1, max_length=80)
    start_date: date
    days: int = Field(default=3, ge=1, le=7)
    people: int = Field(default=1, ge=1, le=20)
    budget: float = Field(gt=0, le=1000000)
    hotel_budget: float | None = Field(default=None, gt=0, le=100000)
    transport_mode: str = Field(default="智能选择", max_length=20)
    preferences: list[str] = Field(default_factory=list, max_length=10)


class TravelSubmission(BaseModel):
    job_id: str
    message: str = "旅行规划已提交，可在喵伴旅行中查看实际进度"


class TravelError(Exception):
    """只承载可公开给用户的业务提示，不包装原始远程异常。"""
