import asyncio
import hashlib
import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable
from uuid import uuid4

from PIL import Image
from pydantic import BaseModel

from .config import Settings
from .comic_art import compose_comic
from .comic_captions import suggest_captions
from .models import AudioInputAdapter, ImageClient, LLMClient, ModelError
from .schemas import AgentMessage
from .store import Store


def _sentences(text: str) -> list[str]:
    """从转写原文切句；后续摘要只使用原文中出现的内容。"""
    strip_chars = " ，,。；;！？!?\n\t"
    return [item.strip(strip_chars) for item in
            re.split(r"(?<=[。！？!?；;])|\n+", text) if item.strip(strip_chars)]


def _local_report(kind: str, transcript: str) -> dict[str, Any]:
    """文本模型不可用时，从完整转写中提取可追溯的要点。"""
    labels = {"meeting": "会议录音", "group": "组会录音", "medical": "就诊录音",
              "class": "课堂录音", "memo": "语音备忘"}
    sentences = _sentences(transcript)
    # 分桶覆盖整段录音，再补充高权重要点，避免长录音只总结开头。
    markers = ("决定", "确定", "结论", "需要", "必须", "安排", "完成", "提交",
               "建议", "注意", "用药", "复查", "复诊", "检查", "时间", "日期")
    count = min(12, len(sentences))
    representative: set[int] = set()
    for bucket in range(count):
        start = bucket * len(sentences) // count
        end = (bucket + 1) * len(sentences) // count
        representative.add(max(range(start, end), key=lambda i: (
            sum(3 for marker in markers if marker in sentences[i])
            + min(len(sentences[i]), 100) / 100,
            -i,
        )))
    ranked = sorted(range(len(sentences)), key=lambda i: (
        -sum(3 for marker in markers if marker in sentences[i]), i))
    selected = set(representative)
    selected.update(ranked[:max(0, 24 - len(selected))])
    points = [sentences[i] for i in sorted(selected)]
    decisions = [item for item in sentences if any(
        marker in item for marker in ("决定", "确定", "结论", "同意", "通过"))][:24]
    actions = [item for item in sentences if any(
        marker in item for marker in ("需要", "要", "记得", "安排", "完成", "提交", "联系"))][:30]
    doctor_instructions = [item for item in sentences if any(
        marker in item for marker in (
            "医生", "建议", "注意", "用药", "服药", "剂量", "忌口", "休息",
            "观察", "如果", "不能", "不要", "少吃", "多喝", "保持",
        ))][:30] if kind == "medical" else []
    follow_up = [item for item in sentences if any(
        marker in item for marker in (
            "检查", "化验", "复查", "复诊", "门诊", "住院", "随访", "再来",
        ))][:24] if kind == "medical" else []
    summary = "；".join(sentences[i] for i in sorted(representative)) if sentences else "未识别到可整理内容"
    uncertainty_markers = ("没有提到", "未提到", "不清楚", "无法确认", "不能确认", "不知道")
    unknowns = [item for item in sentences if any(
        marker in item for marker in uncertainty_markers)][:24]
    def affirmative(items: list[str]) -> list[str]:
        return [item for item in items if not any(
            marker in item for marker in uncertainty_markers)]
    doctor_instructions = affirmative(doctor_instructions)
    follow_up = affirmative(follow_up)
    sections: list[dict[str, Any]] = []
    if points:
        sections.append({"title": "重要内容", "bullets": points})
    if decisions:
        sections.append({"title": "决定与结论", "bullets": decisions})
    if actions:
        sections.append({"title": "待办事项", "bullets": actions})
    if kind == "medical" and doctor_instructions:
        sections.append({"title": "医生嘱托与注意事项", "bullets": doctor_instructions})
    if kind == "medical" and follow_up:
        sections.append({"title": "检查与复诊事项", "bullets": follow_up})
    if unknowns:
        sections.append({"title": "需进一步确认", "bullets": unknowns})
    return {
        "title": labels.get(kind, "录音整理"),
        "summary": summary,
        "key_points": points,
        "decisions": decisions,
        "actions": actions,
        "doctor_instructions": doctor_instructions,
        "follow_up": follow_up,
        "unknowns": unknowns if sentences else ["录音内容无法确认"],
        "evidence": [sentences[i] for i in sorted(representative)],
        "sections": sections,
        "generation_mode": "local_source_grounded",
    }


