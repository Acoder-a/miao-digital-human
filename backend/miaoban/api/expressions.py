import json
from pathlib import Path

from fastapi import Depends

from miaoban.agents import Context


def register_expressions(app, audio, authorized, image, llm, manager, settings, store, tools):
    @app.get("/api/v1/expressions", dependencies=[Depends(authorized)])
    async def expressions():
        path = Path(__file__).parents[3] / "miaoban_app" / "assets" / "emotes" / "catalog.json"
        return {"catalog": json.loads(path.read_text(encoding="utf-8")) if path.exists() else [],
                "states": manager.get("expression").events}

    @app.post("/api/v1/expressions/play", dependencies=[Depends(authorized)])
    async def play(event: str):
        return await manager.get("expression").execute("event", {"event": event},
            Context(settings, store, llm, image, audio, tools, "manual"))
