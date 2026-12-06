"""与模型供应商解耦的事件运行时，限制输入、步骤和执行时长。"""
from __future__ import annotations

import asyncio
import hashlib
import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from uuid import uuid4

from miaoban.agents.router import DecisionProviderManager, DecisionResult
from miaoban.runtime.telemetry import RunCost, run_cost


@dataclass
class HarnessEvent:
    """一次用户请求；账户与会话 ID 用于隔离不同人的上下文。"""
    account_id: str
    session_id: str
    text: str
    payload: dict[str, Any] = field(default_factory=dict)
    event_id: str = field(default_factory=lambda: str(uuid4()))
    chat_history: list[dict[str, str]] | None = None


@dataclass
class HarnessResponse:
    """统一返回任务状态、执行结果及客户端表情/语音指令。"""
    event_id: str
    state: str
    route: str
    message: str
    result: dict[str, Any] = field(default_factory=dict)
    expression: dict[str, Any] | None = None
    provider: str = "rule"


class EventBus:
    """向已订阅者发布生命周期事件，兼容同步与异步回调。"""
    def __init__(self):
        self._subscribers: dict[str, list[Callable]] = {}

    def subscribe(self, event_type: str, callback: Callable) -> None:
        self._subscribers.setdefault(event_type, []).append(callback)

    async def publish(self, event_type: str, payload: dict) -> None:
        for callback in self._subscribers.get(event_type, []):
            result = callback(payload)
            if asyncio.iscoroutine(result):
                await result


class StateManager:
    """记录事件的当前阶段，供任务中心查询。"""
    TERMINAL = {"completed", "failed", "cancelled", "needs_input"}

    def __init__(self):
        self.states: dict[str, str] = {}

    def set(self, event_id: str, state: str) -> None:
        self.states[event_id] = state


class SessionManager:
    """仅保留每个账户、会话最近若干轮对话，防止上下文无限增长。"""
    def __init__(self, max_turns: int = 12):
        self.max_turns = max_turns
        self.turns: dict[tuple[str, str], list[dict]] = {}

    def append(self, account_id: str, session_id: str, role: str, text: str) -> None:
        key = (account_id, session_id)
        turns = self.turns.setdefault(key, [])
        turns.append({"role": role, "text": text[:2000], "at": datetime.now(timezone.utc).isoformat()})
        del turns[:-self.max_turns]

    def get(self, account_id: str, session_id: str) -> list[dict]:
        return list(self.turns.get((account_id, session_id), []))


class ErrorRecovery:
    """将内部错误转换为可理解的提示，避免暴露服务端细节。"""
    @staticmethod
    def message(error: Exception) -> str:
        if isinstance(error, asyncio.TimeoutError):
            return "处理超时，请稍后重试；已完成的操作不会自动重复执行。"
        return "处理暂时失败，请在任务中心查看状态后手动重试。"


class AgentOrchestrator:
    """把意图映射到已注册技能；持久任务仍由原调度器执行。"""
    def __init__(self, planner, scheduler, gateway, max_steps: int = 32):
        self.planner, self.scheduler, self.gateway = planner, scheduler, gateway
        self.max_steps = max_steps

    async def dispatch(self, route: str, payload: dict, context, decision=None) -> tuple[str, dict]:
        """仅允许固定路由调用工具，失败时返回可追踪的错误码。"""
        tool_by_route = {"reminder": "native:reminder", "memory_search": "native:memory_search",
                         "meeting_summary": "native:meeting_summary", "anime_image": "native:anime_image",
                         "expression": "native:emotion_expression", "travel_plan": "native:travel_plan"}
        if route == "compound":
            try:
                if not decision or not self.gateway.policy.authorize(
                        account_id=context.account_id, permission="read", confirmed=False):
                    return "needs_input", {"message": "无法提交组合任务"}
                if not all(self.gateway.native.get(tool_by_route[task["route"]].split(":", 1)[1]).enabled
                           for task in decision.sub_tasks):
                    return "needs_input", {"message": "组合任务包含已停用的能力"}
                kind, plan = self.planner.plan_complex(decision, payload["text"], payload)
                if len(plan.steps) > self.max_steps:
                    return "needs_input", {"message": "组合任务步骤过多，请拆分请求"}
                job = self.scheduler.submit(kind, plan, provider=decision.provider, route=route)
                return "completed", {"job_id": job.id, "message": "组合任务已提交"}
            except (KeyError, ValueError, TypeError):
                return "needs_input", {"message": "请补充组合任务需要的录音、照片或其他输入"}
        tool_id = tool_by_route.get(route)
        if not tool_id:
            return "needs_input", {}
        result = await self.gateway.execute(tool_id, payload, context)
        if not result.success:
            return "needs_input", {"error_code": result.error_code, "message": result.error_message}
        return ("completed" if result.data.get("job_id") or route == "expression" else "needs_input"), result.data


