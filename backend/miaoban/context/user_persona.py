"""越聊越像用户、越来越懂用户的长期风格画像与兴趣记忆引擎。"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_TONE_WORDS = (
    "哈哈", "哈哈哈", "嘿嘿", "确实", "离谱", "绝了", "牛", "挺好", "可以",
    "还行", "emmm", "ok", "OK", "呜呜", "哎呀", "哇", "好耶", "冲", "算了",
    "没事", "懂了", "真的", "感觉", "其实", "就是", "然后", "不过",
)

_TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "AI与编程": ("ai", "gpt", "大模型", "代码", "python", "flutter", "开发", "毕设", "算法", "开源", "github", "agent", "编程"),
    "动漫与二次元": ("动漫", "番剧", "二次元", "漫画", "cos", "手办", "国漫", "日漫", "b站"),
    "游戏电竞": ("游戏", "王者", "原神", "英雄联盟", "steam", "黑神话", "通关", "上分", "电竞"),
    "美食探店": ("美食", "好吃", "做饭", "奶茶", "咖啡", "火锅", "烧烤", "食谱", "探店", "甜品"),
    "旅行摄影": ("旅行", "旅游", "攻略", "拍照", "摄影", "风景", "打卡", "自驾", "机票", "酒店"),
    "数码科技": ("手机", "电脑", "显卡", "耳机", "相机", "评测", "数码", "苹果", "小米", "红米"),
    "影视音乐": ("电影", "电视剧", "综艺", "音乐", "歌单", "吉他", "钢琴", "演唱会", "解说"),
    "运动健身": ("健身", "跑步", "减脂", "增肌", "篮球", "羽毛球", "游泳", "瑜伽", "徒步"),
    "学习效率": ("考研", "论文", "英语", "笔记", "效率", "复习", "面试", "简历", "学习"),
    "萌宠生活": ("猫", "狗", "宠物", "大肥鱼", "鲸鱼", "桌宠", "治愈", "日常"),
}

_FACT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("称呼", re.compile(r"(?:你可以)?(?:叫我|喊我|我是)\s*([^\s，。！？,!.?]{1,10})")),
    ("兴趣爱好", re.compile(r"我(?:平时|最近|特别|超|很)?(?:喜欢|爱看|迷上了|在追)\s*([^，。！？\n]{2,24})")),
    ("近期目标", re.compile(r"我(?:最近|正在|准备|打算|想要)(?:在做|在学|准备|搞)\s*([^，。！？\n]{2,28})")),
    ("雷区偏好", re.compile(r"我(?:最)?(?:讨厌|不喜欢|受不了|不想看)\s*([^，。！？\n]{2,24})")),
)

_SENSITIVE_RE = re.compile(r"密码|验证码|令牌|token|sk-|银行卡|身份证")


class UserPersonaStore:
    """每个账户独立的风格画像、兴趣偏好与事实记忆库。"""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS style_stats (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    turn_count INTEGER NOT NULL DEFAULT 0,
                    total_chars INTEGER NOT NULL DEFAULT 0,
                    exclamation_count INTEGER NOT NULL DEFAULT 0,
                    question_count INTEGER NOT NULL DEFAULT 0,
                    tilde_count INTEGER NOT NULL DEFAULT 0,
                    emoji_count INTEGER NOT NULL DEFAULT 0,
                    tone_words_json TEXT NOT NULL DEFAULT '{}',
                    sample_quotes_json TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL DEFAULT ''
                );
                INSERT OR IGNORE INTO style_stats (id) VALUES (1);

                CREATE TABLE IF NOT EXISTS interests (
                    topic TEXT PRIMARY KEY,
                    weight REAL NOT NULL DEFAULT 1.0,
                    source TEXT NOT NULL DEFAULT 'chat',
                    sample TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS learned_facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL UNIQUE,
                    source TEXT NOT NULL DEFAULT 'chat',
                    created_at TEXT NOT NULL
                );
                """
            )

    @contextmanager
    def _db(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def observe_message(self, text: str, *, source: str = "chat") -> None:
        """从用户每条发言中增量学习表达风格、兴趣话题与个人偏好。"""
        clean = (text or "").strip()
        if not clean or len(clean) < 2 or _SENSITIVE_RE.search(clean):
            return
        now = datetime.now(timezone.utc).isoformat()
        lower = clean.lower()

        with self._db() as db:
            row = db.execute("SELECT * FROM style_stats WHERE id = 1").fetchone()
            tone_counts = Counter(json.loads(row["tone_words_json"] or "{}"))
            for word in _TONE_WORDS:
                if word.lower() in lower:
                    tone_counts[word] += 1

            quotes = list(json.loads(row["sample_quotes_json"] or "[]"))
            if 6 <= len(clean) <= 48 and clean not in quotes:
                quotes.append(clean)
                quotes = quotes[-8:]

            emoji_hits = len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", clean))
            db.execute(
                """
                UPDATE style_stats
                SET turn_count = turn_count + 1,
                    total_chars = total_chars + ?,
                    exclamation_count = exclamation_count + ?,
                    question_count = question_count + ?,
                    tilde_count = tilde_count + ?,
                    emoji_count = emoji_count + ?,
                    tone_words_json = ?,
                    sample_quotes_json = ?,
                    updated_at = ?
                WHERE id = 1
                """,
                (
                    len(clean),
                    clean.count("!") + clean.count("！"),
                    clean.count("?") + clean.count("？"),
                    clean.count("~") + clean.count("～"),
                    emoji_hits,
                    json.dumps(dict(tone_counts.most_common(20)), ensure_ascii=False),
                    json.dumps(quotes, ensure_ascii=False),
                    now,
                ),
            )

            # 话题兴趣权重更新
            for topic, keywords in _TOPIC_KEYWORDS.items():
                if any(kw in lower for kw in keywords):
                    self._bump_interest(db, topic, 1.0, source, clean[:60], now)

            # 显式偏好与事实抽取
            for category, pattern in _FACT_PATTERNS:
                for match in pattern.finditer(clean):
                    val = match.group(1).strip(" ，。！？,.!?~～")
                    if len(val) < 2 or len(val) > 30:
                        continue
                    fact = f"{category}：{val}"
                    db.execute(
                        "INSERT OR IGNORE INTO learned_facts (category, content, source, created_at) VALUES (?, ?, ?, ?)",
                        (category, fact, source, now),
                    )

    def observe_topics(self, topics: list[str], *, weight: float = 1.5, source: str = "video", sample: str = "") -> None:
        """从刷视频或高质量视频整理中沉淀兴趣标签。"""
        now = datetime.now(timezone.utc).isoformat()
        with self._db() as db:
            for raw in topics:
                topic = (raw or "").strip()[:20]
                if topic:
                    self._bump_interest(db, topic, weight, source, sample[:80], now)

    @staticmethod
    def _bump_interest(
        db: sqlite3.Connection, topic: str, delta: float, source: str, sample: str, now: str
    ) -> None:
        db.execute(
            """
            INSERT INTO interests (topic, weight, source, sample, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(topic) DO UPDATE SET
                weight = MIN(weight + excluded.weight, 99.0),
                source = excluded.source,
                sample = CASE WHEN excluded.sample != '' THEN excluded.sample ELSE interests.sample END,
                updated_at = excluded.updated_at
            """,
            (topic, delta, source, sample, now),
        )

    def get_profile(self) -> dict[str, Any]:
        with self._db() as db:
            row = db.execute("SELECT * FROM style_stats WHERE id = 1").fetchone()
            turns = int(row["turn_count"])
            avg_len = round(row["total_chars"] / turns, 1) if turns else 0.0
            tone_words = json.loads(row["tone_words_json"] or "{}")
            top_words = [k for k, _ in Counter(tone_words).most_common(5)]
            quotes = json.loads(row["sample_quotes_json"] or "[]")
            interests = [
                dict(r)
                for r in db.execute(
                    "SELECT topic, weight, source, sample, updated_at FROM interests ORDER BY weight DESC, updated_at DESC LIMIT 12"
                )
            ]
            facts = [
                dict(r)
                for r in db.execute(
                    "SELECT id, category, content, source, created_at FROM learned_facts ORDER BY id DESC LIMIT 20"
                )
            ]

        rhythm = "简短直爽、节奏明快" if avg_len and avg_len <= 16 else (
            "细致展开、喜欢讲清楚" if avg_len >= 42 else "自然松弛、长度适中"
        )
        vibe_bits = []
        if turns >= 3 and row["tilde_count"] / turns >= 0.2:
            vibe_bits.append("带一点轻松随和的尾音")
        if turns >= 3 and row["exclamation_count"] / turns >= 0.35:
            vibe_bits.append("情绪表达比较鲜活有感叹")
        if not vibe_bits:
            vibe_bits.append("自然口语化、接地气")

        return {
            "turn_count": turns,
            "avg_message_length": avg_len,
            "rhythm": rhythm,
            "vibe": "、".join(vibe_bits),
            "top_tone_words": top_words,
            "sample_quotes": quotes[-4:],
            "interests": interests,
            "facts": facts,
        }

    def delete_fact(self, fact_id: int) -> bool:
        with self._db() as db:
            cur = db.execute("DELETE FROM learned_facts WHERE id = ?", (fact_id,))
            return cur.rowcount > 0

    def prompt_context(self) -> str:
        """生成注入系统提示词的个性化风格与兴趣上下文，让 AI 越聊越懂、越聊越像用户。"""
        profile = self.get_profile()
        parts: list[str] = []
        if profile["turn_count"] >= 2:
            style_desc = f"用户的说话节奏偏{profile['rhythm']}，整体语气{profile['vibe']}"
            if profile["top_tone_words"]:
                style_desc += f"，平时常用词包括：{'、'.join(profile['top_tone_words'][:4])}"
            parts.append(
                f"用户表达习惯画像：{style_desc}。请在不刻意生硬模仿、不复读的前提下，"
                "自然贴近对方的说话节奏和熟人默契感。"
            )
        if profile["interests"]:
            top_topics = "、".join(item["topic"] for item in profile["interests"][:6])
            parts.append(f"用户近期常聊或常刷视频的兴趣领域：{top_topics}。")
        if profile["facts"]:
            fact_lines = "；".join(item["content"] for item in profile["facts"][:8])
            parts.append(f"你已经了解的用户个人情况：{fact_lines}。")
        return "\n".join(parts)
