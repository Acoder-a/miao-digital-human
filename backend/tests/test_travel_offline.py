"""只使用合成测试数据，不连接 MCP、Qwen 或启动 FastAPI 服务。"""
import asyncio
import json
import tempfile
import unittest
import httpx
from datetime import date, timedelta
from unittest.mock import patch, AsyncMock
from pathlib import Path
from types import SimpleNamespace

from miaoban.infra.store import Store
from miaoban.tools.gateway import ToolContext, ToolResult
from miaoban.runtime.policy import PolicyEngine
from miaoban.agents.travel.engines import RouteOptimizationEngine, opening_slot
from miaoban.agents.travel.models import TravelError, TravelPreferences, TravelRequest
from miaoban.agents.travel.provider import BaiduMapsMCPProvider, poi_from
from miaoban.agents.travel.renderer import TravelMapRenderer
from miaoban.agents.travel.service import TravelPlanningSkill


def poi(uid, lng=116.4, lat=39.9):
    return poi_from({"uid": uid, "name": "测试地点" + uid, "location": {"lng": lng, "lat": lat}})


class FakeGateway:
    def __init__(self, response):
        self.response = response
        self.mcp = SimpleNamespace(allowlist={"baidu_maps": object()})
        self.policy = PolicyEngine()
    async def execute(self, *_):
        return ToolResult(True, {"content": [{"type": "text", "text": json.dumps(self.response)}]}, duration_ms=5)


