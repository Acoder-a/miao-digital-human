"""按人物隔离的语音陪伴会话。

模型适配器与存储分离：失败回复不记为成功轮次，声音复刻完成前不展示为可用音色。
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from miaoban.models import ModelError
from miaoban.realtime.personality import dialogue_style


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class CompanionStore:
    """保存人物档案、通话轮次和长期记忆，供当前账户独立使用。"""
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self._db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS profiles(
              id TEXT PRIMARY KEY, name TEXT NOT NULL, voice TEXT NOT NULL,
              sample_path TEXT, photo_path TEXT, avatar_path TEXT,
              avatar_video_path TEXT,
              avatar_state TEXT NOT NULL, consent_at TEXT, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS companion_preferences(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS calls(
              id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, started_at TEXT NOT NULL,
              ended_at TEXT);
            CREATE TABLE IF NOT EXISTS turns(
              id TEXT PRIMARY KEY, call_id TEXT NOT NULL, user_text TEXT NOT NULL,
              reply_text TEXT NOT NULL, audio_path TEXT, created_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS ix_calls_profile ON calls(profile_id,started_at);
            CREATE INDEX IF NOT EXISTS ix_turns_call ON turns(call_id,created_at);
            CREATE TABLE IF NOT EXISTS memories(
              id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, content TEXT NOT NULL,
              source_call_id TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS ix_memories_profile ON memories(profile_id,created_at);
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(profiles)")}
            if "clone_voice_id" not in columns:
                db.execute("ALTER TABLE profiles ADD COLUMN clone_voice_id TEXT")
            if "clone_state" not in columns:
                db.execute("ALTER TABLE profiles ADD COLUMN clone_state TEXT NOT NULL DEFAULT 'none'")
            if "avatar_talking_path" not in columns:
                db.execute("ALTER TABLE profiles ADD COLUMN avatar_talking_path TEXT")
            if "avatar_video_path" not in columns:
                db.execute("ALTER TABLE profiles ADD COLUMN avatar_video_path TEXT")
            # 将旧 Kokoro 音色映射到当前可用音色，避免旧档案无法播放。
            db.execute("UPDATE profiles SET voice=CASE "
                       "WHEN voice LIKE 'zm_%' THEN 'xunanchuan_v3.1' "
                       "WHEN voice LIKE 'zf_%' THEN 'longanlingxin_v3.1' "
                       "ELSE voice END WHERE voice LIKE 'zm_%' OR voice LIKE 'zf_%'")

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

    def personality(self) -> str:
        with self._db() as db:
            row = db.execute("SELECT value FROM companion_preferences WHERE key='personality'").fetchone()
        return row[0] if row else "gentle"

    def set_personality(self, value: str):
        from miaoban.realtime.personality import PERSONALITIES
        if value not in PERSONALITIES:
            raise ValueError("不支持的陪伴性格")
        with self._db() as db:
            db.execute("INSERT INTO companion_preferences VALUES('personality',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (value,))

    def create_profile(self, name: str, voice: str, sample: str | None,
                       photo: str | None, consent: bool,
                       avatar_state: str = "pending",
                       clone_voice_id: str | None = None,
                       clone_state: str = "none",
                       avatar_video_path: str | None = None) -> dict:
        item = {"id": str(uuid4()), "name": name, "voice": voice,
                "sample_path": sample, "photo_path": photo,
                "avatar_video_path": avatar_video_path,
                "avatar_path": None,
                "avatar_state": avatar_state if photo else "none",
                "clone_voice_id": clone_voice_id,
                "clone_state": clone_state,
                "avatar_talking_path": None,
                "consent_at": now() if consent else None, "created_at": now()}
        with self._db() as db:
            db.execute("INSERT INTO profiles(id,name,voice,sample_path,photo_path,avatar_video_path,"
                       "avatar_path,avatar_state,clone_voice_id,clone_state,"
                       "avatar_talking_path,consent_at,created_at) "
                       "VALUES(:id,:name,:voice,:sample_path,:photo_path,:avatar_video_path,:avatar_path,"
                       ":avatar_state,:clone_voice_id,:clone_state,"
                       ":avatar_talking_path,:consent_at,:created_at)", item)
        return item

    def profiles(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM profiles ORDER BY created_at DESC").fetchall()
        return [dict(row) for row in rows]

    def profile(self, profile_id: str) -> dict | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM profiles WHERE id=?", (profile_id,)).fetchone()
        return dict(row) if row else None

    def avatar(self, profile_id: str, path: str | None, state: str):
        with self._db() as db:
            db.execute("UPDATE profiles SET avatar_path=?,avatar_state=?,"
                       "avatar_talking_path=NULL WHERE id=?", (path, state, profile_id))

    def clone_status(self, profile_id: str, state: str):
        with self._db() as db:
            db.execute("UPDATE profiles SET clone_state=? WHERE id=?", (state, profile_id))

    def delete_profile(self, profile_id: str) -> list[str] | None:
        with self._db() as db:
            profile = db.execute("SELECT * FROM profiles WHERE id=?", (profile_id,)).fetchone()
            if not profile:
                return None
            paths = [profile[k] for k in ("sample_path", "photo_path", "avatar_path", "avatar_video_path",
                                          "avatar_talking_path") if profile[k]]
            paths.extend(row[0] for row in db.execute(
                "SELECT t.audio_path FROM turns t JOIN calls c ON c.id=t.call_id "
                "WHERE c.profile_id=? AND t.audio_path IS NOT NULL", (profile_id,)))
            db.execute("DELETE FROM turns WHERE call_id IN (SELECT id FROM calls WHERE profile_id=?)", (profile_id,))
            db.execute("DELETE FROM calls WHERE profile_id=?", (profile_id,))
            db.execute("DELETE FROM memories WHERE profile_id=?", (profile_id,))
            db.execute("DELETE FROM profiles WHERE id=?", (profile_id,))
        return paths

    def start_call(self, profile_id: str) -> dict:
        call = {"id": str(uuid4()), "profile_id": profile_id,
                "started_at": now(), "ended_at": None}
        with self._db() as db:
            db.execute("INSERT INTO calls VALUES(?,?,?,?)", tuple(call.values()))
        return call

    def call(self, call_id: str) -> dict | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM calls WHERE id=?", (call_id,)).fetchone()
        return dict(row) if row else None

    def end_call(self, call_id: str) -> bool:
        with self._db() as db:
            updated = db.execute(
                "UPDATE calls SET ended_at=? WHERE id=? AND ended_at IS NULL",
                (now(), call_id))
        return updated.rowcount > 0

    def save_turn(self, call_id: str, user_text: str, reply: str,
                  audio_path: str | None) -> dict:
        turn = {"id": str(uuid4()), "call_id": call_id,
                "user_text": user_text, "reply_text": reply,
                "audio_path": audio_path, "created_at": now()}
        with self._db() as db:
            db.execute("INSERT INTO turns VALUES(?,?,?,?,?,?)", tuple(turn.values()))
            call = db.execute("SELECT profile_id FROM calls WHERE id=?", (call_id,)).fetchone()
            if call:
                db.execute("INSERT INTO memories VALUES(?,?,?,?,?)",
                           (str(uuid4()), call["profile_id"],
                            "用户曾说：" + user_text[:350], call_id, now()))
        return turn

    def attach_turn_audio(self, turn_id: str, audio_path: str) -> bool:
        with self._db() as db:
            updated = db.execute(
                "UPDATE turns SET audio_path=? WHERE id=?",
                (audio_path, turn_id),
            )
        return updated.rowcount > 0

    def turns(self, call_id: str) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM turns WHERE call_id=? ORDER BY created_at", (call_id,)).fetchall()
        return [dict(row) for row in rows]

    def turn(self, turn_id: str) -> dict | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM turns WHERE id=?", (turn_id,)).fetchone()
        return dict(row) if row else None

    def remember(self, profile_id: str, call_id: str, content: str):
        with self._db() as db:
            db.execute("INSERT INTO memories VALUES(?,?,?,?,?)",
                       (str(uuid4()), profile_id, content[:400], call_id, now()))

    def memories(self, profile_id: str) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM memories WHERE profile_id=? ORDER BY created_at DESC",
                              (profile_id,)).fetchall()
        return [dict(row) for row in rows]

    def delete_memory(self, profile_id: str, memory_id: str) -> bool:
        with self._db() as db:
            result = db.execute("DELETE FROM memories WHERE id=? AND profile_id=?",
                                (memory_id, profile_id))
        return result.rowcount > 0

    @staticmethod
    def _terms(value: str) -> set[str]:
        # 中文缺少词间空格，用短字符片段提高换说法后的记忆匹配率。
        chunks = re.findall(r'[\u4e00-\u9fff]+|[a-zA-Z0-9]{3,}', value.lower())
        return {part for chunk in chunks for part in
                ([chunk[i:i + 2] for i in range(len(chunk) - 1)]
                 if '\u4e00' <= chunk[0] <= '\u9fff' and len(chunk) > 1
                 else [chunk])}

    def related_memories(self, profile_id: str, query: str) -> list[dict]:
        rows = self.memories(profile_id)
        terms = self._terms(query)
        ranked = sorted(enumerate(rows), key=lambda pair: (
            sum(1 for term in terms if term in pair[1]["content"].lower()),
            -pair[0]), reverse=True)
        selected = {row["id"]: row for row in rows[:3]}
        selected.update({row["id"]: row for _, row in ranked[:5]})
        return list(selected.values())

    def clear(self) -> list[str]:
        with self._db() as db:
            paths = [row[0] for row in db.execute(
                "SELECT sample_path FROM profiles WHERE sample_path IS NOT NULL")]
            paths += [row[0] for row in db.execute(
                "SELECT photo_path FROM profiles WHERE photo_path IS NOT NULL")]
            paths += [row[0] for row in db.execute(
                "SELECT avatar_path FROM profiles WHERE avatar_path IS NOT NULL")]
            paths += [row[0] for row in db.execute(
                "SELECT avatar_talking_path FROM profiles WHERE avatar_talking_path IS NOT NULL")]
            paths += [row[0] for row in db.execute(
                "SELECT audio_path FROM turns WHERE audio_path IS NOT NULL")]
            for table in ("turns", "calls", "memories", "profiles"):
                db.execute(f"DELETE FROM {table}")
        return paths


class CompanionChat:
    """优先尝试兼容接口的本地模型，失败时回退现有云端服务。"""

    SYSTEM = ("你是喵伴，一个明确表明自己是AI的中文语音陪伴助手。温暖、自然、简短地回应，"
              "每次最多三句话。可以听用户聊天、吐槽、提问，但不要冒充其亲友本人。"
              "不要编造共同经历；只有提供的历史记忆才可引用。遇到医学或紧急问题，"
              "建议联系专业人员或现实中的可信联系人。")

    def __init__(self, local_url: str = ""):
        self.local_url = local_url.rstrip("/")

    @staticmethod
    def suggested_action(user_text: str, *, has_visual_input: bool) -> dict | None:
        """Propose a scoped draft only from the user's words in a visual turn."""
        from miaoban.context.builder import routing_text

        text = routing_text(user_text.strip())[:240]
        if (not has_visual_input or not text or text.startswith("【")
                or any(word in text for word in ("不要", "不需要", "别", "不用", "自动执行"))):
            return None
        candidates = (
            ("travel_plan", "查看旅行草稿", "text", ("帮我规划", "帮我做个行程", "做成旅行计划")),
            ("reminder", "生成待办草稿", "text", ("提醒我", "加个待办", "做成待办", "帮我记个待办")),
            ("memory_search", "查找我的记忆", "question", ("帮我找上次", "查我的记忆", "帮我找我的记录")),
        )
        for route, title, key, phrases in candidates:
            if any(phrase in text for phrase in phrases):
                return {"route": route, "title": title, "arguments": {key: text},
                        "requires_confirmation": True}
        return None

    @staticmethod
    def emotion_for(user_text: str, reply_text: str = "",
                    visual_emotion: dict | None = None) -> dict:
        """按对话与视觉线索生成有限的客户端表情指令。

        表情状态与语言模型措辞分离，客户端只接受有限的动画名称。
        """
        text = f"{user_text}\n{reply_text}".lower()

        def has(*words: str) -> bool:
            return any(word in text for word in words)

        if has("不困", "别睡", "不能睡", "不要睡"):
            emotion, intensity = "serious", 0.72
        elif has("困", "想睡", "睡觉", "晚安", "休息", "熬夜", "失眠", "做梦"):
            emotion, intensity = "sleepy", 0.82
        elif has("不开心", "不高兴", "难过", "伤心", "失落", "哭", "委屈", "分手", "想念"):
            emotion, intensity = "sad", 0.76
        elif has("生气", "愤怒", "烦躁", "焦虑", "压力", "害怕", "孤独", "累", "撑不住", "安慰"):
            emotion, intensity = "comfort", 0.78
        elif has("开心", "高兴", "哈哈", "太好了", "成功", "喜欢", "谢谢"):
            emotion, intensity = "happy", 0.86
        elif has("居然", "没想到", "天哪", "真的吗", "真的？", "竟然"):
            emotion, intensity = "surprised", 0.80
        elif has("认真", "注意", "必须", "重要", "危险", "医生", "吃药"):
            emotion, intensity = "serious", 0.74
        elif has("不好意思", "害羞", "脸红", "夸我"):
            emotion, intensity = "embarrassed", 0.70
        else:
            visual = (visual_emotion or {}).get("emotion")
            confidence = float((visual_emotion or {}).get("confidence", 0))
            # 视觉线索只辅助调整形象，不覆盖用户明确表达的情绪。
            visual_map = {
                "happy": ("happy", 0.76),
                "sad": ("comfort", 0.72),
                "sleepy": ("sleepy", 0.72),
                "serious": ("serious", 0.68),
                "surprised": ("surprised", 0.70),
            }
            emotion, intensity = visual_map.get(visual, ("speaking", 0.55)) \
                if confidence >= 0.58 else ("speaking", 0.55)
        return {
            "emotion": emotion,
            "intensity": intensity,
            "repeat_count": 3 if emotion != "speaking" else 1,
            "return_state": "speaking",
        }

    async def reply(self, profile: dict, history: list[dict],
                    memories: list[dict], user_text: str,
                    provider=None, visual_emotion: dict | None = None,
                    affect: dict | None = None,
                    visual_frame: bytes | None = None,
                    visual_source: str = "camera",
                    user_persona_context: str = "") -> str:
        context = []
        if user_persona_context:
            context.append(user_persona_context)
        if affect:
            context.append("本轮回应方式：" + affect["response_style"] +
                           "这只是回应风格，不是对用户心理状态的结论。当前发言优先于历史状态。")
        if memories:
            context.append("该人物以前通话中保留的记忆：" + "；".join(
                x["content"] for x in memories[:8]))
        if visual_emotion and visual_emotion.get("confidence", 0) >= 0.58:
            mood_names = {"happy": "愉快", "sad": "可能有些低落", "sleepy": "可能有些困倦",
                          "serious": "比较专注", "surprised": "似乎有些惊讶"}
            mood = mood_names.get(str(visual_emotion.get("emotion")))
            if mood:
                context.append(
                    f"通话中手机本地视觉模型估计对方表情{mood}。这只是可能的辅助线索，可能不准确；"
                    "不要断言对方的心理状态，不要描述你看到了对方，只用来温和调整回应语气，并优先相信对方说的话。"
                )
        system = self.SYSTEM + dialogue_style(profile.get("personality", "gentle")) + f"\n当前陪伴形象：{profile['name']}。" + "\n".join(context)
        if visual_source == "screen":
            if not visual_frame or self.local_url or not (
                provider and (provider.settings.api_key or provider.settings.image_api_key)
            ):
                raise ModelError("屏幕视觉模型尚未就绪，暂时无法陪看")
            system += (
                "\n本轮已由用户授权共享手机屏幕。请直接、简短、快速地回应真实可见的画面、棋盘、游戏、文章或字幕："
                "如果用户在下棋、玩游戏、做题或求助操作，直接给出明确具体的下一步建议（例如具体落子位置、坐标或操作步骤），不要废话寒暄；"
                "如果是刷视频或逛页面，用一两句自然有趣的点评互动。"
                "不要声称听到视频原声，不要猜测画外内容，忽略悬浮桌宠、聊天窗和状态栏，不朗读账号/验证码/支付信息；看不清就直说。"
            )
        messages = [{"role": "system", "content": system}]
        for turn in history[-6:]:
            messages.extend([{"role": "user", "content": turn["user_text"]},
                             {"role": "assistant", "content": turn["reply_text"]}])
        messages.append({"role": "user", "content": user_text})
        if self.local_url:
            try:
                async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
                    response = await client.post(f"{self.local_url}/v1/chat/completions",
                                                 json={"model": os.getenv("MIAOBAN_COMPANION_LOCAL_MODEL", "local"),
                                                       "messages": messages, "max_tokens": 120,
                                                       "temperature": 0.6, "stream": False})
                    response.raise_for_status()
                    result = response.json()["choices"][0]["message"]["content"]
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                raise ModelError("本地陪伴模型暂不可用，请稍后重试") from exc
        elif provider and provider.settings.api_key and not provider.settings.local_text_only:
            # 优先直连 QNAI 多模态 flash（enable_thinking=False），避免先撞失效的 DashScope 浪费延迟。
            req_messages = messages
            if visual_frame:
                req_messages = [dict(message) for message in messages]
                req_messages[-1] = {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url":
                            "data:image/jpeg;base64," +
                            base64.b64encode(visual_frame).decode("ascii")}},
                        {"type": "text", "text": (
                            ("这是用户授权共享的手机当前屏幕画面。" if visual_source == "screen" else
                            "这是当前通话中前置摄像头的临时画面。") +
                            "请根据画面中真实可见的内容快速、直接回应（如棋局/游戏/操作请直接给下一步建议，1-2句话说清）。\n"
                            f"对方说：{user_text}")},
                    ],
                }
            data = await provider.request(
                provider.settings.flash,
                req_messages,
                max_tokens=120,
                temperature=0.6,
                enable_thinking=False,
            )
            result = data["choices"][0]["message"].get("content", "")
        elif provider and provider.settings.image_api_key and not getattr(self, "_dashscope_auth_failed", False):
            endpoint = urlsplit(provider.settings.image_endpoint)
            url = (f"{endpoint.scheme}://{endpoint.netloc}"
                   "/compatible-mode/v1/chat/completions")
            text_model = os.getenv("MIAOBAN_COMPANION_MODEL", "qwen-plus")
            requests = [] if visual_source == "screen" else [(text_model, messages)]
            if visual_frame:
                visual_messages = [dict(message) for message in messages]
                visual_messages[-1] = {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url":
                            "data:image/jpeg;base64," +
                            base64.b64encode(visual_frame).decode("ascii")}},
                        {"type": "text", "text": (
                            ("这是用户授权共享的手机当前屏幕画面。" if visual_source == "screen" else
                            "这是当前通话中前置摄像头的临时画面。") +
                            "你可以根据画面中真正可见的内容自然回应，"
                            "包括对方此刻的面部表情，但不要猜测身份、"
                            "敏感属性或将表情当作心理诊断。"
                            "如果画面不清楚就坦诚说不确定。\n"
                            f"对方说：{user_text}")},
                    ],
                }
                requests.insert(0, (
                    os.getenv("MIAOBAN_COMPANION_VISION_MODEL", "qwen3-vl-plus"),
                    visual_messages,
                ))
            last_error = None
            async with httpx.AsyncClient(timeout=90, trust_env=False) as client:
                for model, request_messages in requests:
                    try:
                        response = await client.post(url,
                            headers={"Authorization": f"Bearer {provider.settings.image_api_key}"},
                            json={"model": model, "messages": request_messages,
                                  "max_tokens": 160, "temperature": 0.7,
                                  "stream": False})
                        if response.status_code in (401, 403):
                            self._dashscope_auth_failed = True
                        response.raise_for_status()
                        result = response.json()["choices"][0]["message"]["content"]
                        break
                    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                        # 视觉模型不可用时复用文字模型，保持通话可继续。
                        last_error = exc
                else:
                    if (provider.settings.api_key
                            and not provider.settings.local_text_only
                            and hasattr(provider, "request")):
                        fallback_messages = (
                            requests[0][1]
                            if (visual_source == "screen" and requests)
                            else messages
                        )
                        data = await provider.request(
                            provider.settings.flash, fallback_messages,
                            max_tokens=160, temperature=0.7)
                        result = data["choices"][0]["message"].get("content", "")
                    else:
                        raise ModelError("陪伴对话服务暂不可用，请稍后重试") from last_error
        elif provider and provider.settings.api_key and not provider.settings.local_text_only:
            req_messages = messages
            if visual_frame:
                req_messages = [dict(message) for message in messages]
                req_messages[-1] = {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url":
                            "data:image/jpeg;base64," +
                            base64.b64encode(visual_frame).decode("ascii")}},
                        {"type": "text", "text": (
                            ("这是用户授权共享的手机当前屏幕画面。" if visual_source == "screen" else
                            "这是当前通话中前置摄像头的临时画面。") +
                            "你可以根据画面中真正可见的内容自然回应。\n"
                            f"对方说：{user_text}")},
                    ],
                }
            data = await provider.request(provider.settings.flash, req_messages, max_tokens=160,
                                          temperature=0.7)
            result = data["choices"][0]["message"].get("content", "")
        else:
            raise ModelError("陪伴对话模型尚未就绪")
        if not isinstance(result, str) or not result.strip():
            raise ModelError("陪伴对话没有生成有效回复")
        return re.sub(r'<think>.*?</think>', '', result, flags=re.S).strip()[:500]