def _transcript_chunks(transcript: str, limit: int = 16000) -> list[str]:
    """按字符顺序切分原文，限制单次模型输入而不遗漏末尾内容。"""
    return [transcript[i:i + limit] for i in range(0, len(transcript), limit)]


async def _model_report(kind: str, transcript: str, context: "Context", prompt: str) -> dict[str, Any]:
    """逐段生成报告并合并条目；每段只能引用自己的转写内容。"""
    chunks = _transcript_chunks(transcript)
    parts = []
    for index, chunk in enumerate(chunks, 1):
        # 明确告知段号和总长度，让模型按本段篇幅提取要点。
        part_prompt = (
            f"{prompt}\n\n[分段整理指令] 以下是完整录音转写的第 {index} 段，共 {len(chunks)} 段"
            f"（整段转写约 {len(transcript)} 字）。请只依据本段内容整理，提取本段中"
            f"**所有**重要的要点、决定、待办、就诊事项与不确定项；不要只写开头几句，"
            f"也不要编造其他段落。条目数量应与本段篇幅成比例，本段越长条目越多；"
            f"若某字段在本段确实无对应内容则为空数组。"
        )
        parts.append(await context.llm.json(
            context.settings.plus, part_prompt,
            json.dumps({"kind": kind, "part": index, "total_parts": len(chunks),
                        "transcript": chunk}, ensure_ascii=False),
            max_tokens=6144))
    if len(parts) == 1:
        return parts[0]
    merged: dict[str, Any] = {
        "title": parts[0].get("title") or "录音整理报告",
        "summary": "\n".join(
            f"（第{i}段）{str(part.get('summary') or '').strip()}"
            for i, part in enumerate(parts, 1)
            if str(part.get("summary") or "").strip()),
        "generation_mode": "model_chunked",
    }
    seen_sections: set[tuple[str, int]] = set()
    sections: list[dict[str, Any]] = []
    for part in parts:
        for sec in part.get("sections", []):
            if not isinstance(sec, dict):
                continue
            title = str(sec.get("title") or "").strip()
            if not title:
                continue
            bullets = [str(b).strip() for b in sec.get("bullets", []) if str(b).strip()]
            key = (title, len(bullets))
            if key in seen_sections:
                continue
            seen_sections.add(key)
            sections.append({"title": title, "bullets": bullets})
    merged["sections"] = sections
    for field in ("key_points", "decisions", "actions", "doctor_instructions",
                  "follow_up", "unknowns", "evidence"):
        seen: set[str] = set()
        items = []
        for part in parts:
            for value in part.get(field, []):
                if isinstance(value, str) and value.strip() and value.strip() not in seen:
                    seen.add(value.strip())
                    items.append(value.strip())
        merged[field] = items
    return merged


def _local_tasks(text: str) -> list[dict[str, Any]]:
    """离线提取待办候选，最多保留 30 条，仍需用户确认。"""
    markers = ("需要", "要", "记得", "安排", "完成", "提交", "联系")
    seen: set[str] = set()
    tasks = []
    for sentence in _sentences(text):
        if not any(marker in sentence for marker in markers):
            continue
        title = sentence[:200]
        if title in seen:
            continue
        seen.add(title)
        tasks.append({"title": title, "due_at": None, "note": "来自录音原文，请确认"})
        if len(tasks) == 30:
            break
    return tasks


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
        return (Path(__file__).parent / "prompts" / self.prompt_file).read_text(encoding="utf-8")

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


