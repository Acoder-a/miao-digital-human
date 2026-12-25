"""旅行 API 沿用主应用鉴权与账户上下文，不公开地图密钥或内部文件路径。"""
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from miaoban.agents.travel.catalog import TravelSpotCatalog
from miaoban.agents.travel.models import TravelError, TravelRequest
from miaoban.agents.travel.renderer import TravelMapRenderer
from miaoban.runtime.lifecycle import HarnessEvent
from miaoban.tools.gateway import ToolContext


class _CheckinBody(BaseModel):
    note: str = Field(default="", max_length=300)


def travel_router(current_runtime, authorized):
    router = APIRouter(prefix="/api/v1/travel", tags=["travel"], dependencies=[Depends(authorized)])
    catalog_cache: dict[str, TravelSpotCatalog] = {}

    def current():
        runtime = current_runtime()
        if runtime is None:
            raise HTTPException(401, "请先登录")
        return runtime

    def catalog() -> TravelSpotCatalog:
        rt = current()
        db_path = rt.settings.data_dir.parent / "travel_catalog.db"
        key = str(db_path)
        if key not in catalog_cache:
            catalog_cache[key] = TravelSpotCatalog(
                db_path=db_path,
                baidu_ak=getattr(rt.settings, "baidu_maps_api_key", ""),
            )
        else:
            catalog_cache[key].baidu_ak = getattr(rt.settings, "baidu_maps_api_key", "")
        return catalog_cache[key]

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

    @router.get("/plans/{plan_id}/route-guide")
    async def route_guide(plan_id: str, day: int = 1, mode: str = "walking"):
        get(plan_id)
        rt = current()
        try:
            return await rt.travel.route_guide(
                plan_id,
                day,
                mode,
                ToolContext(rt.username, f"route-guide-{plan_id}-{day}-{mode}"),
            )
        except TravelError as exc:
            raise HTTPException(422, str(exc)) from None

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

    @router.get("/spots/filters")
    async def spot_filters():
        return catalog().filters()

    @router.get("/spots")
    async def list_spots(
        keyword: str = "",
        city: str = "",
        category: str = "",
        page: int = Query(1, ge=1),
        page_size: int = Query(24, ge=1, le=100),
    ):
        rt = current()
        return catalog().list_spots(
            keyword=keyword, city=city, category=category,
            page=page, page_size=page_size, username=rt.username,
        )

    @router.get("/rankings")
    async def rankings(
        city: str = "",
        category: str = "",
        limit: int = Query(20, ge=3, le=50),
    ):
        rt = current()
        return catalog().rankings(city=city, category=category, limit=limit, username=rt.username)

    @router.get("/spots/{spot_id}/cover")
    async def spot_cover(spot_id: int):
        path = await catalog().get_spot_cover_path(spot_id)
        if path is None or not path.is_file():
            raise HTTPException(404, "景点实景封面暂不可用")
        return FileResponse(
            path,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @router.get("/spots/{spot_id}/detail")
    async def spot_detail(spot_id: int, mode: str = Query("walking")):
        rt = current()
        try:
            return await catalog().spot_detail(spot_id, rt.username, mode=mode)
        except KeyError:
            raise HTTPException(404, "景点不存在") from None

    @router.get("/spots/{spot_id}/route-mcp")
    async def spot_route_mcp(
        spot_id: int,
        route_id: str = Query(""),
        mode: str = Query("walking"),
    ):
        try:
            return await catalog().spot_route_mcp(spot_id, route_id=route_id, mode=mode)
        except KeyError:
            raise HTTPException(404, "景点不存在") from None

    @router.post("/spots/{spot_id}/favorite")
    async def toggle_favorite(spot_id: int):
        rt = current()
        try:
            return catalog().toggle_favorite(spot_id, rt.username)
        except KeyError:
            raise HTTPException(404, "景点不存在") from None

    @router.post("/spots/{spot_id}/checkin")
    async def checkin_spot(spot_id: int, body: _CheckinBody):
        rt = current()
        try:
            return catalog().add_checkin(spot_id, rt.username, body.note)
        except KeyError:
            raise HTTPException(404, "景点不存在") from None

    @router.get("/me/space")
    async def user_travel_space():
        rt = current()
        space = catalog().user_space(rt.username)
        plans = rt.travel.history()
        space["plans"] = plans[:20]
        space["stats"]["plan_count"] = len(plans)
        return space

    return router