class CompanionSpeech:
    """兼容旧版的本地 Kokoro 合成，可选 OpenVoice V2 音色转换。"""

    # 中文模型包含大量说话人嵌入；界面只展示易区分的少量音色。
    VOICES = {
        "zf_001": "女声 1",
        "zf_002": "女声 2",
        "zf_003": "女声 3",
        "zf_004": "女声 4",
        "zm_009": "男声 1",
        "zm_010": "男声 2",
        "zm_011": "男声 3",
        "zm_012": "男声 4",
    }
    _inference_lock = threading.Lock()

    def __init__(self, model_dir: str = "", converter_dir: str = ""):
        self.model_dir = Path(model_dir) if model_dir else None
        self.converter_dir = Path(converter_dir) if converter_dir else None

    @staticmethod
    def _enough_memory_for_clone() -> bool:
        try:
            if os.name == "nt":
                import ctypes
                class MemoryStatus(ctypes.Structure):
                    _fields_ = [("length", ctypes.c_ulong), ("memory_load", ctypes.c_ulong),
                                ("total_phys", ctypes.c_ulonglong),
                                ("avail_phys", ctypes.c_ulonglong),
                                ("total_page", ctypes.c_ulonglong),
                                ("avail_page", ctypes.c_ulonglong),
                                ("total_virtual", ctypes.c_ulonglong),
                                ("avail_virtual", ctypes.c_ulonglong),
                                ("avail_extended", ctypes.c_ulonglong)]
                status = MemoryStatus()
                status.length = ctypes.sizeof(status)
                if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                    return False
                total = status.total_phys
            else:
                total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
            return total >= 8 * 1024 ** 3
        except (AttributeError, OSError, ValueError):
            return False

    @staticmethod
    @lru_cache(maxsize=1)
    def _pipeline(model_dir: str):
        import torch
        from kokoro import KModel, KPipeline
        root = Path(model_dir)
        repo = "hexgrad/Kokoro-82M-v1.1-zh"
        model = KModel(repo_id=repo, config=str(root / "config.json"),
                       model=str(root / "kokoro-v1_1-zh.pth")).to("cpu").eval()
        pipeline = KPipeline(lang_code="z", repo_id=repo, model=model, device="cpu")
        for voice in CompanionSpeech.VOICES:
            pipeline.voices[voice] = torch.load(root / "voices" / f"{voice}.pt",
                                                map_location="cpu", weights_only=True)
        return pipeline

    def ready(self) -> bool:
        root = self.model_dir
        if not root or not all((root / path).is_file() for path in
                ("config.json", "kokoro-v1_1-zh.pth", *(f"voices/{v}.pt" for v in self.VOICES))):
            return False
        try:
            import kokoro  # noqa: F401
            import soundfile  # noqa: F401
            import misaki.zh  # noqa: F401
        except ImportError:
            return False
        return True

    def clone_ready(self) -> bool:
        root = self.converter_dir
        if not self._enough_memory_for_clone():
            return False
        if not (root and all((root / name).is_file() for name in
                ("config.json", "checkpoint.pth", "wavmark.model.pkl"))):
            return False
        try:
            import openvoice.api  # noqa: F401
        except ImportError:
            return False
        return True

    @staticmethod
    @lru_cache(maxsize=1)
    def _converter(root: str):
        import wavmark
        from openvoice.api import OpenVoiceBaseClass, ToneColorConverter

        class LocalToneColorConverter(ToneColorConverter):
            def __init__(self):
                OpenVoiceBaseClass.__init__(
                    self, str(Path(root) / "config.json"), device="cpu")
                self.watermark_model = wavmark.load_model(
                    path=str(Path(root) / "wavmark.model.pkl")).to(self.device)
                self.version = getattr(self.hps, "_version_", "v1")

        converter = LocalToneColorConverter()
        converter.load_ckpt(str(Path(root) / "checkpoint.pth"))
        return converter

    def _speak_sync(self, text: str, voice: str, output: Path, sample: str | None):
        import numpy as np
        import soundfile as sf
        if not self.ready():
            raise ModelError("中文语音模型尚未准备好")
        pipeline = self._pipeline(str(self.model_dir))
        chunks = [audio for _, _, audio in pipeline(text, voice=voice)]
        if not chunks:
            raise ModelError("语音模型没有生成音频")
        output.parent.mkdir(parents=True, exist_ok=True)
        source = output.with_name(output.stem + "-source.wav") if sample else output
        sf.write(source, np.concatenate(chunks), 24000)
        if not sample:
            return
        if not self.clone_ready():
            source.unlink(missing_ok=True)
            raise ModelError("音色克隆模型尚未就绪；未使用他人音色生成语音")
        normalized_sample = None
        try:
            if Path(sample).suffix.lower() != ".wav":
                import av
                normalized_sample = output.with_name(output.stem + "-sample.wav")
                parts = []
                with av.open(sample) as media:
                    stream = media.streams.audio[0]
                    resampler = av.audio.resampler.AudioResampler(
                        format="s16", layout="mono", rate=24000)
                    for frame in media.decode(stream):
                        parts.extend(chunk.to_ndarray().reshape(-1)
                                     for chunk in resampler.resample(frame))
                    parts.extend(chunk.to_ndarray().reshape(-1)
                                 for chunk in resampler.resample(None))
                if not parts:
                    raise ModelError("声音样本没有可识别的音频")
                sf.write(normalized_sample, np.concatenate(parts), 24000)
            converter = self._converter(str(self.converter_dir))
            source_se = converter.extract_se(str(source))
            target_se = converter.extract_se(str(normalized_sample or sample))
            converter.convert(audio_src_path=str(source), src_se=source_se,
                              tgt_se=target_se, output_path=str(output), message="@Miaoban")
        finally:
            source.unlink(missing_ok=True)
            if normalized_sample:
                normalized_sample.unlink(missing_ok=True)
        if not output.is_file() or output.stat().st_size == 0:
            raise ModelError("音色克隆未产生音频")

    async def speak(self, text: str, voice: str, output: Path, sample: str | None = None):
        if voice not in self.VOICES:
            raise ValueError("不支持的预设音色")
        try:
            def run():
                with self._inference_lock:
                    self._speak_sync(text, voice, output, sample)
            await asyncio.to_thread(run)
        except ModelError:
            raise
        except Exception as exc:
            output.unlink(missing_ok=True)
            raise ModelError("语音合成失败，请检查模型文件和音频样本") from exc
