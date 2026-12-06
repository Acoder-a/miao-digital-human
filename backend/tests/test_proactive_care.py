import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from miaoban.realtime.companion import CompanionStore
from miaoban.context.memory import CHINA_TIME
from miaoban.realtime.personality import PERSONALITIES
from miaoban.realtime.proactive import proactive_check
from miaoban.infra.store import Store


@pytest.fixture
def account(tmp_path):
    return Store(tmp_path / "data.db"), CompanionStore(tmp_path / "companion.db")


def plans(*items):
    return SimpleNamespace(history=lambda: list(items))


def check(*args, **kwargs):
    return asyncio.run(proactive_check(*args, **kwargs))


def test_proactive_returns_nothing_without_valid_sources(account):
    store, companion = account
    now = datetime(2026, 12, 3, 8, tzinfo=CHINA_TIME)
    store.save_suggestion("draft", None, {"due_at": "2026-12-04"})
    store.save_suggestion("bad-date", None, {"due_at": "tomorrow"})
    store.confirm_suggestion("bad-date")
    store.save_suggestion("old", None, {"due_at": "2026-12-01"})
    store.confirm_suggestion("old")
    store.save_report("unverified", "medical", "record-id", {
        "transcript": "如果病情加重，2026-12-04复诊。", "follow_up": ["2026-12-04复诊"],
    })
    store.save_report("cancelled", "medical", "record-id", {
        "transcript": "2026-12-04复诊。请取消这次复诊。",
    })
    travel = plans({"id": "failed", "state": "failed", "request": {"start_date": "2026-12-04"}},
                   {"id": "late", "state": "completed", "request": {"start_date": "2026-12-06"}})
    assert check(store, companion, travel, now=now) == {"should_notify": False}


def test_proactive_travel_variants_are_short_and_linked(account):
    store, companion = account
    now = datetime(2026, 12, 3, 8, tzinfo=CHINA_TIME)
    travel = plans({"id": "source-id", "state": "completed",
                    "requirements": {"start_date": "2026-12-04", "destination": "隐私目的地"}})
    messages = set()
    for tone in PERSONALITIES:
        companion.set_personality(tone)
        result = check(store, companion, travel, now=now)
        assert result["should_notify"]
        assert result["source_type"] == "travel_plan"
        assert result["source_id"] == "source-id"
        assert result["navigation"] == {"path": "/travel/plan/source-id", "source_id": "source-id"}
        assert len(result["message"]) <= 50
        assert "隐私目的地" not in result["message"]
        messages.add(result["message"])
    assert len(messages) == 6


def test_proactive_deadlines_use_original_report_then_confirmed_task(account):
    store, companion = account
    now = datetime(2026, 12, 3, 8, tzinfo=CHINA_TIME)
    store.save_report("record", "medical", "recording", {
        "transcript": "经确认，2026年12月4日复诊。", "summary": "隐私医疗资料",
    })
    store.save_suggestion("confirmed", None, {"due_at": "2026-12-03T12:00:00+08:00"})
    store.confirm_suggestion("confirmed")
    task = check(store, companion, None, now=now)
    assert (task["source_type"], task["source_id"]) == ("task", "confirmed")
    report = check(store, companion, None, now=now + timedelta(hours=5))
    assert (report["source_type"], report["source_id"]) == ("medical_report", "record")
    assert "隐私医疗资料" not in report["message"]


def test_proactive_calls_use_only_recent_strong_user_statement(account):
    store, companion = account
    call = companion.start_call("profile")["id"]
    weak = companion.save_turn(call, "我有点难过。", "我现在特别难过。", None)
    now = datetime.fromisoformat(weak["created_at"]) + timedelta(seconds=1)
    assert check(store, companion, None, now=now) == {"should_notify": False}
    strong = companion.save_turn(call, "我今天真的很难过。", "我在听。", None)
    now = datetime.fromisoformat(strong["created_at"]) + timedelta(seconds=1)
    result = check(store, companion, None, now=now)
    assert result["source_type"] == "call" and result["source_id"] == call
    assert strong["user_text"] not in result["message"]
    assert check(store, companion, None, now=now + timedelta(hours=25)) == {
        "should_notify": False,
    }
    companion.save_turn(call, "我现在好多了。", "那就好。", None)
    assert check(store, companion, None, now=now) == {"should_notify": False}
