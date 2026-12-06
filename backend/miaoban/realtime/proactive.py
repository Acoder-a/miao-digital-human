"""提供有限、可核实来源的主动关怀建议，读取时不发送通知。"""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from miaoban.context.memory import CHINA_TIME, medical_follow_up_dates, parse_timestamp
from miaoban.realtime.personality import PERSONALITIES
from miaoban.infra.store import Store


_FEELING = re.compile(
    r"^我(?:现在|最近|今天|这几天|心里|真的|实在|觉得|感觉)*"
    r"(?:(?:非常|特别|好|很|太)(?:难过|伤心|委屈|孤独|焦虑|害怕|烦躁)"
    r"|压力(?:很|太|特别)大|快?撑不住|情绪很低落)"
)
_EXCLUDED_FEELING = re.compile(
    r"不再|没那么|不怎么|好些了|好多了|已经好了|之前|小时候|电影|小说|假如|如果|假设|引文"
)
_WINDOW = timedelta(hours=48)
_CALL_WINDOW = timedelta(hours=24)


@dataclass(frozen=True)
class Trigger:
    source_type: str
    source_id: str
    route: str
    at: datetime
    priority: int


@lru_cache(maxsize=1)
def _templates() -> dict:
    content = (Path(__file__).parents[1] / "prompts" / "proactive_care.md").read_text(
        encoding="utf-8")
    _, tail = content.split("```json", maxsplit=1)
    body, _ = tail.split("```", maxsplit=1)
    return json.loads(body)


def _in_window(value: object, now: datetime) -> datetime | None:
    at = parse_timestamp(value)
    if at is None:
        return None
    if isinstance(value, str) and len(value) == 10:
        # A day without a time is still relevant on that local calendar day.
        if at.astimezone(CHINA_TIME).date() == now.astimezone(CHINA_TIME).date():
            at = now
    return at if now <= at <= now + _WINDOW else None


def _travel_triggers(travel, now: datetime) -> list[Trigger]:
    if travel is None:
        return []
    result = []
    for plan in travel.history():
        plan_id = plan.get("id")
        if not isinstance(plan_id, str) or not plan_id or plan.get("state") != "completed":
            continue
        requirements = plan.get("requirements") or {}
        requested = plan.get("request") or {}
        if not isinstance(requirements, dict) or not isinstance(requested, dict):
            continue
        at = _in_window(requirements.get("start_date") or requested.get("start_date"), now)
        if at:
            result.append(Trigger("travel_plan", plan_id, f"/travel/plan/{quote(plan_id, safe='')}", at, 2))
    return result


def _deadline_triggers(store: Store, now: datetime) -> list[Trigger]:
    result = []
    for task in store.suggestions():
        data = task.get("data")
        if not task.get("confirmed") or not isinstance(data, dict) or data.get("done"):
            continue
        if at := _in_window(data.get("due_at"), now):
            result.append(Trigger("task", task["id"], "/tasks", at, 1))
    for report in store.reports("medical"):
        transcript = report["data"].get("transcript")
        if not isinstance(transcript, str):
            continue
        for day in medical_follow_up_dates(transcript):
            if at := _in_window(day.isoformat(), now):
                result.append(Trigger("medical_report", report["id"], "/reports/medical", at, 0))
    return result


def _call_trigger(companion, now: datetime) -> Trigger | None:
    # Old turns do not persist an affect label. Re-evaluate only explicit firsthand
    # statements from their unchanged user text; never use assistant/vision inference.
    with companion._db() as db:
        rows = db.execute(
            "SELECT t.call_id,t.user_text,t.created_at FROM turns t "
            "JOIN calls c ON c.id=t.call_id WHERE t.created_at>=? "
            "ORDER BY t.created_at DESC LIMIT 128",
            ((now - _CALL_WINDOW).astimezone(timezone.utc).isoformat(),),
        ).fetchall()
    resolved_calls = set()
    for row in rows:
        happened = parse_timestamp(row["created_at"])
        if happened is None or not now - _CALL_WINDOW <= happened <= now:
            continue
        user_text = row["user_text"]
        if re.search(r"^我(?:现在|已经)?(?:好多了|好些了|没事了|缓过来了)", user_text):
            resolved_calls.add(row["call_id"])
            continue
        if row["call_id"] in resolved_calls:
            continue
        if any(
            _FEELING.match(clause.strip()) and not _EXCLUDED_FEELING.search(clause)
            for clause in re.split(r"[。？！；!?;\n]", user_text[:2000])
        ):
            return Trigger("call", row["call_id"], "/companion", happened, 3)
    return None


def _check(store: Store, companion, travel, now: datetime) -> dict:
    imminent = _deadline_triggers(store, now) + _travel_triggers(travel, now)
    # Exact deadlines and travel dates take precedence over a past conversation.
    trigger = min(imminent, key=lambda item: (item.at, item.priority)) if imminent else (
        _call_trigger(companion, now))
    if trigger is None:
        return {"should_notify": False}
    persona = companion.personality()
    if persona not in PERSONALITIES:
        persona = "gentle"
    message = _templates().get(persona, {}).get(trigger.source_type)
    if not isinstance(message, str) or not 1 <= len(message) <= 50:
        return {"should_notify": False}
    return {
        "should_notify": True,
        "message": message,
        "source_type": trigger.source_type,
        "source_id": trigger.source_id,
        "navigation": {"path": trigger.route, "source_id": trigger.source_id},
    }


async def proactive_check(store: Store, companion, travel, *, now: datetime | None = None) -> dict:
    at = (parse_timestamp(now) or datetime.now(CHINA_TIME)).astimezone(CHINA_TIME)
    return await asyncio.to_thread(_check, store, companion, travel, at)
