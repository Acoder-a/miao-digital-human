import json
from typing import Any
from uuid import uuid4

from miaoban.agents.manager import BaseAgent
from miaoban.agents.recording import _sentences
from miaoban.models import ModelError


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


class TaskAgent(BaseAgent):
    """只保存待办建议，提醒创建由用户另行确认。"""
    agent_id = "task"
    capabilities = ("extract_tasks",)
    prompt_file = "task.md"

    async def execute(self, action, payload, context):
        if action != "extract":
            raise ValueError("不支持的任务动作")
        if context.settings.local_text_only or payload.get("grounded") is True:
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
