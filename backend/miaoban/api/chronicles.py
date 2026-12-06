
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse

from miaoban.agents.chronicle import ChronicleRequest, chronicle_path


def register_chronicles(app, authorized, settings, store, submit):
    @app.post("/api/v1/chronicles/generate", status_code=202, dependencies=[Depends(authorized)])
    async def generate_chronicle(request: ChronicleRequest):
        return submit("chronicle", request.model_dump(mode="json"))

    @app.get("/api/v1/chronicles/{job_id}", dependencies=[Depends(authorized)])
    async def get_chronicle(job_id: str):
        value = store.job(job_id)
        if not value or value.kind != "chronicle":
            raise HTTPException(404, "生活手账不存在")
        return {"id": value.id, "state": value.state, "progress": value.progress,
                "result": value.result, "error": value.error}

    @app.get("/api/v1/chronicles/{job_id}/file", dependencies=[Depends(authorized)])
    async def download_chronicle(job_id: str):
        value = store.job(job_id)
        if not value or value.kind != "chronicle" or value.state != "succeeded":
            raise HTTPException(404, "生活手账文件尚不可用")
        path = chronicle_path(settings.data_dir, value.id)
        if not path.is_file():
            raise HTTPException(404, "生活手账文件不存在")
        return FileResponse(path, filename="喵伴生活手账.docx",
                            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
