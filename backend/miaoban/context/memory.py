"""每账户会话、基于真实来源的时序事实及可选的本地向量检索。"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from miaoban.infra.store import Store


log = logging.getLogger(__name__)
CHINA_TIME = timezone(timedelta(hours=8))


def parse_timestamp(value: str | datetime | None) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=CHINA_TIME)


@lru_cache(maxsize=2)
def _local_model(path: str):
    if not path or not Path(path).is_absolute() or not Path(path).is_dir():
        return None
    try:
        # Neither model downloads nor arbitrary remote model code are enabled.
        import sqlite_vec  # noqa: F401
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(
            path, device="cpu", local_files_only=True, trust_remote_code=False)
        fingerprint = hashlib.sha256(str(Path(path).resolve()).encode()).hexdigest()
        return model, fingerprint
    except Exception:
        # Optional extension, runtime or weights may be absent. Log no paths or data.
        log.warning("本地记忆向量模块不可用，使用词法检索")
        return None


def _embedding(text: str) -> tuple[list[float] | None, str]:
    bundle = _local_model(os.environ.get("MIAOBAN_MEMORY_EMBEDDING_MODEL", ""))
    if bundle is not None:
        model, fingerprint = bundle
        try:
            return model.encode(text, normalize_embeddings=True).tolist(), fingerprint
        except Exception:
            log.warning("本地记忆向量生成失败，使用词法检索")
    return None, ""


@dataclass(frozen=True)
class Fact:
    entity: str
    attribute: str
    value: str
    category: str
    source_id: str
    observed: datetime
    observation_id: str = ""

    def save(self, store: Store, *, verify_report: bool = False,
             embedding: tuple[list[float] | None, str] | None = None) -> bool:
        identity = "\0".join((self.source_id, self.observation_id,
                              self.entity, self.attribute, self.value))
        fact_id = "fact-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()
        vector, model = embedding or _embedding(self.content)
        return store.add_memory_fact(
            fact_id, entity=self.entity, attribute=self.attribute, value=self.value,
            category=self.category, source_id=self.source_id, valid_from=self.observed,
            vector=vector, vector_model=model, verify_report=verify_report,
        )

    @property
    def content(self) -> str:
        return f"{self.entity}的{self.attribute}：{self.value}"


_DATE = re.compile(
    r"(?<!\d)(?P<year>20\d{2})(?:[-/.]|年)(?P<month>\d{1,2})"
    r"(?:[-/.]|月)(?P<day>\d{1,2})(?:日|号)?(?!\d)"
)
_CLAUSE = re.compile(r"[。！？；!?;\n]+")
_UNCERTAIN = re.compile(
    r"如果|万一|假如|假设|比如|例如|有可能|可能|大概|建议考虑|先考虑|不确定|不能确认|"
    r"未确认|未定|暂定|取消|没有安排|还没安排|不用|不需要|不必|不要|改期|待定|必要时|"
    r"问一下|是否|什么时候|哪天|不清楚|记不清"
)
_FOLLOW_UP = re.compile(r"复诊|复查|随访")
_DEADLINE = re.compile(r"截止|最后期限|提交期限|交付期限")


def _source_dates(text: str, context: re.Pattern[str]) -> list[date]:
    values: dict[date, None] = {}
    for clause in _CLAUSE.split(text[:80_000]):
        if not context.search(clause) or _UNCERTAIN.search(clause):
            continue
        for match in _DATE.finditer(clause):
            # A nearby keyword is necessary. A distant date may belong to another event.
            neighborhood = clause[max(0, match.start() - 14):match.end() + 14]
            if not context.search(neighborhood):
                continue
            try:
                values[date(int(match["year"]), int(match["month"]), int(match["day"]))] = None
            except ValueError:
                continue
    return list(values)


def medical_follow_up_dates(transcript: str) -> list[date]:
    """只识别带完整日期的明确复诊/复查记录，不推断医疗建议。"""
    for clause in _CLAUSE.split(transcript[:80_000]):
        if _FOLLOW_UP.search(clause) and re.search(r"取消|改期|不需要|不必|不用", clause):
            # A later cancellation can invalidate an earlier date in the same recording.
            return []
    return _source_dates(transcript, _FOLLOW_UP)


def _extract_report(store: Store, report_id: str) -> int:
    report = store.report(report_id)
    if not report:
        return 0
    transcript = report["data"].get("transcript")
    if not isinstance(transcript, str) or not transcript:
        return 0
    recording = store.get_media(report["recording_id"])
    job = store.job(report_id)
    observed = (
        parse_timestamp(recording.get("created_at") if recording else None)
        or parse_timestamp(job.created_at if job else None)
        or datetime.now(timezone.utc)
    )
    if report["kind"] == "medical":
        # Independent appointments may coexist, so each exact dated source has its own key.
        attribute = "复诊或复查日期"
        dates = medical_follow_up_dates(transcript)
    else:
        attribute = "截止日期"
        dates = _source_dates(transcript, _DEADLINE)
    return sum(
        Fact(f"报告事项 {report_id[:8]}-{index}", attribute, value.isoformat(),
             "report", report_id, observed).save(store, verify_report=True)
        for index, value in enumerate(dates[:10], start=1)
    )


_CALL_FACTS = (
    ("居住城市", re.compile(r"^我(?:现在|目前|已经)?(?:住在|居住在|搬到了?|搬去了?)"
                           r"\s*(?P<value>[\u4e00-\u9fff]{2,12}|[A-Za-z][A-Za-z .-]{1,40})$")),
    ("日常饮品偏好", re.compile(r"^我(?:现在|目前|平时)?(?:最)?(?:喜欢喝|爱喝|常喝|改喝)"
                               r"\s*(?P<value>[\u4e00-\u9fff]{1,12}|[A-Za-z][A-Za-z .-]{1,30})$")),
    ("日常食物偏好", re.compile(r"^我(?:现在|目前|平时)?(?:最)?(?:喜欢吃|爱吃|常吃|改吃)"
                               r"\s*(?P<value>[\u4e00-\u9fff]{1,12}|[A-Za-z][A-Za-z .-]{1,30})$")),
)
_UNSAFE_VALUES = re.compile(
    r"密码|令牌|密钥|验证码|手机号|账号|怀疑|假装|可能|以前|以前的|"
    r"其实|但是|不过|也许|吧$|吗$|搬走|想去|不再|已不|假扮"
)


def _extract_call(store: Store, companion, call_id: str) -> int:
    call = companion.call(call_id)
    if not call or not call.get("ended_at"):
        return 0
    facts = []
    for turn in companion.turns(call_id)[-200:]:
        source = turn.get("user_text")
        observed = parse_timestamp(turn.get("created_at"))
        if not isinstance(source, str) or observed is None:
            continue
        for clause in _CLAUSE.split(source[:2000]):
            if _UNCERTAIN.search(clause) or _UNSAFE_VALUES.search(clause):
                continue
            for part in re.split(r"[，,]", clause):
                for attribute, rule in _CALL_FACTS:
                    match = rule.fullmatch(part.strip().rstrip("."))
                    if match:
                        facts.append(Fact("用户", attribute, match["value"].strip(),
                                          "call", call_id, observed, str(turn["id"])))
    if not facts:
        return 0
    prepared = [(fact, _embedding(fact.content)) for fact in facts[-32:]]
    # Only lock during the final write. A profile deleted while extraction was running
    # must not regain derived facts after its source is removed.
    with companion._db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM calls WHERE id=? AND ended_at IS NOT NULL",
                          (call_id,)).fetchone():
            return 0
        return sum(fact.save(store, embedding=vector) for fact, vector in prepared)


async def extract_report_facts(store: Store, report_id: str) -> int:
    try:
        return await asyncio.to_thread(_extract_report, store, report_id)
    except sqlite3.Error:
        log.warning("报告事实暂未建立索引")
        return 0


async def extract_call_facts(store: Store, companion, call_id: str) -> int:
    try:
        return await asyncio.to_thread(_extract_call, store, companion, call_id)
    except sqlite3.Error:
        log.warning("通话事实暂未建立索引")
        return 0


def profile_call_ids(companion, profile_id: str) -> list[str]:
    with companion._db() as db:
        return [row["id"] for row in db.execute("SELECT id FROM calls WHERE profile_id=?",
                                                (profile_id,))]


_ATTRIBUTE_ALIASES = {
    "居住城市": ("住哪", "住在", "搬到", "居住"),
    "日常饮品偏好": ("喜欢喝", "爱喝", "喝什么"),
    "日常食物偏好": ("喜欢吃", "爱吃", "吃什么"),
}


def search_memory(store: Store, query: str, category: str | None = None, *,
                  as_of: datetime | None = None) -> list[dict]:
    candidates = [attribute for attribute, aliases in _ATTRIBUTE_ALIASES.items()
                  if any(alias in query for alias in aliases)]
    lexical_query = " ".join((*candidates, query))
    vector, model = _embedding(query[:240])
    facts = store.search_memory_facts(
        lexical_query, category, as_of=as_of, query_vector=vector, vector_model=model)
    if facts or as_of is not None:
        return [{**row, "content": f"{row['entity']}的{row['attribute']}：{row['value']}"}
                for row in facts]
    historical = store.search_memory_facts(lexical_query, category, include_superseded=True)
    hidden_sources = {row["source_id"] for row in historical if row["superseded_by"]}
    return [row for row in store.search(query, category) if row["source_id"] not in hidden_sources]


@dataclass
class SessionMemory:
    sessions: object
    account_id: str

    def get(self, session_id: str) -> list[dict]:
        return self.sessions.get(self.account_id, session_id)


@dataclass
class LongTermMemory:
    store: Store

    def retrieve(self, query: str, category: str | None = None, *,
                 as_of: datetime | None = None) -> list[dict]:
        return search_memory(self.store, query, category, as_of=as_of)


@dataclass
class EpisodicMemory:
    store: Store

    def recent(self, limit: int = 30) -> list[dict]:
        return [{"id": row["id"], "kind": row["kind"], "name": row["name"],
                 "created_at": row["created_at"]} for row in self.store.list_media()[:limit]]


@dataclass
class MemoryEngine:
    store: Store
    sessions: object
    account_id: str

    def session(self, session_id: str) -> list[dict]:
        return SessionMemory(self.sessions, self.account_id).get(session_id)

    def retrieve(self, query: str, category: str | None = None, *,
                 as_of: datetime | None = None) -> list[dict]:
        return LongTermMemory(self.store).retrieve(query, category, as_of=as_of)

    def episodes(self, limit: int = 30) -> list[dict]:
        return EpisodicMemory(self.store).recent(limit)
