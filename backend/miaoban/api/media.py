from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .schemas import MAX_RECORDING_UPLOAD, MAX_UPLOAD


def register_media(app, authorized, settings, store):
    @app.post("/api/v1/media/photos", dependencies=[Depends(authorized)])
    async def upload_photo(image_file: UploadFile = File(alias="image")):
        return await save_upload(image_file, "photo", {"image/jpeg", "image/png", "image/webp"})

    @app.post("/api/v1/media/videos", dependencies=[Depends(authorized)])
    async def upload_video(video: UploadFile = File()):
        return await save_upload(video, "video", {"video/mp4", "video/quicktime"})

    @app.post("/api/v1/recordings", dependencies=[Depends(authorized)])
    async def upload_recording(audio_file: UploadFile = File(alias="audio"), mode: str = Form(default="memo")):
        if mode not in {"meeting", "group", "medical", "class", "memo"}:
            raise HTTPException(400, "不支持的录音类型")
        return await save_upload(audio_file, "recording", {"audio/mp4", "audio/aac", "audio/mpeg", "audio/wav", "audio/x-m4a"})

    async def save_upload(upload: UploadFile, kind: str, allowed: set[str]):
        if upload.content_type not in allowed:
            raise HTTPException(415, "不支持的文件格式")
        media_id = str(uuid4())
        extension = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
                     "video/mp4": ".mp4", "video/quicktime": ".mov", "audio/mp4": ".m4a",
                     "audio/aac": ".aac", "audio/mpeg": ".mp3", "audio/wav": ".wav",
                     "audio/x-m4a": ".m4a"}[upload.content_type]
        folder = settings.data_dir / "uploads" / kind
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{media_id}{extension}"
        count = 0
        try:
            with path.open("wb") as output:
                while chunk := await upload.read(1024 * 1024):
                    count += len(chunk)
                    limit = MAX_RECORDING_UPLOAD if kind == "recording" else MAX_UPLOAD
                    if count > limit:
                        label = "128MB" if kind == "recording" else "30MB"
                        raise HTTPException(413, f"上传文件不能超过{label}")
                    output.write(chunk)
            if kind == "photo":
                from PIL import Image
                with Image.open(path) as real_image:
                    real_image.verify()
            if kind == "recording":
                # 以音轨时长判断录音；格式错误仍交给转写流程明确报错。
                duration = None
                try:
                    import av
                    with av.open(str(path)) as container:
                        track = next((s for s in container.streams if s.type == "audio"), None)
                        if track is not None and track.duration is not None and track.time_base is not None:
                            duration = float(track.duration * track.time_base)
                        elif container.duration is not None:
                            duration = container.duration / av.time_base
                except Exception:
                    pass
                if duration is not None and duration > 3600.1:
                    raise HTTPException(422, "音频最长支持1小时，请先分段后再上传")
            now = datetime.now(timezone.utc).isoformat()
            store.media(media_id, kind, str(path), upload.filename or kind, now)
            store.add_memory(str(uuid4()), kind, upload.filename or kind, media_id, now)
            return {"id": media_id, "kind": kind, "bytes": count, "created_at": now}
        except Exception:
            path.unlink(missing_ok=True)
            raise

    @app.get("/api/v1/media/{media_id}/file", dependencies=[Depends(authorized)])
    async def media_file(media_id: str):
        media = store.get_media(media_id)
        if not media:
            raise HTTPException(404, "媒体不存在")
        path = Path(media["path"]).resolve()
        if not path.is_relative_to(settings.data_dir) or not path.is_file():
            raise HTTPException(404, "媒体文件不存在")
        return FileResponse(path)

    @app.get("/api/v1/media", dependencies=[Depends(authorized)])
    async def list_media():
        """列出当前账户媒体，供新设备与服务端资料对齐。"""
        items = []
        for m in store.list_media():
            raw_path = m.get("path") or ""
            ext = Path(raw_path).suffix.lstrip(".") or "bin"
            size = 0
            try:
                size = Path(raw_path).resolve().stat().st_size
            except (OSError, ValueError):
                size = 0
            items.append(
                {
                    "id": m["id"],
                    "kind": m["kind"],
                    "name": m.get("name") or m["id"],
                    "created_at": m.get("created_at") or "",
                    "bytes": size,
                    "ext": ext,
                }
            )
        return {"media": items}
