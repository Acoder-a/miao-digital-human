"""百度官方 MCP 适配器。参数依据官方源码，运行时再由 tools/list 校验。"""
import asyncio
import hashlib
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

# 国内主要航司免费托运行李规则参考（经济舱常规票价；特价裸票以航司出票页为准）
_FULL_SERVICE_AIRLINES = (
    "中国国航", "国航", "CA", "东方航空", "东航", "MU", "南方航空", "南航", "CZ",
    "海南航空", "海航", "HU", "四川航空", "川航", "3U", "深圳航空", "深航", "ZH",
    "厦门航空", "厦航", "MF", "山东航空", "山航", "SC", "吉祥航空", "HO",
    "上海航空", "FM", "重庆航空", "OQ", "西藏航空", "TV", "长龙航空", "GJ",
    "华夏航空", "G5", "昆明航空", "KY", "奥凯航空", "BK", "成都航空", "EU",
)
_LOW_COST_AIRLINES = (
    "春秋航空", "春秋", "9C", "九元航空", "九元", "AQ", "中国联合航空", "中联航", "KN",
    "西部航空", "PN", "祥鹏航空", "8L", "乌鲁木齐航空", "UQ", "首都航空", "JD",
    "天津航空", "GS", "北部湾航空", "GX", "长安航空", "9H", "金鹏航空", "Y8",
)


def gcj02_to_bd09(gg_lng: float, gg_lat: float) -> tuple[float, float]:
    """GCJ-02（高德/国测局）转 BD-09（百度 MCP 坐标系）。"""
    x_pi = math.pi * 3000.0 / 180.0
    z = math.sqrt(gg_lng * gg_lng + gg_lat * gg_lat) + 0.00002 * math.sin(gg_lat * x_pi)
    theta = math.atan2(gg_lat, gg_lng) + 0.000003 * math.cos(gg_lng * x_pi)
    bd_lng = z * math.cos(theta) + 0.0065
    bd_lat = z * math.sin(theta) + 0.006
    return round(bd_lng, 6), round(bd_lat, 6)


def bd09_to_gcj02(bd_lng: float, bd_lat: float) -> tuple[float, float]:
    """BD-09（百度返回）转 GCJ-02（与高德实景漫画/卫星底图完全对齐）。"""
    x_pi = math.pi * 3000.0 / 180.0
    x = bd_lng - 0.0065
    y = bd_lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * x_pi)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * x_pi)
    gg_lng = z * math.cos(theta)
    gg_lat = z * math.sin(theta)
    return round(gg_lng, 6), round(gg_lat, 6)


