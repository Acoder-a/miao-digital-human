"""Build an account-owned life journal from explicitly selected, verified sources."""
from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated, Literal
from uuid import UUID
from zipfile import is_zipfile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm
from PIL import Image, ImageOps
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from miaoban.agents import BaseAgent, Context
from miaoban.agents.report_docx import _body_paragraph, _heading, _set_run_font
from miaoban.models import ModelError

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LABELS = {"media": "生活影像", "report": "录音报告", "memory": "个人记忆", "travel": "旅行计划"}
TOKEN = re.compile(r"(?i)((?:api[_ -]?key|token|secret|baidu[_-]?ak|ak)\s*[:=]\s*)[^\s&，。；]+"
                   r"|\bBearer\s+[A-Za-z0-9._~+/-]+|\bsk-[A-Za-z0-9_-]{8,}")


class ChronicleSourceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_type: Literal["media", "report", "memory", "travel"]
    source_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")]


class ChronicleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] = "生活手账"
    sources: list[ChronicleSourceRef] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def unique_sources(self):
        if len({_identity(ref) for ref in self.sources}) != len(self.sources):
            raise ValueError("同一资料只需选择一次")
        return self


class ChronicleNarrative(ChronicleRequest):
    ordered_sources: list[ChronicleSourceRef] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def use_only_selected_sources(self):
        if sorted(map(_identity, self.ordered_sources)) != sorted(map(_identity, self.sources)):
            raise ValueError("手账内容必须和已选择的资料一一对应")
        return self


class ChronicleDocument(ChronicleRequest):
    filename: Literal["miaoban-chronicle.docx"] = "miaoban-chronicle.docx"
    media_type: Literal["application/vnd.openxmlformats-officedocument.wordprocessingml.document"] = DOCX_TYPE
    size_bytes: int = Field(gt=0)


def _identity(ref: ChronicleSourceRef) -> tuple[str, str]:
    return ref.source_type, ref.source_id


def _safe_text(value, limit: int = 180) -> str:
    if not isinstance(value, str):
        return ""
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]+", " ", value)
    return TOKEN.sub("[凭据已隐藏]", " ".join(text.split()))[:limit]


def _record_date(value) -> str:
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10]).isoformat()
        except ValueError:
            pass
    return ""


def _parse(model, payload):
    try:
        return model.model_validate(payload)
    except ValidationError:
        raise ValueError("手账资料格式无效") from None


