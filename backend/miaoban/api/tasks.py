from fastapi import Depends, HTTPException

from miaoban.runtime.state import ExtractRequest, SearchRequest


def register_tasks(app, authorized, store, submit):
    @app.post("/api/v1/tasks/extract", dependencies=[Depends(authorized)])
    async def extract(request: ExtractRequest):
        return submit("extract", request.model_dump())

    @app.post("/api/v1/tasks/{task_id}/confirm", dependencies=[Depends(authorized)])
    async def confirm(task_id: str):
        value = store.suggestion(task_id)
        if not value:
            raise HTTPException(404, "任务建议不存在")
        store.confirm_suggestion(task_id)
        return {"id": task_id, "status": "confirmed", "task": value["data"]}

    @app.get("/api/v1/tasks", dependencies=[Depends(authorized)])
    async def tasks():
        return store.suggestions()

    @app.post("/api/v1/memories/search", dependencies=[Depends(authorized)])
    async def search(request: SearchRequest):
        return submit("memory", request.model_dump())
