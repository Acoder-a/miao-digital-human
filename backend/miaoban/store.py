import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .schemas import AgentMessage, Job


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self._db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, kind TEXT NOT NULL,
              state TEXT NOT NULL, data TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, task_id TEXT NOT NULL,
              data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS media(id TEXT PRIMARY KEY, kind TEXT NOT NULL,
              path TEXT NOT NULL, name TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS memories(id TEXT PRIMARY KEY, category TEXT NOT NULL,
              content TEXT NOT NULL, source_id TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_memories_time_category ON memories(created_at, category);
            CREATE INDEX IF NOT EXISTS idx_media_created ON media(created_at);
            CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
              content, content='memories', content_rowid='rowid', tokenize='trigram');
            CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, kind TEXT NOT NULL,
              recording_id TEXT NOT NULL, data TEXT NOT NULL, edited_at TEXT);
            CREATE TABLE IF NOT EXISTS suggestions(id TEXT PRIMARY KEY, source_id TEXT,
              data TEXT NOT NULL, confirmed INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS usage(id TEXT PRIMARY KEY, model TEXT NOT NULL,
              input_tokens INTEGER, output_tokens INTEGER, estimated_cny REAL,
              elapsed_ms INTEGER NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tool_calls(id TEXT PRIMARY KEY, task_id TEXT NOT NULL,
              agent_id TEXT NOT NULL, tool_name TEXT NOT NULL, status TEXT NOT NULL,
              created_at TEXT NOT NULL);
            """)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def save_job(self, job: Job):
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?,?,?)", (
                job.id, job.kind, job.state, job.model_dump_json(), job.updated_at.isoformat()))

    def job(self, job_id: str) -> Job | None:
        with self._db() as db:
            row = db.execute("SELECT data FROM jobs WHERE id=?", (job_id,)).fetchone()
        return Job.model_validate_json(row[0]) if row else None

    def jobs(self) -> list[Job]:
        with self._db() as db:
            rows = db.execute("SELECT data FROM jobs ORDER BY updated_at DESC LIMIT 100").fetchall()
        return [Job.model_validate_json(r[0]) for r in rows]

    def message(self, item: AgentMessage):
        with self._db() as db:
            db.execute("INSERT INTO messages VALUES(?,?,?)", (
                item.message_id, item.task_id, item.model_dump_json()))

    def media(self, media_id: str, kind: str, path: str, name: str, created_at: str):
        with self._db() as db:
            db.execute("INSERT INTO media VALUES(?,?,?,?,?)", (media_id, kind, path, name, created_at))

    def get_media(self, media_id: str) -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone()
        return dict(row) if row else None

    def list_media(self) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT id, kind, path, name, created_at FROM media "
                "ORDER BY created_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def add_memory(self, memory_id: str, category: str, content: str,
                   source_id: str, created_at: str):
        with self._db() as db:
            db.execute("INSERT INTO memories VALUES(?,?,?,?,?)", (
                memory_id, category, content, source_id, created_at))
            rowid = db.execute("SELECT rowid FROM memories WHERE id=?", (memory_id,)).fetchone()[0]
            db.execute("INSERT INTO memory_fts(rowid,content) VALUES(?,?)", (rowid, content))

    def search(self, query: str, category: str | None = None) -> list[dict[str, Any]]:
        # 先做原文匹配，未命中再用 FTS5 字符三元组检索不同说法。
        with self._db() as db:
            if category:
                rows = db.execute("SELECT * FROM memories WHERE category=? AND content LIKE ? ESCAPE '\\' ORDER BY created_at DESC LIMIT 30", (category, f"%{self._escape(query)}%")).fetchall()
            else:
                rows = db.execute("SELECT * FROM memories WHERE content LIKE ? ESCAPE '\\' ORDER BY created_at DESC LIMIT 30", (f"%{self._escape(query)}%",)).fetchall()
            if not rows:
                terms = set()
                for segment in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]+", query):
                    if segment.isascii():
                        terms.add(segment)
                    elif len(segment) >= 3:
                        terms.update(segment[i:i+3] for i in range(len(segment)-2))
                    elif segment:
                        terms.add(segment)
                # FTS 三元组不覆盖短词，短词改用 LIKE 兜底。
                match = " OR ".join('"' + t + '"' for t in sorted(terms) if len(t) >= 3)
                if match:
                    rows = db.execute("SELECT m.* FROM memory_fts f JOIN memories m ON m.rowid=f.rowid WHERE memory_fts MATCH ? AND (? IS NULL OR m.category=?) ORDER BY bm25(memory_fts) LIMIT 30", (match, category, category)).fetchall()
                if not rows:
                    for term in sorted(terms, key=len, reverse=True)[:6]:
                        if len(term) < 2:
                            continue
                        rows = db.execute("SELECT * FROM memories WHERE content LIKE ? ESCAPE '\\' AND (? IS NULL OR category=?) ORDER BY created_at DESC LIMIT 30", (f"%{self._escape(term)}%", category, category)).fetchall()
                        if rows:
                            break
        return [dict(row) for row in rows]

    @staticmethod
    def _escape(query: str) -> str:
        return query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    def save_report(self, report_id: str, kind: str, recording_id: str, data: dict):
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO reports(id,kind,recording_id,data) VALUES(?,?,?,?)", (
                report_id, kind, recording_id, json.dumps(data, ensure_ascii=False)))

    def report(self, report_id: str) -> dict | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["data"] = json.loads(result["data"])
        return result

    def reports(self, kind: str | None = None) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM reports WHERE (? IS NULL OR kind=?) ORDER BY rowid DESC LIMIT 100", (kind, kind)).fetchall()
        return [{**dict(row), "data": json.loads(row["data"])} for row in rows]

    def save_suggestion(self, task_id: str, source_id: str | None, data: dict):
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO suggestions(id,source_id,data) VALUES(?,?,?)", (
                task_id, source_id, json.dumps(data, ensure_ascii=False)))

    def suggestion(self, task_id: str) -> dict | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM suggestions WHERE id=?", (task_id,)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["data"] = json.loads(result["data"])
        return result

    def confirm_suggestion(self, task_id: str):
        with self._db() as db:
            db.execute("UPDATE suggestions SET confirmed=1 WHERE id=?", (task_id,))

    def suggestions(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM suggestions ORDER BY rowid DESC").fetchall()
        return [{**dict(r), "data": json.loads(r["data"])} for r in rows]

    def usage(self, usage_id: str, model: str, input_tokens: int | None,
              output_tokens: int | None, estimated_cny: float | None,
              elapsed_ms: int, created_at: str):
        with self._db() as db:
            db.execute("INSERT INTO usage VALUES(?,?,?,?,?,?,?)", (
                usage_id, model, input_tokens, output_tokens, estimated_cny, elapsed_ms, created_at))

    def usage_summary(self) -> dict:
        with self._db() as db:
            row = db.execute("SELECT COUNT(*) calls, COALESCE(SUM(input_tokens),0) input_tokens, COALESCE(SUM(output_tokens),0) output_tokens, SUM(estimated_cny) estimated_cny FROM usage").fetchone()
        return dict(row)

    def tool_call(self, call_id: str, task_id: str, agent_id: str, name: str, status: str):
        with self._db() as db:
            db.execute("INSERT INTO tool_calls VALUES(?,?,?,?,?,?)", (
                call_id, task_id, agent_id, name, status,
                __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()))

    def clear_data(self):
        with self._db() as db:
            db.execute("INSERT INTO memory_fts(memory_fts) VALUES('delete-all')")
            for table in ("memories", "media", "reports", "suggestions", "jobs",
                          "messages", "usage", "tool_calls"):
                db.execute(f"DELETE FROM {table}")