def evaluate_baggage_policy(mode: str, airline_or_name: str = "") -> dict:
    """判定航班/高铁的免费托运行李政策，给出清晰可读的标签与说明。"""
    if mode == "train":
        return {
            "free_checked": True,
            "level": "train",
            "badge": "免费行李 20kg",
            "detail": "高铁/动车每位成人可免费携带 20kg 行李（长宽高之和 ≤ 130cm），无需额外托运费。",
        }
    if mode == "flight":
        txt = (airline_or_name or "").upper()
        for kw in _LOW_COST_AIRLINES:
            if kw.upper() in txt:
                return {
                    "free_checked": False,
                    "level": "low_cost",
                    "badge": "廉航·通常无免费托运",
                    "detail": "低成本航空特价舱一般不含免费托运行李额（仅含 5-7kg 手提），建议提前在航司 App 购买托运额更省钱。",
                }
        for kw in _FULL_SERVICE_AIRLINES:
            if kw.upper() in txt:
                return {
                    "free_checked": True,
                    "level": "full_service",
                    "badge": "含免费托运 20kg",
                    "detail": "全服务航司标准经济舱通常含 20kg 免费托运行李 + 5-8kg 手提行李（部分基础经济舱除外，下单请核对）。",
                }
        return {
            "free_checked": True,
            "level": "standard",
            "badge": "以出票舱位托运额为准",
            "detail": "普通全服务航班大多含 20kg 免费托运，廉航或特价裸票可能不含托运，购票时请注意舱位行李说明。",
        }
    return {
        "free_checked": True,
        "level": "standard",
        "badge": "常规随身行李",
        "detail": "常规客运可免费随身携带标准行李。",
    }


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
    def __init__(self, gateway, context, audit, persist, api_key="", cache_store=None):
        self.gateway, self.context, self.audit, self.persist = gateway, context, audit, persist
        self._api_key = api_key
        self._cache_store = cache_store
        if self._cache_store is not None:
            try:
                with self._cache_store._db() as db:
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS travel_mcp_cache("
                        "cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL, expires_at REAL NOT NULL)"
                    )
            except Exception:
                self._cache_store = None

    def _cache_get(self, namespace: str, key_obj) -> dict | list | None:
        if self._cache_store is None:
            return None
        raw_key = f"{namespace}:{json.dumps(key_obj, sort_keys=True, ensure_ascii=False)}"
        digest = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
        try:
            with self._cache_store._db() as db:
                row = db.execute(
                    "SELECT payload, expires_at FROM travel_mcp_cache WHERE cache_key=?",
                    (digest,),
                ).fetchone()
            if row and float(row["expires_at"]) > time.time():
                return json.loads(row["payload"])
        except Exception:
            return None
        return None

    def _cache_set(self, namespace: str, key_obj, value, ttl_seconds: int = 1800) -> None:
        if self._cache_store is None:
            return
        raw_key = f"{namespace}:{json.dumps(key_obj, sort_keys=True, ensure_ascii=False)}"
        digest = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
        try:
            with self._cache_store._db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO travel_mcp_cache(cache_key, payload, expires_at) VALUES (?,?,?)",
                    (digest, json.dumps(value, ensure_ascii=False), time.time() + ttl_seconds),
                )
        except Exception:
            pass

    async def _intercity_request(self, start, end, date_value, trans_type: int):
        """跨城专用接口支持日期和火车(0)/飞机(1)查询；密钥仅存在服务器内，不进入审计参数。"""
        if not self._api_key:
            raise TravelError("跨城交通服务尚未配置，请稍后重试")
        cache_key = {"o": coordinate_string(start), "d": coordinate_string(end), "dt": date_value, "t": trans_type}
        cached = self._cache_get("intercity_raw", cache_key)
        if isinstance(cached, dict):
            return cached
        arguments = {"origin": coordinate_string(start), "destination": coordinate_string(end),
            "coord_type": "bd09ll", "output": "json", "page_size": 10,
            "departure_date": date.fromisoformat(date_value).strftime("%Y%m%d"),
            "tactics_intercity": 2, "trans_type_intercity": trans_type}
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
            self._cache_set("intercity_raw", cache_key, raw, ttl_seconds=1800)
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
        ttl = 900 if tool == "map_weather" else 1800
        cached = self._cache_get(f"mcp:{tool}", arguments)
        if isinstance(cached, dict):
            return cached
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
        self._cache_set(f"mcp:{tool}", arguments, raw, ttl_seconds=ttl)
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

    async def intercity(self, origin, destination, date_value=None, mode="智能对比"):
        """查询百度跨城交通；支持智能对比（并行查高铁+飞机）、高铁优先、飞机优先，自动标注免费托运政策。"""
        start = await self.geocode_city(origin)
        end = await self.geocode_city(destination)
        dep_date = date_value or date.today().isoformat()

        normalized_mode = mode or "智能对比"
        if normalized_mode in {"飞机", "飞机优先"}:
            trans_types = [1]
            preferred_type = "flight"
        elif normalized_mode in {"高铁/火车", "高铁优先"}:
            trans_types = [0]
            preferred_type = "train"
        else:
            trans_types = [0, 1]
            preferred_type = None

        raw_list = []
        if len(trans_types) == 2:
            results = await asyncio.gather(
                self._intercity_request(start, end, dep_date, 0),
                self._intercity_request(start, end, dep_date, 1),
                return_exceptions=True,
            )
            for res in results:
                if isinstance(res, dict):
                    raw_list.append(res)
            if not raw_list:
                first_err = next((r for r in results if isinstance(r, Exception)), None)
                if isinstance(first_err, TravelError):
                    raise first_err
                raise TravelError("跨城交通查询暂不可用，请稍后重试")
        else:
            raw_list.append(await self._intercity_request(start, end, dep_date, trans_types[0]))

        options = []
        seen_keys = set()
        for raw in raw_list:
            result = raw.get("result") or {}
            routes = result.get("routes", []) if isinstance(result, dict) else []
            for index, route in enumerate(routes):
                if not isinstance(route, dict):
                    continue
                segments = self._transit_segments(route.get("steps", []))
                for segment in segments:
                    start_info, end_info = segment.get("start_info", {}), segment.get("end_info", {})
                    if start_info.get("start_time"):
                        segment["departure_time"] = start_info["start_time"]
                    if end_info.get("end_time"):
                        segment["arrive_time"] = end_info["end_time"]
                    segment["baggage"] = evaluate_baggage_policy(
                        segment.get("mode", ""),
                        f"{segment.get('airlines', '')} {segment.get('name', '')}",
                    )
                if not segments:
                    continue
                try:
                    price = float(route["price"]) if route.get("price") is not None else None
                    duration = float(route.get("duration", 0))
                    distance = float(route.get("distance", 0))
                    if price is not None and (not math.isfinite(price) or price < 0):
                        price = None
                    if not math.isfinite(duration + distance) or min(duration, distance) < 0:
                        continue
                except (TypeError, ValueError):
                    continue
                if price is None:
                    segment_prices = [segment["price"] for segment in segments if segment.get("price") is not None]
                    if segment_prices:
                        price = sum(segment_prices)
                main_seg = next((s for s in segments if s.get("mode") in {"flight", "train"}), segments[0])
                dedup_key = (main_seg.get("mode"), main_seg.get("name"), main_seg.get("departure_time"))
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                types = [segment["mode"] for segment in segments]
                baggage = main_seg.get("baggage") or evaluate_baggage_policy(main_seg.get("mode", ""), "")
                options.append({
                    "rank": len(options) + 1,
                    "mode": main_seg.get("mode"),
                    "mode_label": "飞机" if main_seg.get("mode") == "flight" else ("高铁/动车" if main_seg.get("mode") == "train" else "城际客运"),
                    "code": main_seg.get("name") or "直达班次",
                    "carrier": main_seg.get("airlines") or ("中国铁路" if main_seg.get("mode") == "train" else "国内航司"),
                    "departure_station": main_seg.get("departure_station") or (main_seg.get("start_info") or {}).get("start_name") or origin,
                    "arrive_station": main_seg.get("arrive_station") or (main_seg.get("end_info") or {}).get("end_name") or destination,
                    "departure_time": main_seg.get("departure_time") or "",
                    "arrive_time": main_seg.get("arrive_time") or "",
                    "segments": segments,
                    "price": price,
                    "duration_s": duration,
                    "duration_min": max(1, round(duration / 60.0)),
                    "distance_m": distance,
                    "distance_km": round(distance / 1000.0),
                    "modes": types,
                    "baggage": baggage,
                    "baggage_note": baggage["detail"],
                    "preferred_match": preferred_type is None or preferred_type in types,
                    "source": "百度地图跨城交通",
                    "fetched_at": stamp(),
                })

        if preferred_type:
            matched = [item for item in options if item["preferred_match"]]
            options = matched
        options.sort(key=lambda item: (item["price"] is None,
            item["price"] if item["price"] is not None else float("inf"), item["duration_s"]))
        # 智能对比时优先同时保留飞机和高铁代表方案，方便同屏对比
        if preferred_type is None:
            flights = [o for o in options if o.get("mode") == "flight"][:3]
            trains = [o for o in options if o.get("mode") == "train"][:3]
            others = [o for o in options if o not in flights and o not in trains]
            options = [*flights, *trains, *others][:6]
        else:
            options = options[:6]
        for index, item in enumerate(options):
            item["value_rank"] = index + 1
        return {
            "origin": origin,
            "destination": destination,
            "departure_date": dep_date,
            "mode": normalized_mode,
            "options": options,
            "price_kind": "map_reference",
            "source": "百度地图跨城交通",
            "fetched_at": stamp(),
            "baggage_guide": "提示：国航/东航/南航/海航/川航/深航/厦航/山航/吉祥等全服务航司标准经济舱通常含 20kg 免费托运；春秋/九元/中联航/西部/祥鹏等廉航特价票通常不含免费托运；高铁/动车默认免费携带 20kg 行李。",
            "note": "所选日期的参考方案；票价与余票请在购票平台确认，托运行李以出票舱位规则为准。",
        }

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

    async def route_gcj02(self, stops: list[dict], mode: str = "walking") -> dict:
        """基于百度地图 map_directions 获取真实道路轨迹，并做 BD-09 → GCJ-02 精准纠偏供实景底图叠加。"""
        valid_mode = mode if mode in {"walking", "riding", "driving"} else "walking"
        legs: list[dict] = []
        full_path: list[list[float]] = []
        total_dist_m = 0
        total_dur_s = 0

        for idx in range(len(stops) - 1):
            a, b = stops[idx], stops[idx + 1]
            parsed = None
            try:
                parsed = await self.route(a, b, valid_mode)
            except TravelError:
                parsed = None

            coords_gcj02: list[list[float]] = []
            if parsed and parsed.get("geometry"):
                for pt in parsed["geometry"]:
                    if isinstance(pt, (list, tuple)) and len(pt) == 2:
                        glng, glat = bd09_to_gcj02(float(pt[0]), float(pt[1]))
                        if not coords_gcj02 or (
                            abs(coords_gcj02[-1][0] - glat) > 1e-6 or abs(coords_gcj02[-1][1] - glng) > 1e-6
                        ):
                            coords_gcj02.append([glat, glng])
                if len(coords_gcj02) > 90:
                    step_n = max(1, len(coords_gcj02) // 80)
                    coords_gcj02 = coords_gcj02[::step_n] + [coords_gcj02[-1]]
            else:
                glng_a, glat_a = bd09_to_gcj02(float(a["lng"]), float(a["lat"]))
                glng_b, glat_b = bd09_to_gcj02(float(b["lng"]), float(b["lat"]))
                coords_gcj02 = [[glat_a, glng_a], [glat_b, glng_b]]

            dist_m = round(float(parsed["distance_m"])) if parsed else 0
            dur_s = round(float(parsed["duration_s"])) if parsed else 0
            total_dist_m += dist_m
            total_dur_s += dur_s
            legs.append({
                "from_id": a.get("id", f"s{idx + 1}"),
                "to_id": b.get("id", f"s{idx + 2}"),
                "from_name": a.get("name", ""),
                "to_name": b.get("name", ""),
                "distance_m": dist_m,
                "duration_s": dur_s,
                "duration_min": max(1, round(dur_s / 60.0)) if dur_s else 0,
                "mode": valid_mode,
                "path": coords_gcj02,
                "instructions": (parsed.get("instructions") or [])[:5] if parsed else [],
                "verified": bool(parsed and parsed.get("geometry")),
            })
            full_path.extend(coords_gcj02)

        return {
            "mode": valid_mode,
            "total_distance_m": total_dist_m,
            "total_duration_s": total_dur_s,
            "total_duration_min": max(1, round(total_dur_s / 60.0)) if total_dur_s else 0,
            "path": full_path,
            "legs": legs,
            "mcp_verified": any(leg["verified"] for leg in legs),
        }