class AgentRuntime:
    """串联理解、规划、执行与收尾，并统一处理超时和取消。"""
    def __init__(self, decision: DecisionProviderManager, orchestrator: AgentOrchestrator,
                 *, max_steps: int = 32, timeout_seconds: float = 180,
                 chat_handler: Callable[[str, list[dict]], Awaitable[str]] | None = None,
                 session_manager=None, journal=None):
        self.decision, self.orchestrator = decision, orchestrator
        self.max_steps, self.timeout_seconds = max_steps, timeout_seconds
        self.events = EventBus()
        self.state = StateManager()
        self.sessions = session_manager if session_manager is not None else SessionManager()
        self.journal = journal
        self.recovery = ErrorRecovery()
        self.chat_handler = chat_handler
        self.running: dict[str, asyncio.Task] = {}

    async def handle(self, event: HarnessEvent, context, *, requested_route: str | None = None) -> HarnessResponse:
        """校验请求后按路由处理；会话只保存最终回复，不保存中间工具结果。"""
        if not event.account_id or not event.session_id or len(event.text) > 4000:
            raise ValueError("会话或输入不合法")
        started, decision = time.monotonic(), None
        # 显式客户端历史仅用于本次回复；旧客户端使用每账号持久化会话。
        use_server_history = event.chat_history is None
        if use_server_history:
            self.sessions.append(event.account_id, event.session_id, "user", event.text)
        self.state.set(event.event_id, "understanding")
        await self.events.publish("received", {"event_id": event.event_id})

        async def process():
            nonlocal decision
            # 决策层只选路由；真正执行前还要经过工具网关的权限检查。
            if requested_route in {"chat", "travel_plan"}:
                decision = DecisionResult(requested_route, 1.0, provider="explicit")
            else:
                decision = await self.decision.decide(event.text)
            if decision.needs_clarification:
                return HarnessResponse(event.event_id, "needs_input", decision.route,
                    "请补充缺少的任务信息，例如要使用的素材、地点或日期。",
                    {"missing_inputs": decision.missing_inputs}, provider=decision.provider)
            self.state.set(event.event_id, "planning")
            payload = dict(event.payload)
            payload.setdefault("text", event.text)
            payload.setdefault("question", event.text)
            if decision.route == "chat":
                # 普通聊天直接走对话模型，不创建无意义的后台任务。
                if self.chat_handler is None:
                    return HarnessResponse(event.event_id, "needs_input", "chat",
                        "当前文字陪伴服务尚未配置。", provider=decision.provider)
                if event.chat_history is None:
                    turns = self.sessions.get(event.account_id, event.session_id)
                else:
                    turns = [*event.chat_history, {"role": "user", "text": event.text}]
                reply = await self.chat_handler(event.text, turns)
                return HarnessResponse(event.event_id, "completed", "chat", reply,
                    {"speech": {"event": "speech.speak", "text": reply}},
                    {"event": "expression.play", "emotion": "smile", "intensity": 0.5,
                     "duration": 2, "animation_id": None}, decision.provider)
            self.state.set(event.event_id, "executing")
            if decision.route == "compound":
                state, data = await self.orchestrator.dispatch(decision.route, payload, context, decision)
            else:
                state, data = await self.orchestrator.dispatch(decision.route, payload, context)
            expression = {"event": "expression.play", "emotion": (
                          data.get("message", "smile") if decision.route == "expression"
                          else "smile" if state == "completed" else "idle"),
                          "intensity": 0.5, "duration": 2, "animation_id": None}
            return HarnessResponse(event.event_id, state, decision.route,
                data.get("message", "任务已提交" if state == "completed" else "需要补充信息"),
                data, expression, decision.provider)

        cost = RunCost()
        meter = run_cost.set(cost)
        scope = self.journal.calls.scope(event.event_id, "request") if self.journal else nullcontext()
        with scope:
            task = asyncio.create_task(process())
        self.running[event.event_id] = task
        try:
            response = await asyncio.wait_for(task, self.timeout_seconds)
            self.state.set(event.event_id, response.state)
            if use_server_history:
                self.sessions.append(event.account_id, event.session_id, "assistant", response.message)
            await self.events.publish(response.state, {"event_id": event.event_id, "route": response.route})
            return response
        except asyncio.CancelledError:
            self.state.set(event.event_id, "cancelled")
            raise
        except Exception as exc:
            # 后台失败只返回稳定提示；具体异常留给服务端日志排查。
            self.state.set(event.event_id, "failed")
            return HarnessResponse(event.event_id, "failed", "unknown", self.recovery.message(exc))
        finally:
            run_cost.reset(meter)
            if self.journal is not None:
                trace_id = hashlib.sha256(event.event_id.encode("utf-8")).hexdigest()
                self.journal.trace(trace_id, decision.route if decision else "unknown",
                    decision.provider if decision else "none", decision.error if decision else None, 0,
                    int((time.monotonic() - started) * 1000), cost.estimate,
                    self.state.states.get(event.event_id, "failed"))
            self.running.pop(event.event_id, None)

    def cancel(self, event_id: str) -> bool:
        """只取消仍在运行的事件，不重复操作已结束的任务。"""
        task = self.running.get(event_id)
        if task and not task.done():
            task.cancel()
            return True
        return False
