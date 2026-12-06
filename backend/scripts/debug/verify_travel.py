"""喵伴旅行离线验证脚本：不调用地图 API、不调用收费模型、不启动服务。

默认执行全部离线检查（语法/依赖/AK 卫生/模型校验/引擎逻辑/地图渲染）。
加 --online 才会真实连百度 MCP 做 tools/list（消耗配额，默认不执行）。

用法（后端运行环境的 Python）：
    python scripts/debug/verify_travel.py            # 全部离线检查
    python scripts/debug/verify_travel.py --online   # 额外真实 tools/list 核对工具名
"""
from __future__ import annotations

import argparse
import asyncio
import py_compile
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT
APP = ROOT.parent / "miaoban_app"

results: list[tuple[bool, str]] = []


def check(ok: bool, name: str, detail: str = "") -> bool:
    results.append((ok, name + (f" — {detail}" if detail else "")))
    return ok


def compile_check() -> None:
    package = ROOT / "miaoban"
    files = sorted((package / "agents" / "travel").glob("*.py"))
    files += [package / name for name in ("api/app.py", "api/travel.py",
                                           "infra/config.py", "models/llm.py")]
    for path in files:
        try:
            py_compile.compile(str(path), doraise=True)
            check(True, f"语法编译 {path.name}")
        except py_compile.PyCompileError as exc:
            check(False, f"语法编译 {path.name}", str(exc)[:200])


def dependency_check() -> None:
    import importlib.util
    for module, min_hint in (("mcp", "requirements.txt 已声明 mcp>=1.28"),
                             ("PIL", "地图渲染需要 Pillow"),
                             ("pydantic", ""), ("fastapi", ""), ("httpx", "")):
        spec = importlib.util.find_spec(module)
        check(spec is not None, f"依赖 {module}",
              "已安装" if spec else f"未安装（{min_hint}；pip install {module}）")
    # SDK 传输使用延迟导入；此处提前暴露安装问题，避免运行期才失败。
    try:
        from mcp.client.streamable_http import streamablehttp_client  # noqa: F401
        check(True, "mcp streamable_http 客户端可导入")
    except Exception as exc:  # noqa: BLE001
        check(False, "mcp streamable_http 客户端可导入", str(exc)[:160])


def ak_hygiene_check() -> None:
    from miaoban.infra.config import Settings  # noqa: PLC0415
    settings = Settings.from_env()
    key = settings.baidu_maps_api_key
    check(bool(key), "后端 .env 已配置 BAIDU_MAPS_API_KEY")
    if not key:
        return
    patterns = [ROOT, APP]
    offenders: list[str] = []
    for base in patterns:
        for ext in ("*.py", "*.dart", "*.yaml", "*.json"):
            for file in base.rglob(ext):
                parts = {"node_modules", "build", ".dart_tool", "__pycache__",
                         "vendor", "verdure-emo-studio", ".workbuddy", "dist"}
                if parts & set(file.parts):
                    continue
                try:
                    if key in file.read_text(encoding="utf-8", errors="ignore"):
                        offenders.append(str(file.relative_to(ROOT.parent)))
                except OSError:
                    continue
    check(not offenders, "AK 未硬编码进任何源码",
          "泄露于: " + ", ".join(offenders[:5]) if offenders else "仅存在于后端 .env")


def schema_check() -> None:
    from pydantic import ValidationError
    from miaoban.agents.travel.models import TravelRequest, TravelPreferences
    ok = TravelRequest(text="成都三天 预算2000", days=3, budget=2000)
    check(ok.days == 3, "TravelRequest 解析常规表单")
    try:
        TravelRequest(days=0)
        check(False, "TravelRequest 拒绝非法天数")
    except ValidationError:
        check(True, "TravelRequest 拒绝非法天数")
    complete = TravelPreferences(destination="成都", start_date="2026-11-01",
                                 days=3, budget=2000)
    check(complete.people == 1, "TravelPreferences 提供默认人数")
    try:
        TravelPreferences(destination="", start_date="2026-11-01", budget=1)
        check(False, "TravelPreferences 拒绝空目的地")
    except ValidationError:
        check(True, "TravelPreferences 拒绝空目的地")


