"""用演示数据生成桂林地图预览；班次和价格均不代表真实查询结果。"""
from pathlib import Path

from miaoban.agents.travel.renderer import TravelMapRenderer


def place(identifier, name, lng, lat):
    return {"id": identifier, "name": name, "lng": lng, "lat": lat, "suggested_time": "上午"}


root = Path(__file__).resolve().parents[2]
stops = [place("a", "象鼻山", 110.291, 25.267),
         place("b", "两江四湖", 110.298, 25.274),
         place("c", "东西巷", 110.309, 25.279)]
day = {"day": 1, "date": "2026-10-24", "stops": stops,
       "legs": [{"from_id": "a", "to_id": "b", "recommended": {"mode": "transit",
                 "distance_m": 3200, "duration_s": 1200, "price": 2, "geometry": []}},
                {"from_id": "b", "to_id": "c", "recommended": {"mode": "walking",
                 "distance_m": 800, "duration_s": 600, "geometry": []}}]}
plan = {"id": "demo", "requirements": {"destination": "桂林"}, "hotels": [],
        "transport": {"origin": "杭州", "destination": "桂林",
                      "recommended": {"price": 640, "distance_m": 1300000,
                                      "duration_s": 18000,
                                      "segments": [{"mode": "train", "name": "演示班次",
                                                    "departure_station": "演示出发站",
                                                    "arrive_station": "演示到达站"}]}}}
output = root / "docs" / "travel-validation" / "anime-map-preview.png"
scene = root / "backend" / "assets" / "travel_scenes" / "guilin-watercolor.png"
TravelMapRenderer().render(plan, day, output, scene)
print(output)