class SupervisorAgent(BaseAgent):
    """监督端只汇总已完成步骤，不直接执行外部工具。"""
    agent_id = "supervisor"
    capabilities = ("route", "plan")
    prompt_file = "supervisor.md"

    async def execute(self, action, payload, context):
        if action != "summarize":
            raise ValueError("不支持的监督动作")
        return {"completed_steps": payload.get("completed_steps", [])}


class MediaAgent(BaseAgent):
    """经授权工具检查用户上传的真实图片。"""
    agent_id = "media"
    capabilities = ("inspect_image", "inspect_media")
    prompt_file = "media.md"

    async def execute(self, action, payload, context):
        if action != "inspect_image":
            raise ValueError("不支持的媒体动作")
        return await context.tools.call(self.agent_id, "inspect_photo",
                                        {"media_id": payload["media_id"]}, context.job_id)


class ComicAgent(BaseAgent):
    """复用图像编辑与拼版流水线，生成物限制在当前存储目录。"""
    agent_id = "comic"
    capabilities = ("image_edit", "collage")
    prompt_file = "comic.md"

    async def execute(self, action, payload, context):
        if action == "edit":
            media = context.store.get_media(payload["media_id"])
            if not media or media["kind"] != "photo":
                raise ValueError("原始照片不存在")
            original = Path(media["path"])
            if not original.resolve().is_relative_to(context.settings.data_dir):
                raise ValueError("媒体路径超出存储目录")
            prompt = self.prompt() + "\n统一画风：" + payload["style"]
            digest = hashlib.sha256(original.read_bytes() + prompt.encode()).hexdigest()[:24]
            output = context.settings.data_dir / "generated" / f"{digest}.png"
            # 同一原图和提示词命中缓存时校验文件，再复用已生成结果。
            if output.exists():
                with Image.open(output) as cached:
                    cached.verify()
                return {"media_id": payload["media_id"], "path": str(output), "bytes": output.stat().st_size, "cached": True}
            result = await context.image.edit(original, prompt, output)
            return {"media_id": payload["media_id"], **result}
        if action == "collage":
            paths = [Path(item["path"]) for item in payload["edits"]]
            if not 1 <= len(paths) <= 9:
                raise ValueError("需要1到9张真实生成图片")
            captions = payload.get("captions")
            if captions is None:
                source_paths = [Path(context.store.get_media(item["media_id"])["path"])
                                for item in payload["edits"]]
                captions = [item["caption"] for item in suggest_captions(source_paths)["suggestions"]]
            output = context.settings.data_dir / "generated" / f"{context.job_id}-collage.jpg"
            return compose_comic(paths, captions, payload.get("layout", "auto"), output,
                                 payload.get("anchors"))
        raise ValueError("不支持的漫画动作")


class RecordingAgent(BaseAgent):
    """先转写真实录音，再生成包含原文及重要内容的报告。"""
    agent_id = "recording"
    capabilities = ("transcribe", "report")
    prompt_file = "recording.md"

    async def execute(self, action, payload, context):
        if action == "transcribe":
            media = context.store.get_media(payload["recording_id"])
            if not media or media["kind"] != "recording":
                raise ValueError("录音不存在")
            return await context.audio.transcribe(Path(media["path"]))
        if action == "report":
            # 无真实转写时拒绝生成，避免模型凭空补出会议或医嘱。
            transcript = payload.get("transcript")
            if not transcript:
                raise ModelError("缺少真实转写，不能生成报告")
            if context.settings.local_text_only:
                data = _local_report(payload["kind"], transcript)
            else:
                try:
                    data = await _model_report(payload["kind"], transcript,
                                               context, self.prompt())
                except ModelError:
                    data = _local_report(payload["kind"], transcript)
            data["recording_id"] = payload["recording_id"]
            data["transcript"] = transcript
            data["segments"] = payload.get("segments", [])
            if payload["kind"] == "medical":
                # 医疗段落缺失时从原文回填，不推断原文没有的医嘱。
                grounded = _local_report("medical", transcript)
                if not data.get("doctor_instructions"):
                    data["doctor_instructions"] = grounded["doctor_instructions"]
                if not data.get("follow_up"):
                    data["follow_up"] = grounded["follow_up"]
            context.store.save_report(context.job_id, payload["kind"], payload["recording_id"], data)
            context.store.add_memory(str(uuid4()), "report",
                f"{data.get('title', '')} {data.get('summary', '')}", context.job_id,
                datetime.now(timezone.utc).isoformat())
            return data
        raise ValueError("不支持的录音动作")