class TravelOfflineTests(unittest.IsolatedAsyncioTestCase):
    async def test_replan_uses_verified_candidates_and_resume_reuses_routes(self):
        candidates = [poi(str(i), 116.4 + i * .001) for i in range(7)]
        candidates[1]["opening_hours"] = "06:00-08:00"
        candidates[4]["opening_hours"] = "06:00-08:00"
        provider = SimpleNamespace(
            search=AsyncMock(side_effect=lambda query, *_: candidates if query == "旅游景点" else []),
            detail=AsyncMock(),
            geocode_city=AsyncMock(return_value=None),
            route=AsyncMock(side_effect=lambda start, end, mode: None if end["id"] == "2" else {
                "mode": mode, "distance_m": 800, "duration_s": 600, "source": "合成地图夹具"}),
            invoke=AsyncMock(side_effect=[TravelError("测试天气故障"), {"result": {"forecasts": []}}]),
        )
        with tempfile.TemporaryDirectory() as root:
            events = AsyncMock()

            def service(account):
                path = Path(root) / account
                settings = SimpleNamespace(data_dir=path, api_key="", travel_font_path="")
                return TravelPlanningSkill(settings, Store(path / "db.sqlite"), None, FakeGateway({}),
                    event_callback=events)

            primary = service("first")
            request = TravelRequest(destination="测试城市", start_date=date.today() + timedelta(days=1),
                budget=1500, days=1)
            context = ToolContext("first", "one")
            with patch("miaoban.agents.travel.service.BaiduMapsMCPProvider", return_value=provider), patch(
                "miaoban.agents.travel.workflow.TravelMapRenderer.render", return_value={"render_version": TravelMapRenderer.version}
            ) as render:
                job = await primary.execute(request, context)
                await primary.running[job.job_id]
                failed = primary.get(job.job_id)
                self.assertEqual(failed["state"], "failed")
                self.assertEqual(failed["failed_stage"], "正在查询天气")
                day = failed["days"][0]
                self.assertEqual([p["id"] for p in day["stops"]], ["0", "3", "5"])
                self.assertEqual([(leg["from_id"], leg["to_id"]) for leg in day["legs"]], [("0", "3"), ("3", "5")])
                self.assertEqual([s["title"] for s in failed["stages"]].count("正在用已检索地点调整行程"), 2)
                self.assertEqual(render.call_count, 0)
                initial_map_calls = (provider.search.await_count, provider.detail.await_count, provider.route.await_count)
                async with primary.checkpoints.session() as saver:
                    cfg = {"configurable": {"thread_id": primary._thread(job.job_id)}}
                    checkpoint = await saver.aget_tuple(cfg)
                    self.assertIsNotNone(checkpoint)
                    self.assertNotIn("测试城市", repr(checkpoint))
                    self.assertNotIn(candidates[0]["name"], repr(checkpoint))
                primary = service("first")
                foreign = service("second")
                with self.assertRaises(KeyError):
                    await foreign.resume(job.job_id, ToolContext("second", "two"))
                self.assertEqual(provider.invoke.await_count, 1)
                await primary.resume(job.job_id, context)
                await primary.running[job.job_id]
                self.assertEqual(primary.get(job.job_id)["state"], "completed")
                self.assertEqual(provider.invoke.await_count, 2)
                self.assertEqual((provider.search.await_count, provider.detail.await_count,
                    provider.route.await_count), initial_map_calls)
                self.assertEqual(render.call_count, 1)
                kinds = [event.args[1] for event in events.await_args_list]
                self.assertEqual(kinds[0], "run_started")
                self.assertEqual(kinds.count("step_retrying"), 2)
                self.assertIn("run_failed", kinds)
                self.assertEqual(kinds[-1], "run_completed")
                self.assertNotIn(candidates[0]["name"], repr(events.await_args_list))
                await primary.delete(job.job_id)
                async with primary.checkpoints.session() as saver:
                    self.assertIsNone(await saver.aget_tuple(cfg))

    async def test_map_resume_skips_succeeded_weather_and_already_rendered_days(self):
        candidates = [poi(str(i), 116.4 + i * .001) for i in range(6)]
        provider = SimpleNamespace(
            search=AsyncMock(side_effect=lambda query, *_: candidates if query == "旅游景点" else []),
            detail=AsyncMock(), geocode_city=AsyncMock(return_value=None),
            route=AsyncMock(side_effect=lambda start, end, mode: {
                "mode": mode, "distance_m": 800, "duration_s": 600, "source": "合成地图夹具"}),
            invoke=AsyncMock(return_value={"result": {"forecasts": []}}),
        )
        renders = []

        def render(plan, day, path, background):
            renders.append(day["day"])
            if renders == [1, 2]:
                raise ValueError("测试绘制失败")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            return {"render_version": TravelMapRenderer.version}

        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            settings = SimpleNamespace(data_dir=path, api_key="", travel_font_path="")
            service = TravelPlanningSkill(settings, Store(path / "db.sqlite"), None, FakeGateway({}))
            request = TravelRequest(destination="测试城市", start_date=date.today() + timedelta(days=1),
                budget=1500, days=2)
            with patch("miaoban.agents.travel.service.BaiduMapsMCPProvider", return_value=provider), patch(
                "miaoban.agents.travel.workflow.TravelMapRenderer.render", side_effect=render
            ), patch.object(service, "scene_background", new_callable=AsyncMock, return_value=None) as scene:
                context = ToolContext("account", "test")
                job = await service.execute(request, context)
                await service.running[job.job_id]
                self.assertEqual(service.get(job.job_id)["failed_stage"], "正在绘制旅行手账地图")
                await service.resume(job.job_id, context)
                await service.running[job.job_id]
                self.assertEqual(service.get(job.job_id)["state"], "completed")
                self.assertEqual(renders, [1, 2, 2])
                self.assertEqual(provider.invoke.await_count, 1)
                scene.assert_awaited_once()

    async def test_intercity_uses_selected_date_without_exposing_key(self):
        seen = []
        def respond(request):
            seen.append(request)
            return httpx.Response(200, json={"status": 0, "result": {"routes": []}})
        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        audit = []
        from miaoban.tools.gateway import ToolContext, ToolGateway
        from miaoban.tools.registry import SkillRegistry
        from types import SimpleNamespace
        gateway = ToolGateway(SkillRegistry(), SimpleNamespace(allowlist={"baidu_maps": object()}))
        provider = BaiduMapsMCPProvider(gateway, ToolContext("alice", "plan"), audit, lambda: None,
                                        api_key="private-test-key")
        with patch("miaoban.agents.travel.provider.httpx.AsyncClient", return_value=client):
            provider.context = ToolContext("", "no-account")
            with self.assertRaises(TravelError):
                await provider._intercity_request(poi("a"), poi("b"), "2026-10-31", "飞机")
            self.assertEqual(seen, [])
            provider.context = ToolContext("alice", "plan")
            await provider._intercity_request(poi("a"), poi("b"), "2026-10-31", "飞机")
        self.assertEqual(seen[0].url.path, "/direction/v2/transit")
        self.assertEqual(seen[0].url.params["departure_date"], "20261031")
        self.assertEqual(seen[0].url.params["trans_type_intercity"], "1")
        self.assertNotIn("private-test-key", json.dumps(audit))
        self.assertTrue(audit[-1]["success"])

    async def test_flight_options_keep_dates_and_reject_train_fallback(self):
        provider = BaiduMapsMCPProvider(None, None, [], lambda: None)
        provider.geocode_city = AsyncMock(return_value=poi("a"))
        def route(kind, price, name):
            return {"distance": 2000, "duration": 1000, "price": price,
                "steps": [{"schemes": [{"vehicle_info": {"type": kind, "detail": {
                    "name": name, "departure_time": "021:05", "arrive_time": "100:40",
                    "start_info": {"start_time": "2026-10-31 21:05:00"},
                    "end_info": {"end_time": "2026-11-01 00:40:00"}}}}]}]}
        provider._intercity_request = AsyncMock(return_value={"status": 0, "result": {
            "routes": [route(2, 1400, "A"), route(1, 200, "G1"), route(2, 1200, "B")]}})
        result = await provider.intercity("石家庄", "三亚", "2026-10-31", "飞机")
        self.assertEqual([o["price"] for o in result["options"]], [1200, 1400])
        segment = result["options"][0]["segments"][0]
        self.assertEqual(segment["departure_time"], "2026-10-31 21:05:00")
        self.assertEqual(segment["arrive_time"], "2026-11-01 00:40:00")
        self.assertEqual(result["price_kind"], "map_reference")

    async def test_intercity_fields_survive_request_extraction(self):
        # 景点检索之后就会访问这两个字段；覆盖旧表单及新版跨城表单。
        with tempfile.TemporaryDirectory() as root:
            service = TravelPlanningSkill(SimpleNamespace(api_key=""),
                Store(Path(root)/"db.sqlite"), None, None)
            for extra in ({}, {"origin": "北京", "transport_mode": "高铁/火车"}):
                request = TravelRequest(destination="上海", start_date="2026-10-24",
                    budget=2000, days=3, people=2, **extra)
                preferences = TravelPreferences.model_validate(await service.extract(request))
                self.assertEqual(preferences.origin, extra.get("origin"))
                self.assertEqual(preferences.transport_mode, extra.get("transport_mode", "智能选择"))

    async def test_failed_task_reports_terminal_state_and_safe_diagnostics(self):
        with tempfile.TemporaryDirectory() as root:
            service = TravelPlanningSkill(SimpleNamespace(api_key=""),
                Store(Path(root)/"db.sqlite"), None, None)
            async def broken(*_):
                raise AttributeError("private-provider-token-must-not-leak")
            service.build = broken
            plan = {"id": "failed-plan", "state": "running", "stage": "正在搜索真实景点"}
            with self.assertLogs("miaoban.agents.travel.service", level="ERROR") as logs:
                await service.run(plan, TravelRequest(), None)
            saved = service.get(plan["id"])
            self.assertEqual(saved["state"], "failed")
            self.assertEqual(saved["stage"], "规划暂未完成")
            self.assertEqual(saved["failed_stage"], "正在搜索真实景点")
            self.assertEqual(saved["failure_code"], "AttributeError")
            self.assertNotIn("private-provider-token", json.dumps(saved) + str(logs.output))

    async def test_real_coordinate_required(self):
        self.assertIsNone(poi_from({"name": "缺坐标", "uid": "1"}))
        self.assertIsNone(poi_from({"name": "错误坐标", "uid": "1", "location": {"lat": 999, "lng": 116}}))
        self.assertEqual(poi("1")["crs"], "BD09")
        self.assertIn("coord_type=bd09ll", poi("1")["map_url"])

    async def test_provider_records_real_failure_status(self):
        audit = []
        provider = BaiduMapsMCPProvider(FakeGateway({"status": 302}), ToolContext("a", "b"), audit, lambda: None)
        with self.assertRaises(TravelError):
            await provider.search("公园", "北京")
        self.assertFalse(audit[0]["success"])

    async def test_route_uses_api_distance_not_line_distance(self):
        class FakeRoutes:
            async def route(self, a, b, mode):
                return {"mode": mode, "distance_m": {"walking": 1512, "transit": 4200, "driving": 3000}[mode],
                    "duration_s": {"walking": 900, "transit": 1400, "driving": 600}[mode]}
        result = await RouteOptimizationEngine(FakeRoutes()).compare(poi("a"), poi("b", 116.405))
        self.assertEqual(result["recommended"]["distance_m"], 1512)
        self.assertEqual(len(result["alternatives"]), 3)

    async def test_no_routes_is_not_fabricated(self):
        class NoRoutes:
            async def route(self, *args):
                return None
        with self.assertRaises(TravelError):
            await RouteOptimizationEngine(NoRoutes()).compare(poi("a"), poi("b"))

    async def test_opening_time_and_grouping(self):
        self.assertEqual(opening_slot("10:00-18:00", 9*60, 90)[0], 10*60)
        self.assertIsNone(opening_slot("10:00-12:00", 11*60, 90)[0])
        self.assertIn("特殊条件", opening_slot("周一闭馆，10:00-18:00", 9*60, 90)[1])
        groups = RouteOptimizationEngine.group([poi(str(i), 116.4+i*.01) for i in range(6)], 3, True)
        self.assertEqual([len(g) for g in groups], [2, 2, 2])

    async def test_accounts_do_not_share_history(self):
        with tempfile.TemporaryDirectory() as root:
            services = []
            for account in ("a", "b"):
                directory = Path(root) / account
                settings = SimpleNamespace(data_dir=directory, travel_font_path="", api_key="")
                services.append(TravelPlanningSkill(settings, Store(directory / "db.sqlite"), None, None))
            services[0].save({"id": "p", "state": "completed", "request": {}, "days": []})
            self.assertEqual(len(services[0].history()), 1)
            self.assertEqual(services[1].history(), [])
            with self.assertRaises(KeyError):
                services[1].get("p")
            await services[0].delete("p")
            self.assertEqual(services[0].history(), [])

    async def test_cancelled_task_persists(self):
        with tempfile.TemporaryDirectory() as root:
            settings = SimpleNamespace(data_dir=Path(root), travel_font_path="", api_key="")
            service = TravelPlanningSkill(settings, Store(Path(root)/"db.sqlite"), None, None)
            async def paused(*_):
                await asyncio.sleep(30)
            service.build = paused
            plan = {"id": "p", "state": "queued", "days": []}
            service.save(plan)
            task = asyncio.create_task(service.run(plan, TravelRequest(), None))
            service.running["p"] = task
            await asyncio.sleep(0)
            await service.cancel("p")
            self.assertEqual(service.get("p")["state"], "cancelled")

    async def test_renderer_marks_schematic_and_preserves_order(self):
        with tempfile.TemporaryDirectory() as root:
            renderer = TravelMapRenderer()
            try:
                renderer.font(20)
            except ValueError:
                self.skipTest("未安装中文字体，请设置字体后人工检查图片")
            a, b = poi("A", 116.3), poi("B", 116.5)
            day = {"day": 1, "date": "2026-11-01", "stops": [a, b], "legs": [{"from_id": "A", "to_id": "B",
                "recommended": {"mode": "walking", "distance_m": 25000, "duration_s": 20000, "geometry": []}}]}
            path = Path(root)/"map.png"
            result = renderer.render({"requirements": {"destination": "测试城市"}, "hotels": []}, day, path)
            self.assertTrue(path.is_file())
            self.assertTrue(result["schematic"])
            self.assertEqual(result["render_version"], TravelMapRenderer.version)
            self.assertLess(result["markers"][0]["x"], result["markers"][1]["x"])

    async def test_renderer_keeps_route_data_over_scenic_background(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            scene = Path(root) / "scene.png"
            Image.new("RGB", (800, 500), "#F3BB8E").save(scene)
            a, b = poi("A", 116.3), poi("B", 116.5)
            day = {"day": 1, "date": "2026-11-01", "stops": [a, b],
                   "legs": [{"from_id": "A", "to_id": "B", "recommended":
                       {"mode": "transit", "distance_m": 3200, "duration_s": 1200,
                        "price": 2, "geometry": []}}]}
            try:
                result = TravelMapRenderer().render(
                    {"requirements": {"destination": "测试城市"}, "hotels": []}, day,
                    Path(root) / "map.png", scene)
            except ValueError as exc:
                if "中文字体" in str(exc):
                    self.skipTest("未安装中文字体")
                raise
            self.assertTrue(result["scenic_background"])
            self.assertEqual([pin["id"] for pin in result["markers"]], ["A", "B"])

    async def test_generated_scene_rejects_detected_text_and_ocr_failure(self):
        from unittest.mock import patch
        from subprocess import CompletedProcess, CalledProcessError
        with patch("miaoban.agents.travel.service.subprocess.run",
                   return_value=CompletedProcess([], 0, "some unwanted label", "")):
            self.assertTrue(TravelPlanningSkill._scene_has_text(Path("scene.png")))
        with patch("miaoban.agents.travel.service.subprocess.run",
                   return_value=CompletedProcess([], 0, "", "")):
            self.assertFalse(TravelPlanningSkill._scene_has_text(Path("scene.png")))
        with patch("miaoban.agents.travel.service.subprocess.run", side_effect=CalledProcessError(1, [])):
            self.assertTrue(TravelPlanningSkill._scene_has_text(Path("scene.png")))

    async def test_map_uses_distinct_landmark_art_and_separates_coincident_pins(self):
        renderer = TravelMapRenderer()
        self.assertEqual(renderer._landmark_kind("桂林象鼻山"), "elephant_hill")
        self.assertEqual(renderer._landmark_kind("西湖"), "water")
        with tempfile.TemporaryDirectory() as root:
            try:
                renderer.font(20)
            except ValueError:
                self.skipTest("未安装中文字体，请设置字体后人工检查图片")
            points = [poi(str(i), 116.4, 39.9) for i in range(4)]
            day = {"day": 1, "date": "2026-11-01", "stops": points, "legs": []}
            result = renderer.render({"requirements": {"destination": "测试城市"}, "hotels": []},
                day, Path(root)/"coincident-map.png")
            coords = [(pin["x"], pin["y"]) for pin in result["markers"]]
            for index, (x, y) in enumerate(coords):
                for other_x, other_y in coords[index+1:]:
                    self.assertGreater(((x-other_x)**2+(y-other_y)**2)**.5, .04)


if __name__ == "__main__":
    unittest.main()