def chronicle_path(account_dir: Path, job_id: str) -> Path:
    # The request never supplies a local path, basename or extension.
    try:
        identifier = str(UUID(job_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("手账任务不存在") from None
    if identifier != job_id:
        raise ValueError("手账任务不存在")
    root = account_dir.resolve()
    folder = root / "chronicles"
    path = folder / f"{identifier}.docx"
    if not folder.resolve().is_relative_to(root) or path.is_symlink():
        raise ValueError("手账目录无效")
    return path


def _source_record(ref: ChronicleSourceRef, context: Context):
    store = context.store
    if ref.source_type == "media":
        row = store.get_media(ref.source_id)
        if row and row["kind"] in {"photo", "video", "audio", "recording"}:
            path = Path(row["path"]).resolve()
            if path.is_relative_to(context.settings.data_dir.resolve()) and path.is_file():
                return row
    elif ref.source_type == "report":
        if row := store.report(ref.source_id):
            return row
    elif ref.source_type == "memory":
        with store._db() as db:
            row = db.execute("SELECT * FROM memories WHERE id=?", (ref.source_id,)).fetchone()
            if row:
                return dict(row)
    elif ref.source_type == "travel":
        with store._db() as db:
            try:
                row = db.execute("SELECT data FROM travel_plans WHERE id=?", (ref.source_id,)).fetchone()
            except sqlite3.OperationalError as exc:
                if "no such table: travel_plans" not in str(exc):
                    raise
                row = None
        if row and (plan := json.loads(row["data"])).get("state") == "completed":
            return plan
    raise ValueError("有已选资料不存在、不属于当前账户或尚未完成")


def _source_date(ref: ChronicleSourceRef, record: dict, context: Context) -> str:
    if ref.source_type == "report":
        if media := context.store.get_media(record["recording_id"]):
            return _record_date(media["created_at"])
    if ref.source_type == "travel":
        return _record_date(record["requirements"].get("start_date"))
    return _record_date(record.get("created_at"))


def _refs(sources):
    return [ref.model_dump(mode="json") for ref in sources]


def grounded_narrative(sources):
    """Safe repair fallback. Keep each supplied reference once, in its verified input order."""
    request = _parse(ChronicleRequest, {"sources": sources})
    refs = _refs(request.sources)
    # The workflow retains a checked title from its original source node.
    return {"title": request.title, "sources": refs, "ordered_sources": refs}


class ChronicleAgent(BaseAgent):
    agent_id = "chronicle"
    capabilities = ("chronicle", "collect_sources", "compose_narrative", "render_chronicle")
    prompt_file = "chronicle.md"

    async def execute(self, action: str, payload: dict, context: Context) -> dict:
        if action == "collect_sources":
            request = _parse(ChronicleRequest, payload)
            for ref in request.sources:
                _source_record(ref, context)
            return {"title": _safe_text(request.title, 80) or "生活手账", "sources": _refs(request.sources)}
        if action == "compose_narrative":
            return await self._compose(payload, context)
        if action == "render_chronicle":
            return await self._render(payload, context)
        raise ValueError("未知手账步骤")

    async def _compose(self, payload, context):
        from miaoban.agents.evaluator import RepairableValidationError

        request = _parse(ChronicleRequest, payload)
        items = [
            {"index": i, "source_type": ref.source_type,
             "date": _source_date(ref, _source_record(ref, context), context)}
            for i, ref in enumerate(request.sources)
        ]
        order = sorted(range(len(items)), key=lambda index: (items[index]["date"] or "9999-99-99", index))
        if len(items) > 1 and context.settings.api_key and not context.settings.local_text_only:
            try:
                proposal = await context.llm.json(context.settings.flash, self.prompt(),
                    json.dumps({"sources": items}, ensure_ascii=False), max_tokens=160)
            except ModelError:
                proposal = {"ordered_indices": order}
            supplied = proposal.get("ordered_indices") if isinstance(proposal, dict) else None
            if (not isinstance(proposal, dict) or proposal.keys() != {"ordered_indices"}
                    or not isinstance(supplied, list) or len(supplied) != len(items)
                    or any(type(i) is not int for i in supplied) or sorted(supplied) != list(range(len(items)))):
                raise RepairableValidationError("chronicle_source_order")
            order = supplied
        return {**request.model_dump(mode="json"), "ordered_sources": _refs(request.sources[i] for i in order)}

    async def _render(self, payload, context):
        narrative = _parse(ChronicleNarrative, payload)
        data = await asyncio.to_thread(_document, narrative, context)
        path = chronicle_path(context.settings.data_dir, context.job_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Recheck the selected records after rendering so deleted inputs cannot be exported.
        for ref in narrative.ordered_sources:
            _source_record(ref, context)
        candidate = None
        try:
            with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as handle:
                candidate = Path(handle.name)
                handle.write(data)
            os.replace(candidate, path)
        finally:
            if candidate is not None:
                candidate.unlink(missing_ok=True)
        return ChronicleDocument(title=narrative.title, sources=narrative.ordered_sources,
            size_bytes=len(data)).model_dump(mode="json")


def _presentation(ref: ChronicleSourceRef, record: dict):
    """Use source metadata or bounded, attributable excerpts to fill the document locally."""
    photo = None
    if ref.source_type == "media":
        title = _safe_text(record.get("name")) or "媒体记录"
        kind = {"photo": "照片", "video": "视频", "audio": "录音", "recording": "录音"}[record["kind"]]
        body = [f"已保存{kind}。"]
        if record["kind"] == "photo":
            photo = Path(record["path"])
    elif ref.source_type == "report":
        data = record["data"]
        if record.get("kind") == "medical":
            return "就诊录音报告", ["已保存就诊录音报告。具体内容请在原报告中查看。"], None
        title = _safe_text(data.get("title")) or "录音报告"
        transcript = data.get("transcript")
        points = data.get("key_points")
        excerpts = [item.strip() for item in points[:12] if isinstance(item, str) and 1 <= len(item) <= 180
                    and isinstance(transcript, str) and item.strip() in transcript] if isinstance(points, list) else []
        body = [f"原文要点：{_safe_text(item)}" for item in dict.fromkeys(excerpts)] or ["已保存整理报告，可查看原记录。"]
        body = body[:3]
    elif ref.source_type == "memory":
        title = "已保存的记忆"
        memory = _safe_text(record.get("content"))
        body = [f"记忆摘录：{memory}"] if memory else ["可查看原记忆。"]
    else:
        requirements = record["requirements"]
        destination = _safe_text(requirements.get("destination"), 80)
        title = f"{destination}旅行计划" if destination else "旅行计划"
        body = ["以下地点来自已保存的行程安排。"]
        for day in record.get("days", [])[:7]:
            names = [_safe_text(stop.get("name"), 60) for stop in day.get("stops", [])[:3]]
            if names := [name for name in names if name]:
                day_date = _record_date(day.get("date")) or "行程记录"
                body.append(f"{day_date}：{'、'.join(names)}")
    return title, body, photo


def _thumbnail(path: Path, account_dir: Path) -> BytesIO | None:
    try:
        path = path.resolve(strict=True)
        if not path.is_relative_to(account_dir.resolve()):
            return None
        with Image.open(path) as source:
            if source.width * source.height > 25_000_000:
                return None
            picture = ImageOps.exif_transpose(source)
            picture.thumbnail((1200, 800))
            # Create a fresh image to avoid carrying the original EXIF metadata.
            clean = Image.new("RGB", picture.size, "white")
            clean.paste(picture.convert("RGB"))
            stream = BytesIO()
            clean.save(stream, format="JPEG", quality=82)
            stream.seek(0)
            return stream
    except (ValueError, OSError, Image.DecompressionBombError):
        return None


def _document(narrative: ChronicleNarrative, context: Context) -> bytes:
    document = Document()
    document.core_properties.title = narrative.title
    document.core_properties.subject = "生活手账"
    document.core_properties.author = "喵伴 · 随行"
    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_run_font(title.add_run(narrative.title), chinese="黑体", size=22, bold=True)
    _body_paragraph(document, "根据已选择的生活记录整理。", indent=False)
    image_count = 0
    for index, ref in enumerate(narrative.ordered_sources, start=1):
        record = _source_record(ref, context)
        name, body, photo = _presentation(ref, record)
        _heading(document, f"{index}、{name}")
        day = _source_date(ref, record, context)
        source = f"{LABELS[ref.source_type]} · 来源编号 {ref.source_id}"
        _body_paragraph(document, f"{day} · {source}" if day else source, indent=False)
        for line in body:
            _body_paragraph(document, line)
        if photo is not None and image_count < 4:
            thumbnail = _thumbnail(photo, context.settings.data_dir)
            if thumbnail:
                document.add_picture(thumbnail, width=Cm(10))
                image_count += 1
    footer = document.sections[0].footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_run_font(footer.add_run("喵伴 · 随行　生活手账"), size=9)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def verify_chronicle(action, result, inputs, context):
    if action == "collect_sources":
        expected = _parse(ChronicleRequest, inputs)
        collected = _parse(ChronicleRequest, result)
        if (collected.sources != expected.sources
                or collected.title != (_safe_text(expected.title, 80) or "生活手账")):
            raise ValueError("手账资料和已选择内容不一致")
        for ref in collected.sources:
            _source_record(ref, context)
        return {"check": "chronicle_sources", "sources": len(collected.sources)}
    if action == "compose_narrative":
        from miaoban.agents.evaluator import RepairableValidationError

        expected = _parse(ChronicleRequest, inputs)
        try:
            narrative = ChronicleNarrative.model_validate(result)
        except ValidationError:
            raise RepairableValidationError("chronicle_narrative_shape") from None
        if narrative.sources != expected.sources or narrative.title != expected.title:
            raise RepairableValidationError("chronicle_narrative_sources")
        for ref in narrative.ordered_sources:
            _source_record(ref, context)
        return {"check": "chronicle_narrative", "sources": len(narrative.sources)}
    if action == "render_chronicle":
        narrative = _parse(ChronicleNarrative, inputs)
        document = _parse(ChronicleDocument, result)
        if document.sources != narrative.ordered_sources or document.title != narrative.title:
            raise ValueError("手账文件来源校验失败")
        for ref in document.sources:
            _source_record(ref, context)
        path = chronicle_path(context.settings.data_dir, context.job_id)
        if not path.is_file() or path.stat().st_size != document.size_bytes or not is_zipfile(path):
            raise ValueError("手账文件无效")
        return {"check": "chronicle_document", "sources": len(document.sources), "bytes": document.size_bytes}
    raise ValueError("未知手账校验步骤")
