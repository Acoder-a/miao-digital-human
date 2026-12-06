import asyncio
import math
import sqlite3
import struct
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from miaoban.realtime.companion import CompanionStore
from miaoban.context.history import PersistentSessionManager
from miaoban.context.memory import (
    extract_call_facts, extract_report_facts,
    profile_call_ids, search_memory,
)
from miaoban.infra.store import Store


def test_persistent_session_is_bounded_and_account_scoped(tmp_path):
    path = tmp_path / "one" / "data.db"
    manager = PersistentSessionManager(Store(path), "one", max_turns=2)
    for role, text in [("user", "secret"), ("assistant", "reply"), ("user", "new")]:
        manager.append("one", "chat-id", role, text)
    reader = PersistentSessionManager(Store(path), "one", max_turns=2)
    assert [item["text"] for item in reader.get("one", "chat-id")] == ["reply", "new"]
    assert reader.get("one", "other-chat") == []
    with pytest.raises(PermissionError):
        reader.get("two", "chat-id")
    second = PersistentSessionManager(Store(tmp_path / "two" / "data.db"), "two")
    assert second.get("two", "chat-id") == []


def test_temporal_intervals_support_late_sources_and_source_deletion(tmp_path):
    store = Store(tmp_path / "data.db")
    start = datetime.now(timezone.utc) - timedelta(days=10)
    for key, city, offset in [("b", "杭州", 2), ("a", "北京", 0), ("c", "苏州", 4)]:
        assert store.add_memory_fact(key, entity="用户", attribute="居住城市", value=city,
                                     category="call", source_id=f"source-{key}",
                                     valid_from=start + timedelta(days=offset))
    new = search_memory(store, "我住在哪里")
    assert [row["value"] for row in new] == ["苏州"]
    historical = search_memory(store, "居住城市", as_of=start + timedelta(days=3))
    assert [(row["value"], row["superseded_by"]) for row in historical] == [("杭州", "c")]
    store.delete_fact_sources(["source-c"])
    assert [row["value"] for row in search_memory(store, "居住城市")] == ["杭州"]
    store.clear_data()
    assert store.search_memory_facts("居住城市", include_superseded=True) == []


def test_like_fallback_and_legacy_upsert_remove_old_index_search(tmp_path):
    store = Store(tmp_path / "data.db")
    at = datetime.now(timezone.utc)
    store.add_memory_fact("f", entity="用户", attribute="居住城市", value="西安",
                          category="call", source_id="s", valid_from=at)
    store._fact_fts = False
    assert [row["value"] for row in store.search_memory_facts("西安")] == ["西安"]
    store.add_memory("m", "report", "旧内容金丝雀", "r", at.isoformat())
    store.add_memory("m", "report", "新内容百灵鸟", "r", at.isoformat(), replace_existing=True)
    assert store.search("金丝雀") == []
    assert [row["id"] for row in store.search("百灵鸟")] == ["m"]


def test_vector_rrf_respects_temporal_filter_and_falls_back(tmp_path, monkeypatch):
    store = Store(tmp_path / "data.db")
    at = datetime.now(timezone.utc) - timedelta(days=1)
    for key, attr, value, vec in [
        ("literal", "甜品", "蛋挞", [1.0, 0.0]),
        ("semantic", "小吃", "奶酪", [0.7, 0.7]),
        ("unrelated", "城市", "苏州", [0.0, 1.0]),
    ]:
        store.add_memory_fact(key, entity="用户", attribute=attr, value=value,
                              category="memo", source_id=key, valid_from=at,
                              vector=vec, vector_model="local-v1")
    store.add_memory_fact("expired", entity="用户", attribute="城市", value="北京",
                          category="memo", source_id="old", valid_from=at - timedelta(days=1),
                          vector=[1.0, 0.0], vector_model="local-v1")

    def load(db: sqlite3.Connection):
        def distance(left, right):
            a, b = struct.unpack("<2f", left), struct.unpack("<2f", right)
            return 1 - sum(x * y for x, y in zip(a, b)) / (math.hypot(*a) * math.hypot(*b))
        db.create_function("vec_distance_cosine", 2, distance)

    monkeypatch.setitem(sys.modules, "sqlite_vec", SimpleNamespace(load=load))
    result = store.search_memory_facts("蛋挞", query_vector=[1.0, 0.0], vector_model="local-v1")
    assert [row["id"] for row in result] == ["literal", "semantic", "unrelated"]
    monkeypatch.setitem(sys.modules, "sqlite_vec", None)
    fallback = store.search_memory_facts("蛋挞", query_vector=[1.0, 0.0], vector_model="local-v1")
    assert [row["id"] for row in fallback] == ["literal"]


def test_extract_report_and_ended_call_use_saved_source_evidence(tmp_path):
    store = Store(tmp_path / "data.db")
    companion = CompanionStore(tmp_path / "companion.db")
    store.save_report("medical-id", "medical", "record-id", {
        "transcript": "2026年12月6日复诊。可能2026年12月8日复查。2026年12月9日的天气不错。",
        "summary": "2030年复诊", "doctor_instructions": ["模型输出不得作为来源"],
    })
    assert asyncio.run(extract_report_facts(store, "medical-id")) == 1
    assert asyncio.run(extract_report_facts(store, "medical-id")) == 0
    result = search_memory(store, "复诊", "report")
    assert [(row["source_id"], row["value"]) for row in result] == [("medical-id", "2026-12-06")]
    companion.start_call("irrelevant")
    call_id = companion.start_call("my-profile")["id"]
    companion.save_turn(call_id, "我现在住在杭州。假如我喜欢喝茶。", "我喜欢喝咖啡。", None)
    assert asyncio.run(extract_call_facts(store, companion, call_id)) == 0
    companion.end_call(call_id)
    assert asyncio.run(extract_call_facts(store, companion, call_id)) == 1
    assert asyncio.run(extract_call_facts(store, companion, call_id)) == 0
    assert search_memory(store, "居住城市")[0]["source_id"] == call_id
    assert search_memory(store, "日常饮品偏好") == []
    assert profile_call_ids(companion, "my-profile") == [call_id]
