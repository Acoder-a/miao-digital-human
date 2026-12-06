"""行程先按真实位置聚类，再用实际交通结果确定每日负荷与出行建议。"""
from miaoban.agents.travel.models import TravelError
from miaoban.agents.travel.provider import proximity
import re


def opening_slot(hours, arrival, stay):
    """仅解析明确的每日 HH:mm–HH:mm；含星期/季节条件的说明留待人工确认。"""
    if not isinstance(hours, str) or not hours.strip():
        return arrival, "开放时间缺失，出发前请向场馆确认"
    if any(word in hours for word in ("周", "星期", "节假", "冬", "夏", "闭馆", "次日")):
        return arrival, "开放时间含特殊条件，请确认是否适用于出发日期：" + hours[:120]
    matches = re.findall(r"(\d{1,2}):(\d{2})\s*[-—~～至]\s*(\d{1,2}):(\d{2})", hours)
    intervals = []
    for sh, sm, eh, em in matches:
        sh, sm, eh, em = map(int, (sh, sm, eh, em))
        if max(sh, eh) > 24 or max(sm, em) > 59:
            continue
        start, end = sh*60+sm, eh*60+em
        if end <= start:
            continue
        candidate = max(arrival, start)
        if candidate + stay <= end:
            intervals.append(candidate)
    if intervals:
        value = min(intervals)
        return value, "已按地图返回的每日营业时段预留游览时间，特殊休馆仍需确认"
    if matches:
        return None, "预计到达后无法在地图返回的营业时段完成游览"
    return arrival, "营业时间格式无法自动判断，请确认：" + hours[:120]


class RouteOptimizationEngine:
    def __init__(self, provider):
        self.provider = provider

    @staticmethod
    def group(pois, days, relaxed=False):
        remaining = list(pois)
        groups = []
        for _ in range(days):
            group = []
            for _ in range(2 if relaxed else 3):
                if not remaining:
                    break
                next_poi = min(remaining, key=lambda p: proximity(group[-1], p)) if group else remaining[0]
                group.append(next_poi)
                remaining.remove(next_poi)
            groups.append(group)
        return groups

    async def compare(self, start, end, economical=False):
        choices, unavailable = [], []
        # 限制串行并发，避免一次规划冲击供应商配额；每种方式都保留缺失原因。
        for mode in ("walking", "transit", "driving"):
            try:
                route = await self.provider.route(start, end, mode)
                if route:
                    choices.append(route)
                else:
                    unavailable.append({"mode": mode, "reason": "无可用路线"})
            except TravelError as exc:
                unavailable.append({"mode": mode, "reason": str(exc)})
        if not choices:
            raise TravelError(f"未查到 {start['name']} 至 {end['name']} 的真实路线，请调整目的地或重试")
        walk = next((r for r in choices if r["mode"] == "walking" and r["duration_s"] <= 1200), None)
        transit = next((r for r in choices if r["mode"] == "transit"), None)
        fastest = min(choices, key=lambda r: r["duration_s"])
        chosen = walk or (transit if transit and (economical or transit["duration_s"] <= fastest["duration_s"] * 1.8) else fastest)
        reason = "步行预计不超过 20 分钟" if walk else (
            "优先公共交通，实际票价以乘车时为准" if chosen["mode"] == "transit" else "根据可用路线选择预计耗时较短的方案")
        return {"from_id": start["id"], "to_id": end["id"], "recommended": chosen,
            "alternatives": choices, "unavailable": unavailable, "reason": reason,
            "taxi_note": "驾车路线可作打车参考；未接入实时打车报价"}


class HotelRecommendationEngine:
    def __init__(self, provider, routes):
        self.provider, self.routes = provider, routes

    async def recommend(self, requirements, days):
        starts = [day["stops"][0] for day in days if day["stops"]]
        if not starts:
            return []
        hotels = await self.provider.search("酒店", requirements.destination, starts[0])
        hotels = sorted(hotels, key=lambda p: sum(proximity(p, s) for s in starts))[:3]
        results = []
        for hotel in hotels:
            commutes, surroundings = [], []
            for i, start in enumerate(starts):
                try:
                    r = await self.provider.route(hotel, start, "driving")
                    commutes.append({"day": i + 1, "destination": start["name"], "route": r})
                except TravelError:
                    commutes.append({"day": i + 1, "destination": start["name"], "route": None})
            for term in ("地铁站", "便利店"):
                try:
                    surroundings += (await self.provider.search(term, requirements.destination, hotel))[:2]
                except TravelError:
                    pass
            results.append({**hotel, "commutes": commutes, "surroundings": surroundings,
                "price": None, "availability": None, "budget_per_night": requirements.hotel_budget,
                "reason": "按核心景点位置便利度筛选，交通耗时见下方真实路线结果",
                "price_note": "地图 POI 不代表可订房源；价格、评分、空房及预算匹配须向订房平台确认"})
        # 缺失路线不应因默认耗时为零而排在前面。
        results.sort(key=lambda h: sum(c["route"]["duration_s"] if c["route"] else 86400 for c in h["commutes"]))
        return results
