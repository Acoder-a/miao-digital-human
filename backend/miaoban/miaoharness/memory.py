"""在现有按账户隔离的 SQLite 存储上提供三类记忆视图。"""
from dataclasses import dataclass


@dataclass
class SessionMemory:
    """读取当前账户、当前会话的短期对话轮次。"""
    sessions: object
    account_id: str

    def get(self, session_id: str) -> list[dict]:
        return self.sessions.get(self.account_id, session_id)


@dataclass
class LongTermMemory:
    """按关键词和分类检索已持久化的长期记忆。"""
    store: object

    def retrieve(self, query: str, category: str | None = None) -> list[dict]:
        return self.store.search(query, category)


@dataclass
class EpisodicMemory:
    """从真实媒体记录提取近期经历的索引，不编造事件。"""
    store: object

    def recent(self, limit: int = 30) -> list[dict]:
        return [{"id": row["id"], "kind": row["kind"], "name": row["name"],
                 "created_at": row["created_at"]} for row in self.store.list_media()[:limit]]


@dataclass
class MemoryEngine:
    """为上层 Agent 提供统一记忆入口，复用当前账户的 Store。"""
    store: object
    sessions: object
    account_id: str

    def session(self, session_id: str) -> list[dict]:
        return SessionMemory(self.sessions, self.account_id).get(session_id)

    def retrieve(self, query: str, category: str | None = None) -> list[dict]:
        return LongTermMemory(self.store).retrieve(query, category)

    def episodes(self, limit: int = 30) -> list[dict]:
        return EpisodicMemory(self.store).recent(limit)
