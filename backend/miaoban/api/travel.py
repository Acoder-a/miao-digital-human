"""旅行 API 沿用主应用鉴权与账户上下文，不公开地图密钥或内部文件路径。"""
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from miaoban.agents.travel.models import TravelError, TravelRequest
from miaoban.agents.travel.renderer import TravelMapRenderer
from miaoban.runtime.lifecycle import HarnessEvent
from miaoban.tools.gateway import ToolContext


def travel_router(current_runtime, authorized):
    router = APIRouter(prefix="/api/v1/travel", tags=["travel"], dependencies=[Depends(authorized)])

    def current():
        runtime = current_runtime()
        if runtime is None:
            raise HTTPException(401, "请先登录")
        return runtime

    def get(plan_id):
        try:
            return current().travel.get(plan_id)
        except KeyError:
            raise HTTPException(404, "旅行计划不存在") from None

    @router.get("/capabilities")
    async def capabilities():
        rt = current()
        return {"maps_configured": bool(rt.settings.baidu_maps_api_key),
            "qwen_configured": bool(rt.settings.api_key), "max_days": 7,
            "price_data": False, "reference_transport_data": bool(rt.settings.baidu_maps_api_key),
            "live_ticket_inventory": False, "coordinate_system": "BD09"}

    @router.post("/requirements")
    async def extract(request: TravelRequest):
        try:
            return await current().travel.extract(request)
        except TravelError as exc:
            raise HTTPException(422, str(exc)) from None

    @router.get("/plans")
    async def history():
        return {"items": current().travel.history()}

    @router.post("/plans", status_code=202)
    async def start(request: TravelRequest):
        rt = current()
        session = "travel-" + str(uuid4())
        # 明确表单操作仍进入 Harness，再通过统一网关分发 Native Skill。
        event = HarnessEvent(rt.username, session, "旅行规划：" + (request.text or request.destination or "旅行")[:230],
            request.model_dump(mode="json"))
        response = await rt.harness.handle(event, ToolContext(rt.username, session, confirmed=True), requested_route="travel_plan")
        plan_id = response.result.get("job_id")
        if not plan_id:
            raise HTTPException(422, response.message)
        plan = rt.travel.get(plan_id)
        # 不覆写正在运行任务的数据；决策元信息由独立返回字段交付。
        return {"id": plan_id, "state": plan["state"], "decision_provider": response.provider}

    @router.get("/plans/{plan_id}")
    async def detail(plan_id: str):
        return get(plan_id)

    @router.post("/plans/{plan_id}/cancel")
    async def cancel(plan_id: str):
        get(plan_id)
        return await current().travel.cancel(plan_id)

    @router.post("/plans/{plan_id}/transport/refresh")
    async def refresh_transport(plan_id: str):
        get(plan_id)
        try:
            rt = current()
            return await rt.travel.refresh_transport(plan_id,
                ToolContext(rt.username, "transport-" + plan_id))
        except TravelError as exc:
            raise HTTPException(422, str(exc)) from None

    @router.post("/plans/{plan_id}/retry", status_code=202)
    async def retry(plan_id: str):
        plan = get(plan_id)
        if plan["state"] not in {"failed", "cancelled", "completed"}:
            raise HTTPException(409, "请先完成或取消当前规划")
        return await start(TravelRequest.model_validate(plan["request"]))

    @router.post("/plans/{plan_id}/resume", status_code=202)
    async def resume(plan_id: str):
        get(plan_id)
        rt = current()
        try:
            plan = await rt.travel.resume(plan_id, ToolContext(rt.username, "travel-resume-" + plan_id))
        except TravelError as exc:
            raise HTTPException(409, str(exc)) from None
        return {"id": plan_id, "state": plan["state"]}

    @router.delete("/plans/{plan_id}")
    async def delete(plan_id: str):
        get(plan_id)
        await current().travel.delete(plan_id)
        return {"deleted": True}

    @router.get("/plans/{plan_id}/maps/{day}.png")
    async def image(plan_id: str, day: int):
        plan = get(plan_id)
        item = next((d for d in plan["days"] if d["day"] == day and d.get("map")), None)
        if not item:
            raise HTTPException(404, "当日地图尚未生成，可在行程详情查看原因")
        rt = current()
        path = rt.travel.map_path(plan_id, day)
        if item["map"].get("render_version") != TravelMapRenderer.version or not path.is_file():
            try:
                path = await rt.travel.ensure_map(plan, item)
            except ValueError as exc:
                raise HTTPException(503, str(exc)) from None
        if not path.is_file():
            raise HTTPException(404, "地图文件已丢失，请重新生成")
        return FileResponse(path, media_type="image/png", filename=f"miaotravel-day-{day}.png")

    return router
