"""账号隔离的自主定时 Agent 任务调度器（借鉴企业级 ScheduledTask 设计）。"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from typing import Any
from uuid import uuid4

from miaoban.infra.store import Store

SCHEDULE_KINDS = {"daily", "weekly", "once"}
ACTION_KINDS = {"video_digest_summary", "todo_briefing", "harness_prompt"}
LOCAL_TZ = datetime.now().astimezone().tzinfo or timezone(timedelta(hours=8))


def _now_local() -> datetime:
    return datetime.now(LOCAL_TZ)


def compute_next_run(
    schedule_kind: str,
    *,
    time_hhmm: str = "22:00",
    weekdays: list[int] | None = None,
    run_at: str | None = None,
    reference: datetime | None = None,
) -> str | None:
    """计算下一次触发时间（本地时区 ISO-8601 字符串）。"""
    now = reference or _now_local()
    if schedule_kind == "once":
        if not run_at:
            raise ValueError("单次定时任务必须指定执行时间")
        target = datetime.fromisoformat(run_at)
        if target.tzinfo is None:
            target = target.replace(tzinfo=LOCAL_TZ)
        if target <= now:
            return None
        return target.isoformat()

    parts = time_hhmm.strip().split(":")
    if len(parts) != 2:
        raise ValueError("时间格式必须为 HH:MM")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("小时或分钟超出范围")

    if schedule_kind == "daily":
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate.isoformat()

    if schedule_kind == "weekly":
        days = sorted({int(d) for d in (weekdays or []) if 1 <= int(d) <= 7})
        if not days:
            raise ValueError("每周定时任务至少选择一天（1=周一 … 7=周日）")
        for offset in range(0, 8):
            day = now + timedelta(days=offset)
            if day.isoweekday() not in days:
                continue
            candidate = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if candidate > now:
                return candidate.isoformat()
        return None

    raise ValueError(f"不支持的定时类型: {schedule_kind}")


class ScheduledTaskStore:
    """将定时 Agent 任务与每次执行历史持久化到每账号独立的 miaoban.db。"""

    def __init__(self, store: Store):
        self.store = store
        with self.store._db() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS scheduled_tasks(
                  id TEXT PRIMARY KEY,
                  name TEXT NOT NULL,
                  action_kind TEXT NOT NULL,
                  prompt TEXT NOT NULL DEFAULT '',
                  schedule_kind TEXT NOT NULL,
                  time_hhmm TEXT NOT NULL DEFAULT '22:00',
                  weekdays TEXT NOT NULL DEFAULT '[]',
                  run_at TEXT,
                  enabled INTEGER NOT NULL DEFAULT 1,
                  next_run_at TEXT,
                  last_run_at TEXT,
                  last_status TEXT,
                  last_summary TEXT,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_scheduled_tasks_next
                  ON scheduled_tasks(enabled, next_run_at);
                CREATE TABLE IF NOT EXISTS scheduled_executions(
                  id TEXT PRIMARY KEY,
                  task_id TEXT NOT NULL,
                  trigger_source TEXT NOT NULL,
                  status TEXT NOT NULL,
                  summary TEXT NOT NULL DEFAULT '',
                  job_id TEXT,
                  error TEXT,
                  started_at TEXT NOT NULL,
                  finished_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_scheduled_exec_task
                  ON scheduled_executions(task_id, started_at DESC);
                """
            )

    @staticmethod
    def _row_to_dict(row) -> dict[str, Any]:
        item = dict(row)
        item["enabled"] = bool(item["enabled"])
        try:
            item["weekdays"] = json.loads(item.get("weekdays") or "[]")
        except ValueError:
            item["weekdays"] = []
        return item

    def list_tasks(self) -> list[dict[str, Any]]:
        with self.store._db() as db:
            rows = db.execute(
                "SELECT * FROM scheduled_tasks ORDER BY enabled DESC, updated_at DESC"
            ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self.store._db() as db:
            row = db.execute(
                "SELECT * FROM scheduled_tasks WHERE id=?", (task_id,)
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def create_task(
        self,
        *,
        name: str,
        action_kind: str,
        schedule_kind: str,
        prompt: str = "",
        time_hhmm: str = "22:00",
        weekdays: list[int] | None = None,
        run_at: str | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        clean_name = name.strip()[:80]
        if not clean_name:
            raise ValueError("任务名称不能为空")
        if action_kind not in ACTION_KINDS:
            raise ValueError("不支持的定时动作类型")
        if schedule_kind not in SCHEDULE_KINDS:
            raise ValueError("不支持的定时周期类型")
        clean_prompt = prompt.strip()[:1000]
        if action_kind == "harness_prompt" and not clean_prompt:
            raise ValueError("自定义 Agent 任务请填写执行指令")
        clean_weekdays = sorted({int(d) for d in (weekdays or []) if 1 <= int(d) <= 7})
        next_run = (
            compute_next_run(
                schedule_kind,
                time_hhmm=time_hhmm,
                weekdays=clean_weekdays,
                run_at=run_at,
            )
            if enabled
            else None
        )
        now_iso = _now_local().isoformat()
        task_id = str(uuid4())
        with self.store._db() as db:
            db.execute(
                """
                INSERT INTO scheduled_tasks(
                  id, name, action_kind, prompt, schedule_kind, time_hhmm, weekdays,
                  run_at, enabled, next_run_at, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    task_id,
                    clean_name,
                    action_kind,
                    clean_prompt,
                    schedule_kind,
                    time_hhmm,
                    json.dumps(clean_weekdays),
                    run_at,
                    1 if enabled else 0,
                    next_run,
                    now_iso,
                    now_iso,
                ),
            )
        return self.get_task(task_id)  # type: ignore[return-value]

    def update_task(self, task_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        current = self.get_task(task_id)
        if current is None:
            raise KeyError(task_id)
        name = str(patch.get("name", current["name"])).strip()[:80]
        if not name:
            raise ValueError("任务名称不能为空")
        action_kind = str(patch.get("action_kind", current["action_kind"]))
        if action_kind not in ACTION_KINDS:
            raise ValueError("不支持的定时动作类型")
        schedule_kind = str(patch.get("schedule_kind", current["schedule_kind"]))
        if schedule_kind not in SCHEDULE_KINDS:
            raise ValueError("不支持的定时周期类型")
        prompt = str(patch.get("prompt", current["prompt"])).strip()[:1000]
        if action_kind == "harness_prompt" and not prompt:
            raise ValueError("自定义 Agent 任务请填写执行指令")
        time_hhmm = str(patch.get("time_hhmm", current["time_hhmm"]))
        weekdays = patch.get("weekdays", current["weekdays"])
        clean_weekdays = sorted({int(d) for d in (weekdays or []) if 1 <= int(d) <= 7})
        run_at = patch.get("run_at", current["run_at"])
        enabled = bool(patch.get("enabled", current["enabled"]))
        next_run = (
            compute_next_run(
                schedule_kind,
                time_hhmm=time_hhmm,
                weekdays=clean_weekdays,
                run_at=run_at,
            )
            if enabled
            else None
        )
        now_iso = _now_local().isoformat()
        with self.store._db() as db:
            db.execute(
                """
                UPDATE scheduled_tasks
                SET name=?, action_kind=?, prompt=?, schedule_kind=?, time_hhmm=?,
                    weekdays=?, run_at=?, enabled=?, next_run_at=?, updated_at=?
                WHERE id=?
                """,
                (
                    name,
                    action_kind,
                    prompt,
                    schedule_kind,
                    time_hhmm,
                    json.dumps(clean_weekdays),
                    run_at,
                    1 if enabled else 0,
                    next_run,
                    now_iso,
                    task_id,
                ),
            )
        return self.get_task(task_id)  # type: ignore[return-value]

    def delete_task(self, task_id: str) -> bool:
        with self.store._db() as db:
            cur = db.execute("DELETE FROM scheduled_tasks WHERE id=?", (task_id,))
            db.execute("DELETE FROM scheduled_executions WHERE task_id=?", (task_id,))
        return cur.rowcount > 0

    def due_tasks(self, reference: datetime | None = None) -> list[dict[str, Any]]:
        now_iso = (reference or _now_local()).isoformat()
        with self.store._db() as db:
            rows = db.execute(
                """
                SELECT * FROM scheduled_tasks
                WHERE enabled=1 AND next_run_at IS NOT NULL AND next_run_at <= ?
                ORDER BY next_run_at ASC
                """,
                (now_iso,),
            ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def record_execution(
        self,
        task: dict[str, Any],
        *,
        trigger_source: str,
        status: str,
        summary: str,
        started_at: str,
        finished_at: str,
        job_id: str | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        exec_id = str(uuid4())
        enabled = task["enabled"]
        if task["schedule_kind"] == "once" and trigger_source == "schedule":
            enabled = False
            next_run = None
        elif enabled:
            next_run = compute_next_run(
                task["schedule_kind"],
                time_hhmm=task["time_hhmm"],
                weekdays=task["weekdays"],
                run_at=task["run_at"],
            )
        else:
            next_run = None
        with self.store._db() as db:
            db.execute(
                """
                INSERT INTO scheduled_executions(
                  id, task_id, trigger_source, status, summary, job_id, error, started_at, finished_at
                ) VALUES (?,?,?,?,?,?,?,?,?)
                """,
                (
                    exec_id,
                    task["id"],
                    trigger_source,
                    status,
                    summary[:1000],
                    job_id,
                    error[:400] if error else None,
                    started_at,
                    finished_at,
                ),
            )
            db.execute(
                """
                UPDATE scheduled_tasks
                SET enabled=?, next_run_at=?, last_run_at=?, last_status=?, last_summary=?, updated_at=?
                WHERE id=?
                """,
                (
                    1 if enabled else 0,
                    next_run,
                    finished_at,
                    status,
                    summary[:500],
                    finished_at,
                    task["id"],
                ),
            )
        return {
            "id": exec_id,
            "task_id": task["id"],
            "trigger_source": trigger_source,
            "status": status,
            "summary": summary[:1000],
            "job_id": job_id,
            "error": error[:400] if error else None,
            "started_at": started_at,
            "finished_at": finished_at,
        }

    def executions(self, task_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self.store._db() as db:
            rows = db.execute(
                """
                SELECT * FROM scheduled_executions
                WHERE task_id=? ORDER BY started_at DESC LIMIT ?
                """,
                (task_id, max(1, min(limit, 50))),
            ).fetchall()
        return [dict(row) for row in rows]


async def execute_scheduled_task(
    runtime,
    task: dict[str, Any],
    *,
    trigger_source: str = "schedule",
) -> dict[str, Any]:
    """以当前账号上下文执行单个定时 Agent 任务并记录执行历史。"""
    from miaoban.runtime.lifecycle import HarnessEvent
    from miaoban.tools.gateway import ToolContext

    started_at = _now_local().isoformat()
    job_id: str | None = None
    try:
        kind = task["action_kind"]
        if kind == "video_digest_summary":
            items = runtime.videos.list_digests(limit=10)
            if not items:
                summary = "今天还没有新增的视频整理记录。"
            else:
                lines = [
                    f"- [{item.get('platform', '视频')}] {item.get('title') or item.get('summary', '')[:40]}"
                    for item in items[:5]
                ]
                summary = f"已汇总最近 {len(items)} 条视频档案：\n" + "\n".join(lines)
            runtime.store.add_memory(
                f"sched-{uuid4().hex[:12]}",
                "scheduled_briefing",
                f"【定时视频日报】{summary}",
                task["id"],
                started_at,
            )
        elif kind == "todo_briefing":
            todos = runtime.store.suggestions()
            pending = [t for t in todos if not t.get("confirmed")]
            if not pending:
                summary = "目前没有待确认的新待办事项，一切安排得井井有条。"
            else:
                titles = [str(t.get("data", {}).get("title") or "未命名待办") for t in pending[:6]]
                summary = f"你有 {len(pending)} 条待确认待办：" + "；".join(titles)
            runtime.store.add_memory(
                f"sched-{uuid4().hex[:12]}",
                "scheduled_briefing",
                f"【定时待办早报】{summary}",
                task["id"],
                started_at,
            )
        else:
            event = HarnessEvent(
                account_id=runtime.username,
                session_id=f"scheduled-{task['id'][:8]}",
                text=task["prompt"],
                payload={"scheduled_task_id": task["id"]},
            )
            resp = await runtime.harness.handle(
                event, ToolContext(runtime.username, event.session_id)
            )
            summary = resp.message or "定时 Agent 指令已执行。"
            if isinstance(resp.result, dict) and resp.result.get("job_id"):
                job_id = str(resp.result["job_id"])
            if resp.state == "failed":
                raise RuntimeError(summary)

        finished_at = _now_local().isoformat()
        return runtime.scheduled_tasks.record_execution(
            task,
            trigger_source=trigger_source,
            status="succeeded",
            summary=summary,
            started_at=started_at,
            finished_at=finished_at,
            job_id=job_id,
        )
    except Exception as exc:
        finished_at = _now_local().isoformat()
        return runtime.scheduled_tasks.record_execution(
            task,
            trigger_source=trigger_source,
            status="failed",
            summary=f"执行失败：{exc}",
            started_at=started_at,
            finished_at=finished_at,
            job_id=job_id,
            error=str(exc),
        )


async def run_scheduler_loop(registry, interval_seconds: float = 30.0) -> None:
    """后台轻量化定时巡检协程：周期扫描所有活跃账号的到期任务。"""
    while True:
        try:
            for runtime in list(registry.items.values()):
                for task in runtime.scheduled_tasks.due_tasks():
                    await execute_scheduled_task(runtime, task, trigger_source="schedule")
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        await asyncio.sleep(interval_seconds)
