"""百度官方 MCP 适配器。参数依据官方源码，运行时再由 tools/list 校验。"""
import json
import math
import re
import logging
import time
import httpx
from datetime import date
from datetime import datetime, timezone
from urllib.parse import urlencode

from miaoban.tools.mcp import MCPServerConfig
from miaoban.agents.travel.models import TravelError

TOOLS = frozenset({"map_geocode", "map_reverse_geocode", "map_search_places",
    "map_place_details", "map_directions", "map_directions_matrix", "map_weather"})


class _MapLogFilter(logging.Filter):
    """SDK/HTTP 客户端会记录请求 URL；阻止带 AK 的请求进入常规日志。"""
    def filter(self, record):
        if record.exc_info or "ak=" in record.getMessage().lower():
            return False
        return True


def configure_baidu(manager, key):
    if key:
        for name in ("httpx", "httpcore", "mcp.client.streamable_http"):
            logger = logging.getLogger(name)
            if not any(isinstance(f, _MapLogFilter) for f in logger.filters):
                logger.addFilter(_MapLogFilter())
        manager.register(MCPServerConfig("baidu_maps", "streamable_http",
            url="https://mcp.map.baidu.com/mcp?" + urlencode({"ak": key}),
            allowed_tools=TOOLS, timeout_seconds=40, use_sdk=True))


def stamp():
    return datetime.now(timezone.utc).isoformat()


def map_link(poi):
    return "https://api.map.baidu.com/marker?" + urlencode({
        "location": f"{poi['lat']},{poi['lng']}", "title": poi["name"],
        "content": poi.get("address", ""), "output": "html", "coord_type": "bd09ll", "src": "MiaoTravel"})


def coordinate_string(poi):
    # 百度路线/周边搜索为纬度在前；天气接口则是经度在前，不可混用。
    return f"{poi['lat']},{poi['lng']}"


def proximity(a, b):
    """仅用于分组与候选排序；不充当交通距离或导航信息。"""
    return ((a["lng"] - b["lng"]) * math.cos(math.radians(a["lat"]))) ** 2 + (a["lat"] - b["lat"]) ** 2


def poi_from(raw):
    loc = raw.get("location") or {}
    try:
        lat, lng = float(loc["lat"]), float(loc["lng"])
        if not math.isfinite(lat + lng) or not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return None
        uid, name = str(raw.get("uid") or ""), str(raw.get("name") or "")
        if not uid or not name:
            return None
        detail = raw.get("detail_info") or {}
        poi = {"id": uid, "name": name, "lat": lat, "lng": lng, "crs": "BD09",
            "address": raw.get("address", ""), "opening_hours": detail.get("shop_hours"),
            "source": "百度地图 MCP", "fetched_at": stamp()}
        poi["map_url"] = map_link(poi)
        return poi
    except (ValueError, TypeError, KeyError):
        return None


