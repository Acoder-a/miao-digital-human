import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, HTTPException, Request

from miaoban.agents.comic_art import (
    LAYOUTS,
    compose_comic,
    validate_anchors,
    validate_captions,
)
from miaoban.agents.comic_captions import suggest_captions

from .schemas import ComicCaptionRequest, ComicCompositionRequest


def register_comic(app, authorized, settings, store, submit):
    @app.post("/api/v1/comics/generate", dependencies=[Depends(authorized)])
    async def comic(request: Request, style: str = "清新日漫"):
        """兼容旧数组请求体与当前具名对象请求体。"""
        raw = await request.body()
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            raise HTTPException(400, "漫画请求不是有效JSON")
        if isinstance(payload, list):
            media_ids = payload
        elif isinstance(payload, dict):
            media_ids = payload.get("media_ids", payload.get("mediaIds"))
            style = payload.get("style", style)
        else:
            media_ids = None
        if (not isinstance(media_ids, list) or
                not 1 <= len(media_ids) <= 9 or
                not all(isinstance(value, str) and value.strip() for value in media_ids)):
            raise HTTPException(400, "media_ids必须包含1至9个照片ID")
        if len(set(media_ids)) != len(media_ids):
            raise HTTPException(400, "每个画面需要选择不同的原始照片")
        if not isinstance(style, str) or len(style) > 40 or not style.strip():
            raise HTTPException(400, "无效画风")
        captions = payload.get("captions") if isinstance(payload, dict) else None
        layout = payload.get("layout", "auto") if isinstance(payload, dict) else "auto"
        anchors = payload.get("anchors") if isinstance(payload, dict) else None
        if captions is not None:
            try:
                captions = validate_captions(captions, len(media_ids))
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
        if layout not in LAYOUTS:
            raise HTTPException(400, "不支持的漫画排版")
        try:
            anchors = validate_anchors(anchors, len(media_ids), layout)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return submit("comic", {"media_ids": media_ids, "style": style,
                                "captions": captions, "layout": layout,
                                "anchors": [list(point) for point in anchors] if anchors else None})

    @app.post("/api/v1/comics/captions", dependencies=[Depends(authorized)])
    async def comic_captions(request: ComicCaptionRequest):
        paths = []
        for media_id in request.media_ids:
            media = store.get_media(media_id)
            if not media or media["kind"] != "photo":
                raise HTTPException(404, "照片不存在")
            path = Path(media["path"]).resolve()
            if not path.is_relative_to(settings.data_dir) or not path.is_file():
                raise HTTPException(404, "照片文件不存在")
            paths.append(path)
        return await asyncio.to_thread(suggest_captions, paths)

    @app.get("/api/v1/comics/jobs/{job_id}", dependencies=[Depends(authorized)])
    async def comic_job(job_id: str):
        value = store.job(job_id)
        if not value or value.kind != "comic":
            raise HTTPException(404, "漫画任务不存在")
        return value

    @app.patch("/api/v1/comics/jobs/{job_id}/composition", dependencies=[Depends(authorized)])
    async def edit_comic_composition(job_id: str, request: ComicCompositionRequest):
        job = store.job(job_id)
        if not job or job.kind != "comic":
            raise HTTPException(404, "漫画任务不存在")
        if job.state != "succeeded":
            raise HTTPException(409, "只能修改已完成的漫画")
        edits = [step for step in job.steps if step.action == "edit"]
        try:
            captions = validate_captions(request.captions, len(edits))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if request.layout not in LAYOUTS:
            raise HTTPException(400, "不支持的漫画排版")
        try:
            anchors = validate_anchors(request.anchors, len(edits), request.layout)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        paths = []
        for step in edits:
            if not step.result or not step.result.get("path"):
                raise HTTPException(409, "单图结果缺失，不能重新排版")
            path = Path(step.result["path"]).resolve()
            if not path.is_relative_to(settings.data_dir) or not path.is_file():
                raise HTTPException(404, "单图文件不存在")
            paths.append(path)
        result = await asyncio.to_thread(compose_comic, paths, captions, request.layout,
                                         settings.data_dir / "generated" / f"{job_id}-collage.jpg",
                                         [list(point) for point in anchors] if anchors else None)
        collage = next(step for step in job.steps if step.step_id == "collage")
        collage.result = result
        collage.input = {"captions": captions, "layout": request.layout,
                         "anchors": [list(point) for point in anchors] if anchors else None}
        job.result = result
        job.updated_at = datetime.now(timezone.utc)
        store.save_job(job)
        return result
