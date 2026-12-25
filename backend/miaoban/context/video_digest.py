"""刷视频伴看记录（抖音/快手/B站）与高质量视频内容整理归档。"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import sqlite3
import subprocess
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import httpx

from .user_persona import UserPersonaStore


_URL_RE = re.compile(r"https?://[^\s\"'<>，。！？、]+")


def detect_platform(text_or_url: str) -> str:
    lower = (text_or_url or "").lower()
    if any(k in lower for k in ("bilibili.com", "b23.tv", "b站", "哔哩哔哩")):
        return "bilibili"
    if any(k in lower for k in ("douyin.com", "iesdouyin.com", "抖音")):
        return "douyin"
    if any(k in lower for k in ("kuaishou.com", "chenzhongtech.com", "快手")):
        return "kuaishou"
    if any(k in lower for k in ("xiaohongshu.com", "xhslink.com", "小红书")):
        return "xiaohongshu"
    return "other"


def extract_first_url(text: str) -> str:
    match = _URL_RE.search(text or "")
    return match.group(0).rstrip(").,]】") if match else ""


async def _fetch_video_metadata(url: str) -> dict[str, str]:
    """优先用本机 yt-dlp 获取标题/简介/标签，未安装时回退轻量 HTTP 标题抓取。"""
    if not url:
        return {}
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return {}

    yt_dlp = shutil.which("yt-dlp")
    if yt_dlp:
        try:
            proc = await asyncio.to_thread(
                subprocess.run,
                [yt_dlp, "--dump-single-json", "--no-warnings", "--skip-download", url],
                capture_output=True,
                text=True,
                timeout=18,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                info = json.loads(proc.stdout)
                tags = info.get("tags") or []
                return {
                    "title": str(info.get("title") or "")[:200],
                    "author": str(info.get("uploader") or info.get("channel") or "")[:80],
                    "description": str(info.get("description") or "")[:1500],
                    "tags": "、".join(str(t) for t in tags[:8]),
                }
        except Exception:
            pass

    try:
        async with httpx.AsyncClient(
            timeout=10, follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36"},
        ) as client:
            resp = await client.get(url)
            html = resp.text[:40_000]
            title_m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
            desc_m = re.search(
                r'<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\'](.*?)["\']',
                html, re.I | re.S,
            )
            return {
                "title": re.sub(r"\s+", " ", title_m.group(1)).strip()[:200] if title_m else "",
                "description": re.sub(r"\s+", " ", desc_m.group(1)).strip()[:1000] if desc_m else "",
            }
    except Exception:
        return {}


class VideoDigestStore:
    """存储刷视频足迹与高质量视频知识卡片。"""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS watch_logs (
                    id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    title TEXT NOT NULL,
                    author TEXT NOT NULL DEFAULT '',
                    caption TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    dwell_seconds INTEGER NOT NULL DEFAULT 0,
                    liked INTEGER NOT NULL DEFAULT 0,
                    watched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS video_digests (
                    id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    url TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    author TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL,
                    key_points_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    quality_score INTEGER NOT NULL DEFAULT 8,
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

    def log_watch(
        self,
        *,
        platform: str,
        title: str,
        author: str = "",
        caption: str = "",
        url: str = "",
        dwell_seconds: int = 0,
        liked: bool = False,
        persona: UserPersonaStore | None = None,
    ) -> dict[str, Any]:
        entry_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        resolved_platform = platform or detect_platform(f"{url} {title} {caption}")
        with self._db() as db:
            db.execute(
                """
                INSERT INTO watch_logs (id, platform, title, author, caption, url, dwell_seconds, liked, watched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (entry_id, resolved_platform, title[:200], author[:80], caption[:800],
                 url[:500], max(0, int(dwell_seconds)), 1 if liked else 0, now),
            )
        if persona is not None:
            combined = f"{title} {caption}".strip()
            if combined:
                persona.observe_message(combined, source=f"video:{resolved_platform}")
        return {
            "id": entry_id,
            "platform": resolved_platform,
            "title": title[:200],
            "watched_at": now,
        }

    async def create_digest(
        self,
        *,
        raw_text: str,
        url: str = "",
        title: str = "",
        notes: str = "",
        llm=None,
        persona: UserPersonaStore | None = None,
    ) -> dict[str, Any]:
        resolved_url = (url or extract_first_url(raw_text)).strip()
        platform = detect_platform(f"{resolved_url} {raw_text} {title}")
        meta = await _fetch_video_metadata(resolved_url) if resolved_url else {}
        merged_title = (title or meta.get("title") or raw_text[:60] or "未命名视频").strip()
        author = meta.get("author", "")
        source_material = "\n".join(
            part for part in (
                f"平台：{platform}",
                f"标题：{merged_title}",
                f"作者：{author}" if author else "",
                f"链接：{resolved_url}" if resolved_url else "",
                f"简介：{meta.get('description', '')}" if meta.get("description") else "",
                f"标签：{meta.get('tags', '')}" if meta.get("tags") else "",
                f"用户分享原文：{raw_text}" if raw_text else "",
                f"用户补充笔记：{notes}" if notes else "",
            ) if part
        )

        summary = merged_title
        key_points: list[str] = []
        tags: list[str] = [platform] if platform != "other" else []
        quality_score = 8

        if llm is not None and getattr(llm.settings, "api_key", ""):
            try:
                prompt = (
                    "你是一位擅长整理高质量短视频/B站知识内容的私人知识助理。"
                    "请根据以下视频信息，输出严格 JSON（不要 markdown 代码块）：\n"
                    '{"title":"精炼标题","summary":"一句话核心收获(30-70字)","key_points":["要点1","要点2","要点3"],'
                    '"tags":["主题标签1","主题标签2"],"quality_score":8}\n\n'
                    + source_material[:3500]
                )
                data = await llm.request(
                    llm.settings.flash,
                    [{"role": "user", "content": prompt}],
                    max_tokens=420,
                    temperature=0.3,
                )
                content = data["choices"][0]["message"].get("content", "").strip()
                content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.S).strip()
                parsed = json.loads(content)
                if isinstance(parsed, dict):
                    merged_title = str(parsed.get("title") or merged_title)[:120]
                    summary = str(parsed.get("summary") or summary)[:300]
                    if isinstance(parsed.get("key_points"), list):
                        key_points = [str(p)[:160] for p in parsed["key_points"][:6] if str(p).strip()]
                    if isinstance(parsed.get("tags"), list):
                        tags = [str(t)[:20] for t in parsed["tags"][:6] if str(t).strip()]
                    quality_score = max(1, min(10, int(parsed.get("quality_score") or 8)))
            except Exception:
                pass

        if not key_points:
            key_points = [
                f"来源平台：{platform}",
                meta.get("description", "")[:120] or (raw_text[:120] if raw_text else "已收录该视频，后续可补充观看心得"),
            ]

        digest_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self._db() as db:
            db.execute(
                """
                INSERT INTO video_digests (id, platform, url, title, author, summary, key_points_json, tags_json, quality_score, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    digest_id, platform, resolved_url[:500], merged_title, author,
                    summary, json.dumps(key_points, ensure_ascii=False),
                    json.dumps(tags, ensure_ascii=False), quality_score, now,
                ),
            )

        if persona is not None and tags:
            persona.observe_topics(tags, weight=2.0, source=f"digest:{platform}", sample=merged_title)

        return {
            "id": digest_id,
            "platform": platform,
            "url": resolved_url,
            "title": merged_title,
            "author": author,
            "summary": summary,
            "key_points": key_points,
            "tags": tags,
            "quality_score": quality_score,
            "created_at": now,
        }

    def list_digests(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT * FROM video_digests ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            {
                "id": r["id"],
                "platform": r["platform"],
                "url": r["url"],
                "title": r["title"],
                "author": r["author"],
                "summary": r["summary"],
                "key_points": json.loads(r["key_points_json"] or "[]"),
                "tags": json.loads(r["tags_json"] or "[]"),
                "quality_score": r["quality_score"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def list_watch_logs(self, limit: int = 40) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT * FROM watch_logs ORDER BY watched_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_digest(self, digest_id: str) -> bool:
        with self._db() as db:
            cur = db.execute("DELETE FROM video_digests WHERE id = ?", (digest_id,))
            return cur.rowcount > 0