def engines_check() -> None:
    from miaoban.agents.travel.engines import (HotelRecommendationEngine,
                                        RouteOptimizationEngine, opening_slot)
    from miaoban.agents.travel.models import TravelError
    from miaoban.agents.travel.provider import proximity

    arrival, note = opening_slot("09:00-17:00", 8 * 60, 90)
    check(arrival == 9 * 60, "opening_slot 顺延到开门时间", note)
    late, note = opening_slot("08:00-10:00", 9 * 60, 180)
    check(late is None, "opening_slot 拒绝营业时段内完不成的安排", note)
    free, note = opening_slot("", 10 * 60, 90)
    check(free == 10 * 60 and "缺失" in note, "opening_slot 对缺失时间不编造")

    def poi(pid, lng, lat, name=None):
        return {"id": pid, "name": name or pid, "lat": lat, "lng": lng}

    pois = [poi("a", 104.06, 30.65), poi("b", 104.065, 30.652),
            poi("c", 104.07, 30.655), poi("d", 104.30, 30.90),
            poi("e", 104.31, 30.91), poi("f", 104.32, 30.92)]
    groups = RouteOptimizationEngine.group(pois, 2)
    check(len(groups) == 2, "RouteOptimizationEngine 按天数分组")
    check({p["id"] for p in groups[0]} == {"a", "b", "c"},
          "邻近景点聚到同一天", str([p["id"] for p in groups[0]]))

    class FakeProvider:
        async def search(self, query, city, near=None):
            return [{"id": f"hotel-{query}", "name": f"{city}测试酒店",
                     "lat": near["lat"] + 0.001, "lng": near["lng"] + 0.001}]

        async def route(self, start, end, mode):
            if mode == "walking" and proximity(start, end) < 1e-4:
                return {"mode": mode, "distance_m": 800, "duration_s": 600,
                        "instructions": [], "geometry": [], "crs": "BD09",
                        "price": None, "source": "test", "fetched_at": ""}
            if mode == "transit":
                return {"mode": mode, "distance_m": 9000, "duration_s": 2400,
                        "instructions": [], "geometry": [], "crs": "BD09",
                        "price": "5", "source": "test", "fetched_at": ""}
            if mode == "driving":
                return {"mode": mode, "distance_m": 8500, "duration_s": 1200,
                        "instructions": [], "geometry": [], "crs": "BD09",
                        "price": None, "source": "test", "fetched_at": ""}
            return None

    engine = RouteOptimizationEngine(FakeProvider())
    leg = asyncio.run(engine.compare(pois[0], pois[1], economical=True))
    check(leg["recommended"]["mode"] == "walking",
          "短距离优先步行", leg["reason"])
    check(len(leg["alternatives"]) == 3 and not leg["unavailable"],
          "短距离三种交通方式齐全并含备选")
    far = poi("z", 104.50, 31.10)
    leg = asyncio.run(engine.compare(pois[0], far, economical=False))
    check(leg["recommended"]["mode"] in ("transit", "driving"),
          "长距离不推荐步行", leg["reason"])
    check(any(u["mode"] == "walking" for u in leg["unavailable"]),
          "长距离步行无可用路线时明确标注")

    async def broken(start, end, mode):
        # 真实 provider 会把底层异常包装成 TravelError，再交引擎兜底。
        if mode == "driving":
            raise TravelError("地图工具调用失败")
        return None

    class DeadProvider:
        async def route(self, start, end, mode):
            return await broken(start, end, mode)

    dead = RouteOptimizationEngine(DeadProvider())
    try:
        asyncio.run(dead.compare(pois[0], pois[1]))
        check(False, "全部路线失败时给出明确错误")
    except Exception as exc:  # noqa: BLE001
        check("真实路线" in str(exc), "全部路线失败时给出明确错误", str(exc)[:80])

    hotel_engine = HotelRecommendationEngine(FakeProvider(), engine)
    requirements = type("R", (), {"destination": "成都", "hotel_budget": 300})()
    days = [{"day": 1, "stops": [pois[0]], "legs": [], "notes": []},
            {"day": 2, "stops": [pois[3]], "legs": [], "notes": []}]
    hotels = asyncio.run(hotel_engine.recommend(requirements, days))
    check(bool(hotels) and hotels[0]["price"] is None,
          "酒店候选保留位置推荐且不编造价格")
    check(all("price_note" in h for h in hotels), "酒店卡片标注须向订房平台核实")