class BaiduMapsMCPProvider:
    def __init__(self, gateway, context, audit, persist, api_key=""):
        self.gateway, self.context, self.audit, self.persist = gateway, context, audit, persist
        self._api_key = api_key

    async def _intercity_request(self, start, end, date_value, mode):
        """跨城专用接口支持日期和飞机优先；密钥仅存在服务器内，不进入审计参数。"""
        if not self._api_key:
            raise TravelError("跨城交通服务尚未配置，请稍后重试")
        arguments = {"origin": coordinate_string(start), "destination": coordinate_string(end),
            "coord_type": "bd09ll", "output": "json", "page_size": 10,
            "departure_date": date.fromisoformat(date_value).strftime("%Y%m%d"),
            "tactics_intercity": 2, "trans_type_intercity": 1 if mode == "飞机" else 0}
        entry = {"tool": "baidu_intercity_transit_v2", "arguments": {"count": len(arguments)},
            "at": stamp(), "success": False, "source": "百度地图跨城路线 API"}
        started = time.monotonic()

        from miaoban.runtime.idempotency import outbound

        async def query():
            async with httpx.AsyncClient(timeout=40, trust_env=False) as client:
                with outbound("intercity", arguments):
                    response = await client.get("https://api.map.baidu.com/direction/v2/transit",
                        params={**arguments, "ak": self._api_key})
                    response.raise_for_status()
                return response.json()

        try:
            raw = await self.gateway.execute_baidu_intercity(self.context, query)
            status = raw.get("status") if isinstance(raw, dict) else None
            entry["status"] = int(status) if str(status).isascii() and str(status).isdecimal() and len(str(status)) <= 6 else None
            if status not in (0, "0", 1001, "1001"):
                raise TravelError("跨城交通查询暂不可用，请稍后重试")
            entry["success"] = True
            return raw
        except (httpx.HTTPError, ValueError, PermissionError):
            raise TravelError("跨城交通服务连接暂不可用，请稍后重试") from None
        finally:
            entry["duration_ms"] = int((time.monotonic()-started)*1000)
            self.audit.append(entry)
            self.persist()

    async def invoke(self, tool, arguments):
        if "baidu_maps" not in self.gateway.mcp.allowlist:
            raise TravelError("尚未配置服务端 BAIDU_MAPS_API_KEY")
        result = await self.gateway.execute(f"mcp:baidu_maps:{tool}", arguments, self.context)
        entry = {"tool": tool, "arguments": {"count": len(arguments)}, "at": stamp(),
            "duration_ms": result.duration_ms, "success": result.success, "source": "百度地图 MCP"}
        self.audit.append(entry)
        self.persist()
        if not result.success:
            raise TravelError("地图工具调用失败，请检查服务权限、配额或连接")
        raw = result.data.get("structuredContent")
        if not isinstance(raw, dict):
            raw = None
            for block in result.data.get("content", []):
                if block.get("type") == "text":
                    try:
                        value = json.loads(block.get("text", ""))
                        if isinstance(value, dict):
                            raw = value
                            break
                    except (ValueError, TypeError):
                        continue
        if not isinstance(raw, dict):
            entry["success"] = False
            entry["error"] = "UNRECOGNIZED_RESULT"
            self.persist()
            raise TravelError("地图工具返回格式无法识别，未使用未核验结果")
        if raw.get("status", 0) not in (0, "0"):
            entry["success"] = False
            entry["error"] = "MAP_REQUEST_REJECTED"
            self.persist()
            raise TravelError("地图服务拒绝请求，请检查 AK 权限、配额或检索条件")
        return raw

    async def search(self, query, city, near=None):
        args = {"query": query, "region": city}
        if near:
            args.update(location=coordinate_string(near), radius=2500)
        raw = await self.invoke("map_search_places", args)
        items = raw.get("results", raw.get("result", []))
        if not isinstance(items, list):
            raise TravelError("地点列表结构不受支持，请检查 MCP 服务版本")
        return [p for item in items if isinstance(item, dict) and (p := poi_from(item))]

    async def geocode_city(self, city):
        """把城市名解析成百度坐标，仅用于跨城路线起终点，不用于精确导航。"""
        raw = await self.invoke("map_geocode", {"address": city})
        value = raw.get("result", {})
        location = value.get("location", {}) if isinstance(value, dict) else {}
        try:
            lat, lng = float(location["lat"]), float(location["lng"])
        except (KeyError, TypeError, ValueError):
            raise TravelError(f"无法解析城市位置：{city}") from None
        if not math.isfinite(lat+lng) or not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise TravelError(f"城市位置坐标无效：{city}")
        return {"id": f"city:{city}", "name": city, "lat": lat, "lng": lng, "crs": "BD09"}

    @staticmethod
    def _transit_segments(steps):
        """兼容路线的 schemes/sub_steps 层级，提取铁路/航班等实际返回字段。"""
        segments = []
        def walk(value):
            if isinstance(value, list):
                for item in value:
                    walk(item)
            elif isinstance(value, dict):
                vehicle = value.get("vehicle_info")
                if isinstance(vehicle, dict):
                    detail = vehicle.get("detail") if isinstance(vehicle.get("detail"), dict) else {}
                    kind = {1: "train", 2: "flight", 3: "bus", 4: "driving", 5: "walking", 6: "coach"}.get(vehicle.get("type"), "transit")
                    item = {"mode": kind}
                    for field in ("name", "price", "discount", "airlines", "booking", "provider_name",
                        "provider_url", "departure_station", "arrive_station", "departure_time", "arrive_time",
                        "on_station", "off_station", "first_time", "last_time"):
                        if detail.get(field) is not None:
                            item[field] = detail[field]
                    for key in ("start_info", "end_info"):
                        if isinstance(detail.get(key), dict):
                            item[key] = detail[key]
                    if "price" in item:
                        try:
                            price = float(item["price"])
                            if not math.isfinite(price) or price < 0:
                                item.pop("price")
                            else:
                                item["price"] = price
                        except (TypeError, ValueError):
                            item.pop("price")
                    if item not in segments:
                        segments.append(item)
                for key in ("schemes", "sub_steps", "steps"):
                    if key in value:
                        walk(value[key])
        walk(steps)
        return segments

    async def intercity(self, origin, destination, date_value=None, mode="智能选择"):
        """查询百度跨城公交路线；只保留供应商真实返回的车次/航班与价格。"""
        start = await self.geocode_city(origin)
        end = await self.geocode_city(destination)
        raw = await self._intercity_request(start, end, date_value or date.today().isoformat(), mode)
        result = raw.get("result") or {}
        routes = result.get("routes", []) if isinstance(result, dict) else []
        options = []
        preferred_type = {"飞机": "flight", "高铁/火车": "train"}.get(mode)
        for index, route in enumerate(routes):
            if not isinstance(route, dict):
                continue
            segments = self._transit_segments(route.get("steps", []))
            for segment in segments:
                # 百度简写时间可能为 021:05 / 100:40；优先使用带日期的真实时间字段。
                start_info, end_info = segment.get("start_info", {}), segment.get("end_info", {})
                if start_info.get("start_time"):
                    segment["departure_time"] = start_info["start_time"]
                if end_info.get("end_time"):
                    segment["arrive_time"] = end_info["end_time"]
            if not segments:
                continue
            try:
                price = float(route["price"]) if route.get("price") is not None else None
                duration = float(route.get("duration", 0))
                distance = float(route.get("distance", 0))
                if price is not None and (not math.isfinite(price) or price < 0):
                    price = None
                if not math.isfinite(duration+distance) or min(duration, distance) < 0:
                    continue
            except (TypeError, ValueError):
                continue
            if price is None:
                segment_prices = [segment["price"] for segment in segments if segment.get("price") is not None]
                if segment_prices:
                    price = sum(segment_prices)
            types = [segment["mode"] for segment in segments]
            options.append({"rank": index+1, "segments": segments, "price": price,
                "duration_s": duration, "distance_m": distance,
                "arrive_time": route.get("arrive_time"), "modes": types,
                "preferred_match": preferred_type is None or preferred_type in types,
                "source": "百度地图跨城公交路线", "fetched_at": stamp(),
                "baggage_note": "百度地图未返回免费托运行李额度；需以承运航司/铁路官方规则确认。"})
        # 优先保留用户选择的交通方式；若价格可用，按价格排序并以时间作为并列项。
        if preferred_type:
            matched = [item for item in options if item["preferred_match"]]
            options = matched
        options.sort(key=lambda item: (item["price"] is None,
            item["price"] if item["price"] is not None else float("inf"), item["duration_s"]))
        for index, item in enumerate(options):
            item["value_rank"] = index+1
        return {"origin": origin, "destination": destination, "departure_date": date_value,
            "options": options[:5],
            "price_kind": "map_reference", "source": "百度地图跨城路线 API", "fetched_at": stamp(),
            "note": "所选日期的地图参考方案；价格与余票请在购票平台确认，托运行李以航司规则为准。"}

    async def detail(self, poi):
        raw = await self.invoke("map_place_details", {"uid": poi["id"]})
        value = raw.get("result", {})
        if isinstance(value, list):
            value = value[0] if value else {}
        if isinstance(value, dict):
            updated = poi_from(value)
            if updated and updated["id"] == poi["id"]:
                poi.update(updated)
        return poi

    async def route(self, start, end, mode):
        raw = await self.invoke("map_directions", {"origin": coordinate_string(start),
            "destination": coordinate_string(end), "model": mode})
        routes = (raw.get("result") or {}).get("routes", [])
        if not routes:
            return None
        route = routes[0]
        try:
            distance, duration = float(route["distance"]), float(route["duration"])
            if not math.isfinite(distance + duration) or min(distance, duration) < 0:
                return None
        except (KeyError, TypeError, ValueError):
            return None
        instructions, geometry = [], []
        def walk(steps):
            for step in steps:
                if isinstance(step, list):
                    walk(step)
                elif isinstance(step, dict):
                    line = re.sub(r"<[^>]+>", "", str(step.get("instruction", step.get("instructions", ""))))
                    if line:
                        instructions.append(line[:1000])
                    # directionlite path 是 lng,lat;lng,lat，所有点仍为 BD09。
                    path = step.get("path")
                    if isinstance(path, str):
                        for pair in path.split(";"):
                            try:
                                lng, lat = map(float, pair.split(","))
                                if -180 <= lng <= 180 and -90 <= lat <= 90:
                                    geometry.append([lng, lat])
                            except ValueError:
                                continue
        walk(route.get("steps", []))
        taxi = None
        if mode == "transit":
            taxi_details = ((raw.get("result") or {}).get("taxi") or {}).get("detail", [])
            if taxi_details and isinstance(taxi_details[0], dict):
                candidate = taxi_details[0]
                try:
                    total = float(candidate.get("total_price"))
                    if math.isfinite(total) and total >= 0:
                        taxi = {"total_price": total, "distance_m": (raw.get("result") or {}).get("taxi", {}).get("distance"),
                            "duration_s": (raw.get("result") or {}).get("taxi", {}).get("duration"),
                            "source": "百度地图出租车估算", "note": candidate.get("remark")}
                except (TypeError, ValueError):
                    pass
        return {"mode": mode, "distance_m": distance, "duration_s": duration,
            "instructions": instructions, "geometry": geometry, "crs": "BD09",
            "price": route.get("price") if mode == "transit" else None,
            "taxi_estimate": taxi, "segments": self._transit_segments(route.get("steps", [])),
            "source": "百度地图 map_directions", "fetched_at": stamp()}
