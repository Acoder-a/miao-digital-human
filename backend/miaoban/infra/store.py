import json
import math
import re
import sqlite3
import struct
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from miaoban.runtime.state import AgentMessage, Job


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
            self._setup_memory(db)

    def _setup_memory(self, db: sqlite3.Connection):
        db.executescript("""
        CREATE TABLE IF NOT EXISTS harness_session_turns(
          seq INTEGER PRIMARY KEY AUTOINCREMENT, account_id TEXT NOT NULL,
          session_id TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_harness_session_turns
          ON harness_session_turns(account_id, session_id, seq);
        CREATE TABLE IF NOT EXISTS memory_facts(
          id TEXT PRIMARY KEY, entity TEXT NOT NULL, attribute TEXT NOT NULL,
          value TEXT NOT NULL, category TEXT NOT NULL, source_id TEXT NOT NULL,
          valid_from TEXT NOT NULL, valid_until TEXT, confidence REAL NOT NULL,
          superseded_by TEXT, created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_memory_fact_key
          ON memory_facts(entity, attribute, valid_from, created_at);
        CREATE INDEX IF NOT EXISTS idx_memory_fact_source ON memory_facts(source_id);
        CREATE TABLE IF NOT EXISTS memory_fact_embeddings(
          fact_id TEXT PRIMARY KEY, model TEXT NOT NULL, dimensions INTEGER NOT NULL,
          embedding BLOB NOT NULL);
        """)
        self._memory_fts = self._create_fts(db, "memory_fts", """
            CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
              content, content='memories', content_rowid='rowid', tokenize='trigram');
        """)
        self._fact_fts = self._create_fts(db, "memory_facts_fts", """
            CREATE VIRTUAL TABLE IF NOT EXISTS memory_facts_fts USING fts5(
              entity, attribute, value, content='memory_facts',
              content_rowid='rowid', tokenize='trigram');
        """)
        if self._fact_fts:
            db.executescript("""
            CREATE TRIGGER IF NOT EXISTS memory_fact_index_insert
            AFTER INSERT ON memory_facts BEGIN
              INSERT INTO memory_facts_fts(rowid, entity, attribute, value)
              VALUES(new.rowid, new.entity, new.attribute, new.value);
            END;
            CREATE TRIGGER IF NOT EXISTS memory_fact_index_delete
            AFTER DELETE ON memory_facts BEGIN
              INSERT INTO memory_facts_fts(memory_facts_fts, rowid, entity, attribute, value)
              VALUES('delete', old.rowid, old.entity, old.attribute, old.value);
            END;
            """)

    @staticmethod
    def _create_fts(db: sqlite3.Connection, name: str, sql: str) -> bool:
        existed = db.execute(
            "SELECT 1 FROM sqlite_master WHERE name=?", (name,)
        ).fetchone()
        try:
            db.execute(sql)
            # Rebuild from the canonical content table when creating an index.
            if not existed:
                db.execute(f"INSERT INTO {name}({name}) VALUES('rebuild')")
        except sqlite3.OperationalError as exc:
            if "no such module:" not in str(exc) and "no such tokenizer:" not in str(exc):
                raise
            return False
        return True

    def append_session_turn(self, account_id: str, session_id: str, role: str,
                            text: str, *, limit: int = 12):
        if not account_id or not session_id or role not in {"user", "assistant"}:
            raise ValueError("会话标识或角色不合法")
        with self._db() as db:
            db.execute("INSERT INTO harness_session_turns(account_id,session_id,role,text,at) "
                       "VALUES(?,?,?,?,?)", (account_id, session_id, role, text[:2000],
                                                self._timestamp()))
            db.execute("""DELETE FROM harness_session_turns
                          WHERE account_id=? AND session_id=? AND seq NOT IN (
                            SELECT seq FROM harness_session_turns
                            WHERE account_id=? AND session_id=? ORDER BY seq DESC LIMIT ?)""",
                       (account_id, session_id, account_id, session_id, max(1, limit)))

    def session_turns(self, account_id: str, session_id: str, *, limit: int = 12) -> list[dict]:
        with self._db() as db:
            rows = db.execute("""SELECT role,text,at FROM harness_session_turns
                                 WHERE account_id=? AND session_id=? ORDER BY seq DESC LIMIT ?""",
                              (account_id, session_id, max(1, limit))).fetchall()
        return [dict(row) for row in reversed(rows)]

    @staticmethod
    def _timestamp(value: datetime | None = None) -> str:
        value = value or datetime.now(timezone.utc)
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat(timespec="microseconds")

    @staticmethod
    def _vector_blob(vector: Sequence[float] | None) -> bytes | None:
        if vector is None or not 1 <= len(vector) <= 4096:
            return None
        values = tuple(map(float, vector))
        if not all(math.isfinite(item) and abs(item) <= 3e38 for item in values):
            return None
        if not any(values):
            return None
        return struct.pack(f"<{len(values)}f", *values)

    @staticmethod
    def _refresh_fact_intervals(db: sqlite3.Connection, entity: str, attribute: str):
        rows = db.execute(
            """SELECT id,valid_from FROM memory_facts WHERE entity=? AND attribute=?
               ORDER BY valid_from,created_at,id""", (entity, attribute)
        ).fetchall()
        successors = [*rows[1:], None]
        db.executemany(
            "UPDATE memory_facts SET valid_until=?,superseded_by=? WHERE id=?",
            [(after["valid_from"] if after else None, after["id"] if after else None, row["id"])
             for row, after in zip(rows, successors)],
        )

    def add_memory_fact(self, fact_id: str, *, entity: str, attribute: str, value: str,
                        category: str, source_id: str, valid_from: datetime,
                        confidence: float = 1.0, vector: Sequence[float] | None = None,
                        vector_model: str = "", verify_report: bool = False) -> bool:
        if not all((fact_id, entity, attribute, value, category, source_id)):
            raise ValueError("结构化记忆必须包含来源和事实")
        if not 0 <= confidence <= 1:
            raise ValueError("结构化记忆的置信度无效")
        blob = self._vector_blob(vector) if vector_model else None
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if verify_report and not db.execute(
                "SELECT 1 FROM reports WHERE id=?", (source_id,)
            ).fetchone():
                return False
            result = db.execute("""INSERT INTO memory_facts
                (id,entity,attribute,value,category,source_id,valid_from,confidence,created_at)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING""",
                (fact_id, entity, attribute, value, category, source_id,
                 self._timestamp(valid_from), confidence, self._timestamp()))
            inserted = bool(result.rowcount)
            if inserted:
                self._refresh_fact_intervals(db, entity, attribute)
            if blob is not None and (inserted or db.execute(
                "SELECT 1 FROM memory_facts WHERE id=? AND source_id=?", (fact_id, source_id)
            ).fetchone()):
                db.execute(
                    "INSERT OR REPLACE INTO memory_fact_embeddings VALUES(?,?,?,?)",
                    (fact_id, vector_model, len(blob) // 4, blob),
                )
        return inserted

    def delete_fact_sources(self, source_ids: Sequence[str]):
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            keys = set()
            for source_id in set(source_ids):
                keys.update((r["entity"], r["attribute"]) for r in db.execute(
                    "SELECT entity,attribute FROM memory_facts WHERE source_id=?", (source_id,)))
                db.execute("""DELETE FROM memory_fact_embeddings WHERE fact_id IN
                              (SELECT id FROM memory_facts WHERE source_id=?)""", (source_id,))
                db.execute("DELETE FROM memory_facts WHERE source_id=?", (source_id,))
            for entity, attribute in keys:
                self._refresh_fact_intervals(db, entity, attribute)

    def search_memory_facts(self, query: str, category: str | None = None, *,
                            as_of: datetime | None = None, include_superseded: bool = False,
                            query_vector: Sequence[float] | None = None,
                            vector_model: str = "", limit: int = 30) -> list[dict]:
        query = query.strip()[:240]
        if not query:
            return []
        category_filter = "(? IS NULL OR f.category=?)"
        args: list[Any] = [category, category]
        if not include_superseded:
            at = self._timestamp(as_of)
            category_filter += " AND f.valid_from<=? AND (f.valid_until IS NULL OR f.valid_until>?)"
            args += [at, at]
        limit = min(max(limit, 1), 100)
        terms = self._search_terms(query)
        with self._db() as db:
            text_rows = []
            match = " OR ".join(f'"{term}"' for term in terms if len(term) >= 3)
            if match and self._fact_fts:
                text_rows = db.execute(f"""
                    SELECT f.* FROM memory_facts_fts JOIN memory_facts f
                    ON f.rowid=memory_facts_fts.rowid
                    WHERE memory_facts_fts MATCH ? AND {category_filter}
                    ORDER BY bm25(memory_facts_fts),f.valid_from DESC LIMIT ?
                    """, (match, *args, limit)).fetchall()
            if not text_rows:
                # LIKE also covers short Chinese queries and SQLite builds without trigram.
                text_terms = [query, *terms, *re.findall(r"[一-鿿]{2}", query)][:24]
                predicates = " OR ".join(
                    "(f.entity||' '||f.attribute||' '||f.value) LIKE ? ESCAPE '\\'"
                    for _ in text_terms)
                text_rows = db.execute(f"""
                    SELECT f.* FROM memory_facts f WHERE {category_filter} AND ({predicates})
                    ORDER BY f.valid_from DESC LIMIT ?""",
                    (*args, *(f"%{self._escape(t)}%" for t in text_terms), limit)).fetchall()
            vector_rows = self._vector_matches(
                db, query_vector, vector_model, category_filter, args, limit)
        # Reciprocal rank fusion combines rankings without mixing their raw scores.
        ranks: dict[str, float] = {}
        records = {}
        for rows in (text_rows, vector_rows):
            for rank, row in enumerate(rows, start=1):
                records[row["id"]] = dict(row)
                ranks[row["id"]] = ranks.get(row["id"], 0.0) + 1 / (60 + rank)
        return [records[key] for key in sorted(ranks, key=ranks.get, reverse=True)[:limit]]

    def _vector_matches(self, db: sqlite3.Connection, vector: Sequence[float] | None,
                        model: str, filters: str, args: list, limit: int) -> list:
        blob = self._vector_blob(vector) if model else None
        if blob is None:
            return []
        try:
            import sqlite_vec

            db.enable_load_extension(True)
            try:
                sqlite_vec.load(db)
            finally:
                db.enable_load_extension(False)
            return db.execute(f"""
                SELECT f.* FROM memory_fact_embeddings e JOIN memory_facts f ON e.fact_id=f.id
                WHERE e.model=? AND e.dimensions=? AND {filters}
                ORDER BY vec_distance_cosine(e.embedding,?), f.valid_from DESC LIMIT ?
                """, (model, len(blob) // 4, *args, blob, limit)).fetchall()
        except (ImportError, AttributeError, OSError, sqlite3.Error):
            return []

    @staticmethod
    def _search_terms(query: str) -> list[str]:
        terms = dict.fromkeys(
            term for segment in re.findall(r"[\u4e00-\u9fff]+|[A-Za-z0-9]+", query)
            for term in ([segment] if segment.isascii() or len(segment) <= 3 else
                         [segment[i:i + 3] for i in range(len(segment) - 2)])
        )
        return list(terms)[:20]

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
                   source_id: str, created_at: str, *, replace_existing: bool = False):
        with self._db() as db:
            if replace_existing:
                db.execute("BEGIN IMMEDIATE")
                previous = db.execute("SELECT rowid,content FROM memories WHERE id=?",
                                      (memory_id,)).fetchone()
                if previous:
                    if self._memory_fts:
                        db.execute("INSERT INTO memory_fts(memory_fts,rowid,content) "
                                   "VALUES('delete',?,?)", tuple(previous))
                    db.execute("UPDATE memories SET category=?,content=?,source_id=?,created_at=? "
                               "WHERE id=?", (category, content, source_id, created_at, memory_id))
                    if self._memory_fts:
                        db.execute("INSERT INTO memory_fts(rowid,content) VALUES(?,?)",
                                   (previous["rowid"], content))
                    return
            db.execute("INSERT INTO memories VALUES(?,?,?,?,?)", (
                memory_id, category, content, source_id, created_at))
            if self._memory_fts:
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
                if match and self._memory_fts:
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
        from miaoban.runtime.telemetry import run_cost
        if (cost := run_cost.get()) is not None:
            cost.add(estimated_cny)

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
            if self._memory_fts:
                db.execute("INSERT INTO memory_fts(memory_fts) VALUES('delete-all')")
            for table in ("memories", "media", "reports", "suggestions", "jobs",
                          "messages", "usage", "tool_calls", "memory_fact_embeddings",
                          "memory_facts", "harness_session_turns"):
                db.execute(f"DELETE FROM {table}")
