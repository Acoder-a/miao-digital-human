import asyncio
from pathlib import Path

from fastapi import Depends, HTTPException


def register_account(app, authorized, companion, runtime_context, scheduler, settings, store):
    @app.get("/api/v1/usage", dependencies=[Depends(authorized)])
    async def usage():
        return store.usage_summary()

    @app.delete("/api/v1/data", dependencies=[Depends(authorized)])
    async def clear_data(confirm: str):
        if confirm != "DELETE_MY_DATA":
            raise HTTPException(400, "需要明确的清理确认")
        current = runtime_context.get()
        if current is not None:
            await current.travel.clear()
        active = list(scheduler.running.values())
        for task in active:
            task.cancel()
        if active:
            await asyncio.gather(*active, return_exceptions=True)
        for folder in (settings.data_dir / "uploads", settings.data_dir / "generated"):
            if folder.is_dir():
                for file in folder.rglob("*"):
                    if file.is_file() and file.resolve().is_relative_to(settings.data_dir):
                        file.unlink()
        removed = companion.clear()
        store.clear_data()
        if current is not None:
            await current.scheduler.checkpoints.clear()
            current.scheduler.journal.clear()
        for raw in removed:
            path = Path(raw).resolve()
            if path.is_relative_to(settings.data_dir.resolve()):
                path.unlink(missing_ok=True)
        return {"status": "cleared", "backups_preserved": True}
