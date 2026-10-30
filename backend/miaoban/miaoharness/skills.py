"""原生技能注册表；实际业务仍复用现有 Agent 与任务调度器。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Literal

from pydantic import BaseModel, Field


class ReminderInput(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class SearchInput(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    category: str | None = None


class ReportInput(BaseModel):
    recording_id: str | None = None
    kind: str = "meeting"


class ComicInput(BaseModel):
    media_ids: list[str] = Field(default_factory=list, max_length=9)
    style: str = "清新日漫"


class PhotoSearchInput(BaseModel):
    query: str = Field(default="", max_length=200)


class ExpressionInput(BaseModel):
    text: str = ""
    emotion: Literal["smile", "happy", "sad", "angry", "surprised", "sleepy"] = "smile"


class SkillOutput(BaseModel):
    message: str
    job_id: str | None = None
    items: list[dict[str, Any]] = Field(default_factory=list)


@dataclass
class NativeSkill:
    """声明技能的输入输出结构、权限和执行函数。"""
    id: str
    name: str
    description: str
    version: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    permissions: frozenset[str]
    execute: Callable[[BaseModel, Any], Awaitable[BaseModel]]
    enabled: bool = True


class SkillRegistry:
    """拒绝重复 ID，并在执行前后分别校验输入和输出。"""
    def __init__(self):
        self._items: dict[str, NativeSkill] = {}

    def register(self, skill: NativeSkill) -> None:
        if skill.id in self._items:
            raise ValueError(f"重复技能 ID: {skill.id}")
        self._items[skill.id] = skill

    def set_enabled(self, skill_id: str, enabled: bool) -> None:
        self.get(skill_id).enabled = enabled

    def get(self, skill_id: str) -> NativeSkill:
        if skill_id not in self._items:
            raise KeyError(skill_id)
        return self._items[skill_id]

    def catalogue(self) -> list[dict]:
        return [{"id": item.id, "name": item.name, "description": item.description,
                 "version": item.version, "permissions": sorted(item.permissions),
                 "enabled": item.enabled, "input_schema": item.input_schema.model_json_schema(),
                 "output_schema": item.output_schema.model_json_schema()}
                for item in self._items.values()]

    async def execute(self, skill_id: str, arguments: dict, context) -> dict:
        skill = self.get(skill_id)
        if not skill.enabled:
            raise ValueError("技能已停用")
        parsed = skill.input_schema.model_validate(arguments)
        output = await skill.execute(parsed, context)
        return skill.output_schema.model_validate(output).model_dump()


def build_native_skills(planner, scheduler, store, max_steps: int = 32) -> SkillRegistry:
    """将成熟的报告、漫画、待办和记忆能力包装为受限技能。"""
    registry = SkillRegistry()

    def submit(kind: str, payload: dict):
        # 步骤数在入队前检查，避免异常计划占用后台执行资源。
        plan = planner.plan(kind, payload)
        if not 1 <= len(plan.steps) <= max_steps:
            raise ValueError("任务步骤超过 Harness 上限")
        return scheduler.submit(kind, plan)

    async def reminder(data, context):
        # 待办抽取只生成建议；创建提醒仍需走任务确认接口。
        job = submit("extract", {"text": data.text})
        return SkillOutput(message="待办提取已提交；创建提醒前需要你确认。", job_id=job.id)

    async def memory(data, context):
        job = submit("memory", data.model_dump())
        return SkillOutput(message="记忆检索已提交", job_id=job.id)

    async def meeting(data, context):
        if not data.recording_id:
            return SkillOutput(message="请先选择已上传的录音或视频。")
        job = submit("report", data.model_dump())
        return SkillOutput(message="录音整理已提交", job_id=job.id)

    async def anime(data, context):
        if not data.media_ids:
            return SkillOutput(message="请先选择照片。")
        job = submit("comic", data.model_dump())
        return SkillOutput(message="动漫化任务已提交", job_id=job.id)

    async def photos(data, context):
        items = [{"id": item["id"], "name": item["name"], "created_at": item["created_at"]}
                 for item in store.list_media() if item["kind"] == "photo" and
                 data.query.lower() in item["name"].lower()][:30]
        return SkillOutput(message=f"找到 {len(items)} 张照片", items=items)

    async def emotion(data, context):
        # 情绪技能仅产生展示事件，不赋予模型执行写操作的权限。
        mood = data.emotion
        if mood == "smile":
            if any(word in data.text for word in ("困", "想睡", "晚安")):
                mood = "sleepy"
            elif any(word in data.text for word in ("累", "难过", "伤心", "委屈")):
                mood = "sad"
            elif any(word in data.text for word in ("开心", "高兴", "太好了")):
                mood = "happy"
        return SkillOutput(message=mood)

    for skill_id, name, desc, schema, permissions, func in (
        ("reminder", "提醒与待办", "只提取建议，创建前另行确认", ReminderInput, frozenset({"read"}), reminder),
        ("memory_search", "个人记忆搜索", "复用 SQLite 记忆检索", SearchInput, frozenset({"read"}), memory),
        ("meeting_summary", "录音会议整理", "复用录音转写与报告流水线", ReportInput, frozenset({"read"}), meeting),
        ("anime_image", "图片动漫化", "复用漫画生成流水线", ComicInput, frozenset({"read"}), anime),
        ("photo_search", "照片检索", "检索当前账户的照片元数据", PhotoSearchInput, frozenset({"read"}), photos),
        ("emotion_expression", "情绪表情", "生成表情展示指令", ExpressionInput, frozenset({"read"}), emotion),
    ):
        registry.register(NativeSkill(skill_id, name, desc, "1.0.0", schema,
                                      SkillOutput, permissions, func))
    return registry
