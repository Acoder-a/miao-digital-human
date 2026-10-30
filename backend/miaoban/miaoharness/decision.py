"""结构化意图决策；模型输出只决定路由，不能授予操作权限。"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from ..config import Settings

ROUTES = ("chat", "reminder", "memory_search", "meeting_summary",
          "anime_image", "expression", "travel_plan", "unknown")
ROUTE_TO_JOB = {"reminder": "extract", "memory_search": "memory",
                "meeting_summary": "report", "anime_image": "comic"}


@dataclass
class DecisionResult:
    """统一记录路由、置信度、供应商和可诊断的失败原因。"""
    route: str = "unknown"
    confidence: float = 0.0
    probabilities: dict[str, float] = field(default_factory=dict)
    additional_judgments: dict[str, Any] = field(default_factory=dict)
    provider: str = "rule"
    latency_ms: int = 0
    error: str | None = None


class DecisionProvider(Protocol):
    async def decide(self, instruction: str) -> DecisionResult: ...


def minimal_state(instruction: str) -> str:
    """仅向 Jev 发送截断并脱敏的意图提示，不发送完整历史。"""
    short = instruction[:240]
    short = re.sub(r"(?i)(?:sk-[a-z0-9_-]{12,}|(?:[\w.+-]+)@[\w.-]+\.[a-z]{2,})", "[已脱敏]", short)
    short = re.sub(r"\b1[3-9]\d{9}\b", "[手机号]", short)
    return short


def _number(value: Any) -> float | None:
    try:
        number = float(value)
        return number if 0 <= number <= 1 else None
    except (TypeError, ValueError):
        return None


def parse_jev_response(payload: Any, expected_model: str) -> DecisionResult:
    """校验网关响应的模型、路由和概率，拒绝未知结构。"""
    if not isinstance(payload, dict):
        raise ValueError("invalid_response")
    actual = payload.get("model")
    if actual and actual != expected_model:
        raise ValueError("model_mismatch")
    answers = payload.get("answers")
    if not isinstance(answers, dict):
        raise ValueError("missing_answers")
    answer = answers.get("route")
    if not isinstance(answer, dict):
        raise ValueError("missing_route")
    route = answer.get("choice", answer.get("value"))
    if route not in ROUTES:
        raise ValueError("invalid_route")
    raw_prob = answer.get("probabilities", {})
    probabilities = {key: value for key, raw in (raw_prob.items() if isinstance(raw_prob, dict) else [])
                     if key in ROUTES and (value := _number(raw)) is not None}
    confidence = _number(answer.get("confidence"))
    if confidence is None:
        confidence = probabilities.get(route, 0.0)
    judgments: dict[str, Any] = {}
    for key in ("fatigue", "excitement"):
        item = answers.get(key)
        if isinstance(item, dict):
            judgments[key] = _number(item.get("score", item.get("value")))
    explicit = answers.get("explicit_action")
    if isinstance(explicit, dict):
        # Noul 只是“是否明确要求动作”的概率判断，不能当作用户授权。
        judgments["explicit_action"] = {
            "value": explicit.get("value"),
            "probability": _number(explicit.get("probability")),
        }
    return DecisionResult(route, confidence, probabilities, judgments, "jev")


class JevDecisionProvider:
    """调用 Jev 网关；不可用或超时交由管理器回退到本地规则。"""
    def __init__(self, settings: Settings, transport=None):
        self.settings = settings
        self.transport = transport

    async def decide(self, instruction: str) -> DecisionResult:
        started = time.monotonic()
        if (not self.settings.jev_enabled or not self.settings.jev_gateway_api_key or
                self.settings.jev_gateway_api_key == "YOUR_NEW_API_KEY"):
            return DecisionResult(provider="jev", error="not_configured")
        # 长文本可能包含录音原文或个人经历，不把它们整体送到决策网关。
        if len(instruction) > 240:
            return DecisionResult(provider="jev", error="input_too_long_for_gateway")
        state = minimal_state(instruction)
        questions: dict[str, Any] = {"route": {
            "type": "choice", "instructions": "Classify the user's primary intent.",
            "criteria": {route: route.replace("_", " ") for route in ROUTES},
        }}
        if any(word in state for word in ("累", "困", "兴奋", "开心", "难过")):
            questions["fatigue"] = {"type": "score", "instructions": "Fatigue intensity from 0 to 1"}
            questions["excitement"] = {"type": "score", "instructions": "Excitement intensity from 0 to 1"}
        if any(word in state for word in ("提醒", "待办", "删除", "修改")):
            questions["explicit_action"] = {"type": "noul", "instructions": "Did user explicitly request an action?"}
        try:
            async with httpx.AsyncClient(timeout=self.settings.jev_timeout_seconds,
                                         transport=self.transport) as client:
                response = await client.post(self.settings.jev_api_url,
                    json={"model": self.settings.jev_model, "state": state, "questions": questions},
                    headers={"Authorization": f"Bearer {self.settings.jev_gateway_api_key}"})
                response.raise_for_status()
                result = parse_jev_response(response.json(), self.settings.jev_model)
        except httpx.TimeoutException:
            result = DecisionResult(provider="jev", error="timeout")
        except httpx.HTTPStatusError as exc:
            result = DecisionResult(provider="jev", error=f"http_{exc.response.status_code}")
        except (httpx.HTTPError, ValueError, TypeError):
            result = DecisionResult(provider="jev", error="invalid_or_unavailable")
        result.latency_ms = int((time.monotonic() - started) * 1000)
        return result


class RuleBasedDecisionProvider:
    """离线兜底路由，只识别已实现的有限任务类型。"""
    async def decide(self, instruction: str) -> DecisionResult:
        if "日历" in instruction:
            return DecisionResult("unknown", 0.0, provider="rule", error="calendar_tool_unavailable")
        patterns = (("travel_plan", ("旅行", "旅游", "行程规划", "游玩攻略")),
                    ("meeting_summary", ("会议", "医嘱", "录音整理", "报告")),
                    ("anime_image", ("动漫", "漫画", "九宫格")),
                    ("memory_search", ("记忆", "上次", "之前说", "找照片")),
                    ("reminder", ("提醒我", "待办", "记得", "明天")),
                    ("expression", ("好累", "难过", "伤心", "开心")))
        for route, words in patterns:
            if any(word in instruction for word in words):
                return DecisionResult(route, 0.9, provider="rule")
        return DecisionResult("chat", 0.7, provider="rule")


class MockDecisionProvider:
    def __init__(self, result: DecisionResult):
        self.result = result

    async def decide(self, instruction: str) -> DecisionResult:
        return self.result


class DecisionProviderManager:
    """优先使用高置信度 Jev 结果，其余情况走确定性规则。"""
    def __init__(self, primary: DecisionProvider, fallback: DecisionProvider,
                 confidence_threshold: float = 0.85):
        self.primary, self.fallback = primary, fallback
        self.confidence_threshold = confidence_threshold

    async def decide(self, instruction: str) -> DecisionResult:
        # 明显的寒暄留在本地，避免一次普通聊天增加网关延迟。
        if instruction.strip(" ！!。?？") in {"你好", "嗨", "在吗", "谢谢", "晚安", "早上好"}:
            return await self.fallback.decide(instruction)
        first = await self.primary.decide(instruction)
        if first.route in ROUTES and first.route != "unknown" and first.confidence >= self.confidence_threshold:
            return first
        second = await self.fallback.decide(instruction)
        second.error = first.error or ("low_confidence" if first.provider == "jev" else first.error)
        return second
