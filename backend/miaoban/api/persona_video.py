"""用户画像（越聊越像/越懂用户）与刷视频整理 API。"""
from __future__ import annotations

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field


class VideoWatchRequest(BaseModel):
    platform: str = ""
    title: str = Field(default="", max_length=240)
    author: str = Field(default="", max_length=100)
    caption: str = Field(default="", max_length=1000)
    url: str = Field(default="", max_length=600)
    dwell_seconds: int = Field(default=0, ge=0, le=86400)
    liked: bool = False


class VideoDigestRequest(BaseModel):
    raw_text: str = Field(default="", max_length=3000)
    url: str = Field(default="", max_length=600)
    title: str = Field(default="", max_length=240)
    notes: str = Field(default="", max_length=1500)


def register_persona_video(app, authorized, runtime_context):
    @app.get("/api/v1/persona/profile", dependencies=[Depends(authorized)])
    async def persona_profile():
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        return current.user_persona.get_profile()

    @app.delete("/api/v1/persona/facts/{fact_id}", dependencies=[Depends(authorized)])
    async def delete_persona_fact(fact_id: int):
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        return {"deleted": current.user_persona.delete_fact(fact_id)}

    @app.post("/api/v1/videos/watch", dependencies=[Depends(authorized)])
    async def log_video_watch(request: VideoWatchRequest):
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        if not request.title and not request.caption and not request.url:
            raise HTTPException(400, "缺少视频标题或链接")
        return current.videos.log_watch(
            platform=request.platform,
            title=request.title,
            author=request.author,
            caption=request.caption,
            url=request.url,
            dwell_seconds=request.dwell_seconds,
            liked=request.liked,
            persona=current.user_persona,
        )

    @app.post("/api/v1/videos/digest", dependencies=[Depends(authorized)])
    async def create_video_digest(request: VideoDigestRequest):
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        if not request.raw_text.strip() and not request.url.strip() and not request.title.strip():
            raise HTTPException(400, "请粘贴视频链接或内容")
        return await current.videos.create_digest(
            raw_text=request.raw_text,
            url=request.url,
            title=request.title,
            notes=request.notes,
            llm=current.llm,
            persona=current.user_persona,
        )

    @app.get("/api/v1/videos/digests", dependencies=[Depends(authorized)])
    async def list_video_digests(limit: int = 30):
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        return {
            "digests": current.videos.list_digests(limit=max(1, min(limit, 100))),
            "watch_logs": current.videos.list_watch_logs(limit=30),
        }

    @app.delete("/api/v1/videos/digests/{digest_id}", dependencies=[Depends(authorized)])
    async def delete_video_digest(digest_id: str):
        current = runtime_context.get()
        if current is None:
            raise HTTPException(401, "请先登录")
        return {"deleted": current.videos.delete_digest(digest_id)}
