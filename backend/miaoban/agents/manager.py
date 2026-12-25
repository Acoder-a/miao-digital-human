from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable
from uuid import uuid4

from pydantic import BaseModel

from miaoban.infra.config import Settings
from miaoban.infra.store import Store
from miaoban.models import AudioInputAdapter, ImageClient, LLMClient


class ToolRegistry:
    """检查 Agent 权限与参数结构，并记录每次工具调用结果。"""
    def __init__(self, store: Store | None = None):
        self.store = store
        self._tools: dict[str, tuple[type[BaseModel], Callable[..., Awaitable], set[str], str]] = {}

    def register(self, name: str, schema: type[BaseModel], func: Callable[..., Awaitable], allowed: set[str], description: str):
        if name in self._tools:
            raise ValueError(f"重复工具: {name}")
        self._tools[name] = (schema, func, allowed, description)

    async def call(self, agent_id: str, name: str, args: dict, task_id: str = "manual") -> Any:
        schema, func, allowed, _ = self._tools[name]
        if agent_id not in allowed:
            raise PermissionError(f"{agent_id} 无权调用 {name}")
        checked = schema.model_validate(args)
        try:
            result = await func(**checked.model_dump())
        except Exception:
            if self.store:
                self.store.tool_call(str(uuid4()), task_id, agent_id, name, "failed")
            raise
        if self.store:
            self.store.tool_call(str(uuid4()), task_id, agent_id, name, "succeeded")
        return result


@dataclass
class Context:
    """一个任务步骤可访问的配置、账户存储和模型客户端。"""
    settings: Settings
    store: Store
    llm: LLMClient
    image: ImageClient
    audio: AudioInputAdapter
    tools: ToolRegistry
    job_id: str


class BaseAgent(ABC):
    """业务 Agent 基类：能力和提示词固定，执行入口由子类实现。"""
    agent_id: str
    capabilities: tuple[str, ...]
    prompt_file: str | None = None

    def prompt(self) -> str:
        if self.prompt_file is None:
            return ""
        return (Path(__file__).parents[1] / "prompts" / self.prompt_file).read_text(encoding="utf-8")

    @abstractmethod
    async def execute(self, action: str, payload: dict, context: Context) -> dict: ...


class AgentManager:
    """注册并按 ID 获取已实现的业务 Agent，不接受模型动态创建。"""
    def __init__(self):
        self.agents: dict[str, BaseAgent] = {}

    def register(self, agent: BaseAgent):
        if agent.agent_id in self.agents:
            raise ValueError("重复 Agent")
        self.agents[agent.agent_id] = agent

    def get(self, agent_id: str) -> BaseAgent:
        return self.agents[agent_id]

    def by_capability(self, capability: str) -> BaseAgent:
        return next(a for a in self.agents.values() if capability in a.capabilities)


def build_manager() -> AgentManager:
    """集中注册全部原生 Agent，供规划器与调度器按 ID 查找。"""
    from miaoban.agents.chronicle import ChronicleAgent
    from miaoban.agents.comic import ComicAgent
    from miaoban.agents.expression import ExpressionAgent
    from miaoban.agents.media import MediaAgent
    from miaoban.agents.memory import MemoryAgent
    from miaoban.agents.recording import RecordingAgent
    from miaoban.agents.sandbox import WorkspaceSandboxAgent
    from miaoban.agents.supervisor import SupervisorAgent
    from miaoban.agents.task import TaskAgent

    manager = AgentManager()
    for agent in (SupervisorAgent(), MediaAgent(), ComicAgent(), RecordingAgent(),
                  TaskAgent(), MemoryAgent(), ExpressionAgent(), ChronicleAgent(),
                  WorkspaceSandboxAgent()):
        manager.register(agent)
    return manager
