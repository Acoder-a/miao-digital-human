"""意图路由只提供结构化建议，执行权限由工具网关判断。"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Annotated, Literal, Protocol, get_args

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from miaoban.context.builder import routing_text
from miaoban.models import LLMClient, ModelError

Route = Literal["chat", "reminder", "memory_search", "meeting_summary",
                "anime_image", "expression", "travel_plan", "compound", "unknown"]
SkillRoute = Literal["reminder", "memory_search", "meeting_summary", "anime_image",
                     "expression", "travel_plan"]
Affect = Literal["neutral", "happy", "sad", "angry", "surprised", "sleepy"]
MissingInput = Literal["text", "question", "recording_id", "media_ids", "destination", "days", "dates"]
Dependency = Annotated[int, Field(ge=0, le=2)]
Intent = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]

ROUTES = get_args(Route)
ROUTE_TO_JOB = {"reminder": "extract", "memory_search": "memory",
                "meeting_summary": "report", "anime_image": "comic"}
GREETINGS = frozenset({"你好", "您好", "嗨", "在吗", "谢谢", "晚安", "早上好"})
ROUTER_PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "router_planner.md"
ROUTER_INPUT_LIMIT = 640


@dataclass
class DecisionResult:
    """对外兼容的路由结果，包括回退原因和受限子任务。"""
    route: str = "unknown"
    confidence: float = 0.0
    provider: str = "rule"
    latency_ms: int = 0
    error: str | None = None
    is_compound: bool = False
    sub_tasks: list[dict] = field(default_factory=list)
    missing_inputs: list[str] = field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str | None = None
    affect_hint: str = "neutral"


class DecisionProvider(Protocol):
    async def decide(self, instruction: str) -> DecisionResult: ...


class ProposedSubTask(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    route: SkillRoute
    intent: Intent
    depends_on: list[Dependency] = Field(default_factory=list, max_length=2)


class ProposedDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    route: Route
    confidence: float = Field(ge=0, le=1)
    is_compound: bool = False
    sub_tasks: list[ProposedSubTask] = Field(default_factory=list, max_length=3)
    missing_inputs: list[MissingInput] = Field(default_factory=list, max_length=7)
    needs_clarification: bool = False
    clarification_question: Question | None = None
    affect_hint: Affect = "neutral"

    @model_validator(mode="after")
    def check_plan(self) -> ProposedDecision:
        if self.is_compound != (self.route == "compound"):
            raise ValueError("复合路由与标记必须一致")
        if self.is_compound and len(self.sub_tasks) < 2:
            raise ValueError("复合任务至少需要两个子任务")
        if not self.is_compound and self.sub_tasks:
            raise ValueError("单一路由不能携带子任务")
        dependencies = {}
        for index, task in enumerate(self.sub_tasks):
            if len(set(task.depends_on)) != len(task.depends_on):
                raise ValueError("存在重复子任务依赖")
            if index in task.depends_on or any(dep >= len(self.sub_tasks) for dep in task.depends_on):
                raise ValueError("子任务依赖不存在或指向自身")
            dependencies[index] = task.depends_on
        try:
            TopologicalSorter(dependencies).prepare()
        except CycleError:
            raise ValueError("子任务依赖不能成环") from None
        if len(set(self.missing_inputs)) != len(self.missing_inputs):
            raise ValueError("缺少输入字段不能重复")
        if self.needs_clarification != bool(self.clarification_question):
            raise ValueError("澄清标记与问题必须一致")
        if self.missing_inputs and not self.needs_clarification:
            raise ValueError("缺少输入时必须请求澄清")
        return self


class LLMDecisionProvider:
    """复用应用的文本模型及用量统计，未知输出退回本地规则。"""
    def __init__(self, llm: LLMClient, *, timeout_seconds: float = 8.0):
        self.llm = llm
        self.timeout_seconds = timeout_seconds

    async def decide(self, instruction: str) -> DecisionResult:
        settings = self.llm.settings
        if settings.local_text_only or not settings.api_key:
            return DecisionResult(provider="llm", error="local_only" if settings.local_text_only else "not_configured")
        # 路由只需要短指令。长篇原文保留给用户明确发起的业务节点。
        if len(instruction) > ROUTER_INPUT_LIMIT:
            return DecisionResult(provider="llm", error="input_too_long")
        started = time.monotonic()
        try:
            instructions = ROUTER_PROMPT.read_text(encoding="utf-8")
            raw = await asyncio.wait_for(
                self.llm.json(settings.flash, instructions, routing_text(instruction), max_tokens=900),
                timeout=self.timeout_seconds,
            )
            proposal = ProposedDecision.model_validate(raw)
            result = DecisionResult(**proposal.model_dump(), provider="llm")
            for task in result.sub_tasks:
                task["intent"] = routing_text(task["intent"])
            if result.clarification_question:
                result.clarification_question = routing_text(result.clarification_question)
        except (TimeoutError, httpx.TimeoutException):
            result = DecisionResult(provider="llm", error="timeout")
        except ValidationError:
            result = DecisionResult(provider="llm", error="invalid_decision")
        except (ModelError, httpx.HTTPError, OSError, ValueError, TypeError, KeyError, IndexError):
            result = DecisionResult(provider="llm", error="provider_unavailable")
        result.latency_ms = int((time.monotonic() - started) * 1000)
        return result


class RuleBasedDecisionProvider:
    """离线兜底路由，只识别已实现的有限任务类型。"""
    async def decide(self, instruction: str) -> DecisionResult:
        if "日历" in instruction:
            return DecisionResult("unknown", 0.0, error="calendar_tool_unavailable")
        patterns = (("travel_plan", ("旅行", "旅游", "行程规划", "游玩攻略")),
                    ("meeting_summary", ("会议", "医嘱", "录音整理", "报告")),
                    ("anime_image", ("动漫", "漫画", "九宫格")),
                    ("memory_search", ("记忆", "上次", "之前说", "找照片")),
                    ("reminder", ("提醒我", "待办", "记得", "明天")),
                    ("expression", ("好累", "难过", "伤心", "开心")))
        for route, words in patterns:
            if any(word in instruction for word in words):
                return DecisionResult(route, 0.9)
        return DecisionResult("chat", 0.7)


class MockDecisionProvider:
    def __init__(self, result: DecisionResult):
        self.result = result

    async def decide(self, instruction: str) -> DecisionResult:
        return self.result


class DecisionProviderManager:
    """显式请求与寒暄走快路径，其他输入采用可信模型结果或本地规则。"""
    def __init__(self, primary: DecisionProvider, fallback: DecisionProvider,
                 confidence_threshold: float = 0.75):
        self.primary, self.fallback = primary, fallback
        self.confidence_threshold = max(0.75, confidence_threshold)

    async def decide(self, instruction: str, *, requested_route: str | None = None) -> DecisionResult:
        if requested_route is not None:
            if requested_route not in ROUTES or requested_route in {"compound", "unknown"}:
                raise ValueError("未注册的显式路由")
            return DecisionResult(requested_route, 1.0, provider="explicit")
        if instruction.strip(" ！!。?？") in GREETINGS:
            return DecisionResult("chat", 1.0)
        first = await self.primary.decide(instruction)
        if first.route in ROUTES and first.confidence >= self.confidence_threshold and not first.error:
            return first
        second = await self.fallback.decide(instruction)
        second.error = first.error or "low_confidence"
        second.latency_ms += first.latency_ms
        return second
