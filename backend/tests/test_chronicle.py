import asyncio
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from docx import Document
from PIL import Image
import pytest

from miaoban.agents import AgentManager, Context
from miaoban.agents.chronicle import ChronicleAgent, ChronicleRequest, chronicle_path, verify_chronicle
from miaoban.agents.planner import TaskPlanner
from miaoban.runtime.scheduler import TaskScheduler
from miaoban.agents.evaluator import RepairableValidationError
from miaoban.runtime.state import JobState
from miaoban.infra.store import Store
from miaoban.agents.travel.service import TravelPlanningSkill


def _context(root, job_id=None, model=None):
    settings = SimpleNamespace(data_dir=root, api_key="test-key" if model else "",
        local_text_only=model is None, flash="test-model")
    return Context(settings, Store(root / "miaoban.db"), model, None, None, None, job_id or str(uuid4()))


def _ref(kind, identifier):
    return {"source_type": kind, "source_id": identifier}


def test_chronicle_document_contains_checked_media_and_sources_without_fabricating(tmp_path):
    context = _context(tmp_path)
    photo = tmp_path / "test-diary-photo.png"
    Image.new("RGB", (30, 60), "purple").save(photo)
    context.store.media("photo-a", "photo", str(photo), "生活照片", "2026-11-24T08:00:00Z")
    context.store.add_memory("memory-a", "note", "雨天看完了纸质书。 token=private-test-token", "note-a",
        "2026-11-25T08:00:00Z")
    context.store.save_report("report-a", "meeting", "recording-a", {"title": "小组会议",
        "transcript": "今天决定检查实物样机。此段不应整段导出。",
        "key_points": ["今天决定检查实物样机", "假造要点"], "summary": "假造总结"})
    travel = TravelPlanningSkill(context.settings, context.store, None, None)
    travel.save({"id": "travel-a", "state": "completed", "requirements": {"destination": "南京",
        "start_date": "2026-11-29"}, "days": [{"date": "2026-11-29", "stops": [{"name": "测试公园"}]}]})
    payload = ChronicleRequest(title="我的生活手账", sources=[_ref("travel", "travel-a"),
        _ref("memory", "memory-a"), _ref("media", "photo-a"), _ref("report", "report-a")]).model_dump()
    agent = ChronicleAgent()

    async def run():
        for action in ("collect_sources", "compose_narrative", "render_chronicle"):
            nonlocal payload
            result = await agent.execute(action, payload, context)
            assert verify_chronicle(action, result, payload, context)["sources"] == 4
            payload = result

    asyncio.run(run())
    raw = chronicle_path(tmp_path, context.job_id).read_bytes()
    document = Document(BytesIO(raw))
    content = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "我的生活手账" in content
    assert "雨天看完了纸质书" in content
    assert "今天决定检查实物样机" in content
    assert "以下地点来自已保存的行程安排" in content
    assert all(term not in content for term in ("假造要点", "假造总结", "此段不应整段导出", "private-test-token"))
    assert len(document.inline_shapes) == 1
    assert payload["size_bytes"] == len(raw)
    assert "path" not in payload
    assert "雨天看完了纸质书" not in repr(payload)


def test_chronicle_rejects_foreign_and_outside_account_assets(tmp_path):
    foreign = _context(tmp_path / "foreign")
    local = _context(tmp_path / "local")
    photo = foreign.settings.data_dir / "foreign-photo.png"
    Image.new("RGB", (20, 20)).save(photo)
    foreign.store.media("foreign-photo", "photo", str(photo), "另一个账户拍摄", "2026-11-24")
    local.store.media("outside-file", "photo", str(photo), "越界文件", "2026-11-24")
    agent = ChronicleAgent()
    for ref in (_ref("media", "foreign-photo"), _ref("media", "outside-file")):
        with pytest.raises(ValueError, match="当前账户"):
            asyncio.run(agent.execute("collect_sources", {"sources": [ref]}, local))
    with pytest.raises(ValueError, match="不存在"):
        chronicle_path(local.settings.data_dir, "../foreign-secret")


def test_chronicle_untrusted_order_gets_safe_bounded_graph_repair(tmp_path):
    model = SimpleNamespace(json=AsyncMock(return_value={"ordered_indices": [True, 0]}))
    context = _context(tmp_path, model=model)
    context.store.add_memory("memory-a", "note", "周末读了两章。", "note-a", "2026-11-24")
    context.store.add_memory("memory-b", "note", "散步时拍了几张照片。", "note-b", "2026-11-25")
    agent = ChronicleAgent()
    manager = AgentManager()
    manager.register(agent)
    scheduler = TaskScheduler(context.store, manager, lambda job_id: Context(
        context.settings, context.store, model, None, None, None, job_id))
    request = ChronicleRequest(title="恢复后的标题", sources=[_ref("memory", "memory-a"),
        _ref("memory", "memory-b")]).model_dump()

    async def run():
        collected = await agent.execute("collect_sources", request, context)
        forged = {**collected, "ordered_sources": [_ref("memory", "invented-id"), _ref("memory", "memory-b")]}
        with pytest.raises(RepairableValidationError):
            verify_chronicle("compose_narrative", forged, collected, context)
        job = scheduler.submit("chronicle", TaskPlanner().plan("chronicle", request))
        await scheduler.running[job.id]
        saved = context.store.job(job.id)
        assert saved.state == JobState.succeeded
        assert saved.steps[1].retry_count == 1
        assert saved.result["title"] == "恢复后的标题"
        assert saved.result["sources"] == request["sources"]

    asyncio.run(run())
    model.json.assert_awaited_once()
    assert "周末读了两章" not in str(model.json.await_args)