class TaskAgent(BaseAgent):
    """只保存待办建议，提醒创建由用户另行确认。"""
    agent_id = "task"
    capabilities = ("extract_tasks",)
    prompt_file = "task.md"

    async def execute(self, action, payload, context):
        if action != "extract":
            raise ValueError("不支持的任务动作")
        if context.settings.local_text_only:
            result = {"tasks": _local_tasks(payload["text"])}
        else:
            try:
                result = await context.llm.json(
                    context.settings.flash, self.prompt(), payload["text"])
            except ModelError:
                result = {"tasks": _local_tasks(payload["text"])}
        raw = result.get("tasks", [])
        if not isinstance(raw, list):
            raise ModelError("任务结果格式错误")
        tasks = []
        for item in raw[:30]:
            if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not item["title"].strip():
                continue
            task_id = str(uuid4())
            suggestion = {"id": task_id, "title": item["title"].strip()[:200],
                          "due_at": item.get("due_at"), "note": item.get("note", ""),
                          "status": "pending_confirmation", "source_id": payload.get("source_id")}
            context.store.save_suggestion(task_id, payload.get("source_id"), suggestion)
            tasks.append(suggestion)
        return {"tasks": tasks, "requires_confirmation": bool(tasks)}


class MemoryAgent(BaseAgent):
    """基于当前账户检索结果回答，并把来源一起交给客户端。"""
    agent_id = "memory"
    capabilities = ("memory_search",)
    prompt_file = "memory.md"

    async def execute(self, action, payload, context):
        if action != "search":
            raise ValueError("不支持的记忆动作")
        sources = await context.tools.call(self.agent_id, "search_memory",
            {"question": payload["question"], "category": payload.get("category")}, context.job_id)
        if not sources:
            return {"answer": "没有找到相关记录。", "sources": []}
        text = await context.llm.text(context.settings.flash, self.prompt(),
                                      json.dumps({"question": payload["question"], "sources": sources}, ensure_ascii=False))
        return {"answer": text, "sources": [
            {"id": x["id"], "source_id": x["source_id"],
             "category": x["category"], "content": x["content"]} for x in sources]}


class ExpressionAgent(BaseAgent):
    """把任务生命周期事件映射到有限的表情资源。"""
    agent_id = "expression"
    capabilities = ("expression",)
    prompt_file = "expression.md"
    events = {"idle": "smile", "thinking": "ponder", "listening": "leisure",
              "success": "laugh", "failure": "question", "comfort": "peaceful"}

    async def execute(self, action, payload, context):
        if action != "event":
            raise ValueError("不支持的表情动作")
        event = payload["event"]
        return {"expression_id": self.events.get(event, "smile"),
                "duration_ms": 4000 if event != "idle" else 0}


def build_manager() -> AgentManager:
    """集中注册全部原生 Agent，供规划器与调度器按 ID 查找。"""
    manager = AgentManager()
    for agent in (SupervisorAgent(), MediaAgent(), ComicAgent(), RecordingAgent(),
                  TaskAgent(), MemoryAgent(), ExpressionAgent()):
        manager.register(agent)
    return manager