def renderer_check() -> None:
    from miaoban.agents.travel.renderer import TravelMapRenderer
    plan = {"requirements": {"destination": "测试市"}, "hotels": [
        {"id": "h1", "name": "手账酒店", "lat": 30.653, "lng": 104.063}]}
    day = {"day": 1, "date": "2026-11-01", "stops": [
        {"id": "a", "name": "人民公园", "lat": 30.65, "lng": 104.06},
        {"id": "b", "name": "博物馆", "lat": 30.66, "lng": 104.07}],
        "legs": [{"from_id": "a", "to_id": "b",
                  "recommended": {"mode": "transit", "distance_m": 4200,
                                  "duration_s": 1500, "geometry": []}}],
        "notes": []}
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "day-1.png"
        meta = TravelMapRenderer().render(plan, day, output)
        check(output.is_file() and output.stat().st_size > 10000,
              "离线渲染生成手账地图 PNG", f"{output.stat().st_size} bytes")
        check(meta["schematic"] is True and meta["crs"] == "BD09",
              "渲染标注为 BD09 路线示意图")
        check(len(meta["markers"]) == 3, "标记含 2 景点 + 1 酒店")
    try:
        TravelMapRenderer().render(plan, {**day, "stops": []}, Path(tmp) / "x.png")
        check(False, "空行程拒绝渲染")
    except ValueError:
        check(True, "空行程拒绝渲染")


def routes_check() -> None:
    from miaoban.api.travel import travel_router
    router = travel_router(lambda: None, lambda: None)
    paths = {route.path for route in router.routes}
    expected = {"/api/v1/travel/capabilities", "/api/v1/travel/requirements",
                "/api/v1/travel/plans", "/api/v1/travel/plans/{plan_id}",
                "/api/v1/travel/plans/{plan_id}/cancel",
                "/api/v1/travel/plans/{plan_id}/retry",
                "/api/v1/travel/plans/{plan_id}/maps/{day}.png"}
    missing = expected - paths
    check(not missing, "旅行 API 路由完整", "缺少 " + str(missing) if missing else str(len(paths)) + " 条路由")
    delete_exists = any("DELETE" in getattr(r, "methods", set()) for r in router.routes)
    check(delete_exists, "删除行程接口存在")


def flutter_check() -> None:
    page = APP / "lib" / "features" / "travel" / "travel_pages.dart"
    text = page.read_text(encoding="utf-8")
    for widget in ("TravelHomePage", "TravelHistoryPage", "TravelDetailPage", "TravelMapPage"):
        check(f"class {widget}" in text, f"Flutter 组件 {widget}")
    for marker in ("SnackBar", "CircularProgressIndicator", "cancel"):
        check(marker in text, f"Flutter 状态处理含 {marker}")
    app_routes = (APP / "lib" / "app" / "app.dart").read_text(encoding="utf-8")
    for route in ("/travel", "/travel/history", "/travel/plan/:id", "/travel/plan/:id/map"):
        check(route in app_routes, f"路由 {route} 已注册")


async def online_tools_check(key: str) -> None:
    """真实连百度 MCP：tools/list 核对工具名（消耗少量配额，需 --online）。"""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    from miaoban.agents.travel.provider import TOOLS

    url = "https://mcp.map.baidu.com/mcp?ak=" + key
    async with streamablehttp_client(url, timeout=30) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = {tool.name for tool in listed.tools}
    missing = {t for t in TOOLS if t not in names and t != "map_directions_matrix"}
    check(not missing, "百度 MCP 实际工具覆盖白名单",
          ("缺失 " + str(missing) if missing else "官方返回 " + str(sorted(names))[:200]))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true",
                        help="额外真实调用百度 MCP tools/list（消耗配额）")
    options = parser.parse_args()

    sys.path.insert(0, str(BACKEND))
    compile_check()
    dependency_check()
    from miaoban.infra.config import Settings
    settings = Settings.from_env()
    ak_hygiene_check()
    schema_check()
    engines_check()
    renderer_check()
    routes_check()
    flutter_check()
    if options.online:
        if settings.baidu_maps_api_key:
            asyncio.run(online_tools_check(settings.baidu_maps_api_key))
        else:
            check(False, "--online 需要先配置 BAIDU_MAPS_API_KEY")

    passed = sum(1 for ok, _ in results if ok)
    print()
    for ok, name in results:
        print(("  PASS  " if ok else "  FAIL  ") + name)
    print(f"\n通过 {passed}/{len(results)} 项离线验证"
          + ("（含在线 tools/list）" if options.online else "；未调用任何地图/模型接口"))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
