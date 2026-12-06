"""绘制二次元旅行手账：地图只放编号，完整地点名称统一放在图例中。"""
import math
import os
import random
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFont, ImageOps

INK = "#284E67"
MUTED = "#637A8D"
TEAL = "#63B9B2"
CORAL = "#F29C83"
PURPLE = "#9A8BCE"
GOLD = "#E7BD68"
PALETTE = [TEAL, CORAL, PURPLE, GOLD, "#83A9D2"]
MODE = {"walking": "步行", "transit": "公共交通", "driving": "驾车 / 打车参考",
    "train": "火车 / 高铁", "flight": "飞机", "coach": "大巴", "bus": "公交"}
EXPRESSIONS = ("smile", "laugh", "confident", "shy", "ponder", "yummy", "snigger")


class TravelMapRenderer:
    version = 6

    def __init__(self, font_path=""):
        self.font_path = font_path

    def font(self, size, bold=False):
        candidates = [self.font_path, "C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simsun.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if bold else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
        for path in candidates:
            if path and Path(path).is_file():
                return ImageFont.truetype(path, size)
        raise ValueError("未找到中文字体，请设置服务端 TRAVEL_FONT_PATH 后重新生成地图")

    @staticmethod
    def _face(name, size=120):
        path = Path(__file__).resolve().parents[3] / "assets" / "travel_emotes" / f"{name}.webp"
        if not path.is_file():
            return None
        face = Image.open(path).convert("RGBA")
        face.thumbnail((size - 34, size - 34), Image.Resampling.LANCZOS)
        return face

    @staticmethod
    def _draw_sparkle(draw, x, y, radius, color):
        draw.polygon([(x, y-radius), (x+radius//3, y-radius//3), (x+radius, y),
            (x+radius//3, y+radius//3), (x, y+radius), (x-radius//3, y+radius//3),
            (x-radius, y), (x-radius//3, y-radius//3)], fill=color)

    @staticmethod
    def _draw_vehicle(draw, mode, x, y, scale=1.0):
        """用少量圆润笔画绘制 Q 版交通图标，避免依赖字体图标或外部图片。"""
        unit = lambda value: int(value*scale)
        mode = str(mode).lower()
        if mode == "flight":
            fill, outline = "#F28E79", "#FFFFFF"
            draw.polygon([(x-unit(38),y-unit(5)),(x-unit(4),y-unit(7)),(x+unit(27),y-unit(25)),
                (x+unit(34),y-unit(25)),(x+unit(21),y-unit(2)),(x+unit(40),y+unit(2)),
                (x+unit(41),y+unit(9)),(x+unit(15),y+unit(9)),(x+unit(2),y+unit(23)),
                (x-unit(5),y+unit(23)),(x-unit(1),y+unit(9)),(x-unit(37),y+unit(7))], fill=fill, outline=outline)
        elif mode == "train":
            draw.rounded_rectangle((x-unit(35),y-unit(25),x+unit(35),y+unit(22)), radius=unit(14), fill="#8E8BCB", outline="white", width=unit(3))
            draw.rounded_rectangle((x-unit(25),y-unit(16),x-unit(3),y-unit(2)), radius=unit(5), fill="#EAFBFF")
            draw.rounded_rectangle((x+unit(3),y-unit(16),x+unit(25),y-unit(2)), radius=unit(5), fill="#EAFBFF")
            for wx in (-unit(21), unit(21)):
                draw.ellipse((x+wx-unit(7),y+unit(14),x+wx+unit(7),y+unit(28)), fill="#385A72", outline="white", width=unit(2))
            draw.line((x-unit(38),y+unit(31),x+unit(38),y+unit(31)), fill="#8E8BCB", width=unit(4))
        elif mode in ("bus", "transit", "coach"):
            fill = "#68BBB5" if mode != "coach" else "#E7AD61"
            draw.rounded_rectangle((x-unit(39),y-unit(22),x+unit(39),y+unit(19)), radius=unit(12), fill=fill, outline="white", width=unit(3))
            draw.rounded_rectangle((x-unit(29),y-unit(14),x-unit(5),y-unit(1)), radius=unit(4), fill="#EAFBFF")
            draw.rounded_rectangle((x+unit(2),y-unit(14),x+unit(28),y-unit(1)), radius=unit(4), fill="#EAFBFF")
            for wx in (-unit(23), unit(23)):
                draw.ellipse((x+wx-unit(7),y+unit(12),x+wx+unit(7),y+unit(26)), fill="#385A72", outline="white", width=unit(2))
            draw.ellipse((x-unit(4),y+unit(6),x+unit(4),y+unit(13)), fill="#FFF0A6")
        elif mode in ("driving", "taxi"):
            draw.rounded_rectangle((x-unit(38),y-unit(13),x+unit(38),y+unit(15)), radius=unit(12), fill="#EBAA64", outline="white", width=unit(3))
            draw.polygon([(x-unit(23),y-unit(13)),(x-unit(12),y-unit(25)),(x+unit(15),y-unit(25)),(x+unit(27),y-unit(13))], fill="#EBAA64", outline="white")
            draw.rounded_rectangle((x-unit(10),y-unit(21),x+unit(11),y-unit(14)), radius=unit(3), fill="#EAFBFF")
            for wx in (-unit(23),unit(23)):
                draw.ellipse((x+wx-unit(7),y+unit(8),x+wx+unit(7),y+unit(22)), fill="#385A72", outline="white", width=unit(2))
        else:
            draw.ellipse((x-unit(15),y-unit(22),x+unit(15),y+unit(8)), fill="#F2C272", outline="white", width=unit(2))
            draw.line((x,y+unit(5),x-unit(9),y+unit(25)), fill="#6689AD", width=unit(5))
            draw.line((x,y+unit(5),x+unit(12),y+unit(23)), fill="#6689AD", width=unit(5))

    @staticmethod
    def _draw_landscape(draw, box, seed_color):
        """添加插画风的山丘、河流、云朵与小树；这些装饰不表示真实地形。"""
        left, top, right, bottom = box
        draw.ellipse((left-120, bottom-185, left+500, bottom+130), fill="#D9EFE3")
        draw.ellipse((left+310, bottom-150, right+160, bottom+170), fill="#E5E0F6")
        draw.ellipse((left+720, top+40, right+200, top+390), fill="#D9EFF3")
        draw.polygon([(left+35,bottom-105),(left+165,bottom-300),(left+305,bottom-105)], fill="#C7E3D5")
        draw.polygon([(left+695,bottom-90),(left+865,bottom-330),(right+80,bottom-90)], fill="#D5D2EB")
        draw.arc((left+50, top+50, left+420, top+210), 190, 340, fill="#FFFFFF", width=9)
        draw.arc((left+520, top+100, left+900, top+270), 195, 335, fill="#FFFFFF", width=8)
        draw.arc((left+15, bottom-240, right-20, bottom+20), 195, 345, fill="#9FD8D3", width=18)
        # 远景小房子和树点出“旅行小镇”的氛围，避免装饰压住路线信息。
        for hx, hy, roof in ((left+360,bottom-140,"#F2A98D"),(left+435,bottom-145,"#8EB8CC"),(right-245,bottom-138,"#E1B96F")):
            draw.rectangle((hx,hy,hx+54,hy+42), fill="#FFF9E9", outline="#FFFFFF", width=3)
            draw.polygon([(hx-8,hy+2),(hx+27,hy-25),(hx+62,hy+2)], fill=roof)
            draw.rectangle((hx+20,hy+19,hx+33,hy+42), fill="#A9C7C8")
        for tx, ty in ((left+55,bottom-92),(left+285,bottom-100),(right-90,bottom-105)):
            draw.rectangle((tx-5,ty,tx+5,ty+28), fill="#B98762")
            draw.ellipse((tx-22,ty-35,tx+22,ty+7), fill="#86C69B")
            draw.ellipse((tx-15,ty-52,tx+15,ty-18), fill="#A1D7A9")

    @staticmethod
    def _landmark_kind(name):
        """从已核验景点名称选插画类型；只决定画法，不推断地点的真实外观细节。"""
        name = str(name)
        if "象鼻山" in name:
            return "elephant_hill"
        rules = (
            (("湖", "海", "湿地", "江", "河", "瀑布"), "water"),
            (("山", "峰", "岭", "崖", "洞", "森林", "公园"), "mountain"),
            (("塔", "寺", "庙", "阁", "楼", "宫", "祠"), "pagoda"),
            (("桥",), "bridge"),
            (("古街", "古城", "老街", "步行街", "巷", "历史街区"), "oldtown"),
            (("博物馆", "美术馆", "展览馆", "科技馆"), "museum"),
        )
        for keywords, kind in rules:
            if any(word in name for word in keywords):
                return kind
        return "garden"

    @staticmethod
    def _draw_landmark(draw, center, kind, color, scale=.82):
        """绘制与当日景点类型相配的 Q 版小插画；不是照片级景点复刻。"""
        x, y = center
        u = lambda value: int(value*scale)
        if kind == "elephant_hill":
            # 桂林象鼻山以临江的象形山体为特征，用剪影表达而非伪造照片纹理。
            draw.ellipse((x-u(66),y-u(10),x+u(48),y+u(43)), fill="#86B99C")
            draw.ellipse((x+u(21),y-u(34),x+u(65),y+u(18)), fill="#86B99C")
            draw.polygon([(x+u(51),y-u(8)),(x+u(69),y+u(2)),(x+u(62),y+u(45)),
                (x+u(43),y+u(48)),(x+u(49),y+u(14))], fill="#86B99C")
            draw.ellipse((x+u(51),y-u(20),x+u(57),y-u(14)), fill="#FFF9E9")
            draw.ellipse((x+u(53),y-u(19),x+u(56),y-u(16)), fill="#38586B")
            draw.arc((x-u(31),y+u(4),x+u(34),y+u(47)), 190, 350, fill="#F8FFFF", width=max(2,u(5)))
            draw.ellipse((x-u(78),y+u(39),x+u(85),y+u(58)), fill="#82CAD1")
            draw.arc((x-u(64),y+u(34),x+u(64),y+u(58)), 180, 350, fill="#F8FFFF", width=max(1,u(2)))
        elif kind == "water":
            draw.ellipse((x-u(68),y+u(15),x+u(68),y+u(43)), fill="#82CAD1")
            for offset in (-25,0,25):
                draw.arc((x-u(55),y+u(offset),x+u(55),y+u(offset+30)), 190, 345, fill="#F8FFFF", width=max(1,u(2)))
            draw.rectangle((x-u(27),y-u(15),x+u(27),y+u(17)), fill="#FFF6E5", outline="#B87761", width=max(1,u(2)))
            draw.polygon([(x-u(37),y-u(13)),(x,y-u(37)),(x+u(37),y-u(13))], fill="#E99078", outline="#FFF8EC")
            draw.rectangle((x-u(5),y,x+u(5),y+u(17)), fill="#C88C68")
        elif kind == "mountain":
            draw.polygon([(x-u(78),y+u(37)),(x-u(20),y-u(46)),(x+u(28),y+u(37))], fill="#86B9A8")
            draw.polygon([(x-u(8),y+u(37)),(x+u(42),y-u(60)),(x+u(88),y+u(37))], fill="#9C9BD0")
            draw.polygon([(x-u(2),y-u(10)),(x+u(42),y-u(60)),(x+u(59),y-u(27)),(x+u(40),y-u(33)),(x+u(27),y-u(15))], fill="#FFFDF4")
            draw.ellipse((x-u(55),y+u(22),x-u(35),y+u(42)), fill="#F2C477")
        elif kind in ("pagoda", "oldtown"):
            if kind == "oldtown":
                draw.rectangle((x-u(52),y-u(5),x+u(52),y+u(42)), fill="#F9EED5", outline="#B97D65", width=max(1,u(3)))
                draw.rectangle((x-u(15),y+u(10),x+u(15),y+u(42)), fill="#9A6C5D")
                draw.polygon([(x-u(69),y),(x,y-u(42)),(x+u(69),y)], fill="#E69078", outline="#FFF6E7")
                draw.line((x-u(68),y,x+u(68),y), fill="#8C6658", width=max(1,u(4)))
            else:
                for level, width in enumerate((78,62,47)):
                    yy = y+u(31-level*26)
                    draw.rectangle((x-u(width//3),yy,x+u(width//3),yy+u(23)), fill="#F8E9CE", outline="#B47D69", width=max(1,u(2)))
                    draw.polygon([(x-u(width//2),yy),(x,yy-u(17)),(x+u(width//2),yy)], fill="#E78E75" if level % 2 == 0 else "#89BDB5", outline="#FFF8E9")
                draw.line((x,y-u(63),x,y-u(49)), fill="#B47D69", width=max(1,u(3)))
        elif kind == "bridge":
            draw.rectangle((x-u(76),y+u(22),x+u(76),y+u(42)), fill="#82CAD1")
            draw.arc((x-u(66),y-u(30),x+u(66),y+u(47)), 180, 360, fill="#D88973", width=max(2,u(10)))
            draw.line((x-u(75),y+u(15),x+u(75),y+u(15)), fill="#D88973", width=max(2,u(7)))
            for offset in (-52,-25,0,25,52):
                draw.line((x+u(offset),y+u(3),x+u(offset),y+u(17)), fill="#B77C67", width=max(1,u(2)))
        elif kind == "museum":
            draw.rectangle((x-u(60),y-u(8),x+u(60),y+u(40)), fill="#F8F2E4", outline="#85AFC0", width=max(1,u(3)))
            draw.polygon([(x-u(70),y-u(8)),(x,y-u(42)),(x+u(70),y-u(8))], fill="#7FBBC2", outline="#FFFFFF")
            for offset in (-38,-13,13,38):
                draw.rounded_rectangle((x+u(offset)-u(5),y+u(3),x+u(offset)+u(5),y+u(40)), radius=u(4), fill="#A5C9C9")
        else:
            draw.arc((x-u(56),y-u(38),x+u(56),y+u(45)), 185, 355, fill="#D88973", width=max(2,u(8)))
            draw.line((x-u(52),y+u(5),x-u(52),y+u(39)), fill="#D88973", width=max(2,u(7)))
            draw.line((x+u(52),y+u(5),x+u(52),y+u(39)), fill="#D88973", width=max(2,u(7)))
            draw.ellipse((x-u(20),y-u(61),x+u(20),y-u(21)), fill="#F2C477", outline="#FFF8E9", width=max(1,u(3)))
            draw.ellipse((x-u(76),y+u(24),x-u(39),y+u(61)), fill="#82BA92")
            draw.ellipse((x+u(39),y+u(24),x+u(76),y+u(61)), fill="#95CDA4")

    def render(self, plan, day, output, background_path=None):
        stops, hotels = day["stops"], plan.get("hotels", [])
        points = stops + hotels
        start_point = day.get("start_point")
        start_id = start_point.get("id") if isinstance(start_point, dict) else None
        if start_point and all(point.get("id") != start_id for point in points):
            points.append(start_point)
        if not stops:
            raise ValueError("当日没有真实地点，无法绘制地图")

        # 画布采用明亮的旅行手账配色，主标题与副标题有足够字号和对比度。
        width = 1200
        height = 1550 if not hotels and len(stops) <= 3 else 1780
        titlefont, sectionfont = self.font(56, True), self.font(34, True)
        bodyfont, smallfont = self.font(27), self.font(23)
        image = Image.new("RGB", (width, height), "#F4F8FC")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((28, 28, 1172, height-28), radius=46, fill="#FFFCF6", outline="#DCE7EC", width=4)

        # 顶部彩色标题条与星星装饰形成轻松的动漫旅行卡片感。
        draw.rounded_rectangle((50, 48, 1150, 270), radius=34, fill="#E7F4F7")
        draw.text((82, 76), f"和喵伴去 {plan['requirements']['destination']}", font=titlefont, fill=INK, stroke_width=1)
        draw.text((88, 158), f"DAY {day['day']}   ·   {day['date']}   ·   一起慢慢逛", font=bodyfont, fill="#426B81")
        self._draw_sparkle(draw, 940, 95, 17, CORAL)
        self._draw_sparkle(draw, 905, 163, 11, GOLD)
        self._draw_sparkle(draw, 980, 180, 9, PURPLE)
        # 每日稳定随机选一个已有喵伴透明表情，避免固定的几何猫头像。
        expression = random.Random(f"{plan.get('id', '')}:{day['day']}").choice(EXPRESSIONS)
        draw.ellipse((1010, 75, 1122, 187), fill="#24465F", outline="white", width=5)
        face = self._face(expression, 112)
        if face:
            image.paste(face, (1010 + (112-face.width)//2, 75 + (112-face.height)//2), face)
        # 表情素材原图主要是眼睛，补上简洁嘴型，让右上角看起来像完整表情而非两颗白点。
        face_draw = ImageDraw.Draw(image)
        mouth_color = "#FFFFFF"
        if expression in ("laugh", "snigger"):
            face_draw.ellipse((1054, 142, 1080, 159), fill="#F28E79", outline=mouth_color, width=3)
        elif expression in ("ponder", "yummy"):
            face_draw.arc((1052, 143, 1082, 160), 5, 170, fill=mouth_color, width=4)
        else:
            face_draw.arc((1050, 137, 1084, 164), 15, 165, fill=mouth_color, width=4)
        transport = plan.get("transport") or {}
        if day["day"] == 1 and transport.get("origin"):
            route = transport.get("recommended") or {}
            segments = route.get("segments") or []
            first_segment = segments[0] if segments else {}
            last_segment = segments[-1] if segments else {}
            mode_cn = {"train": "火车/高铁", "flight": "飞机", "coach": "大巴", "bus": "公交"}
            mode = " + ".join(dict.fromkeys(mode_cn.get(item.get("mode"), "交通") for item in segments)) or transport.get("mode", "交通待确认")
            price = route.get("price")
            price_text = f"¥{price:.0f}/人单程" if isinstance(price, (int,float)) else "票价待查"
            intercity_metrics = [price_text]
            if route.get("distance_m"):
                intercity_metrics.append(f"{float(route['distance_m'])/1000:.0f} km")
            if route.get("duration_s"):
                intercity_metrics.append(f"约 {round(float(route['duration_s'])/3600,1)} 小时")
            title = f"{transport['origin']} → {transport.get('destination', plan['requirements']['destination'])}  ·  {mode}  ·  " + " · ".join(intercity_metrics)
            detail = " + ".join(filter(None, [first_segment.get("airlines"), first_segment.get("name")]))
            stations = " → ".join(filter(None, [first_segment.get("departure_station"), last_segment.get("arrive_station")]))
            times = " → ".join(filter(None, [first_segment.get("departure_time"), last_segment.get("arrive_time")]))
            detail = "  ·  ".join(filter(None, [detail, stations, times])) or "具体班次、余票与票务规则以承运方页面为准"
            if first_segment.get("mode") == "flight":
                detail += "  ·  行李额按航司规则确认"
            draw.rounded_rectangle((76, 202, 1124, 270), radius=21, fill="#FFF7EC")
            self._draw_vehicle(draw, "flight" if any(item.get("mode") == "flight" for item in segments) else "train", 111, 235, .62)
            draw.text((151, 209), title[:66], font=self.font(20, True), fill="#835D49")
            draw.text((151, 240), detail[:82], font=self.font(17), fill="#8B745F")

        # 地图卡片使用柔和地貌、路线交通贴纸和编号站点，避免留下一片空白。
        map_box = (62, 292, 1138, 930)
        color = PALETTE[(day["day"]-1) % len(PALETTE)]
        map_size = (map_box[2]-map_box[0], map_box[3]-map_box[1])
        scenic = bool(background_path and Path(background_path).is_file())
        if scenic:
            with Image.open(background_path) as source:
                map_bg = ImageOps.fit(source.convert("RGB"), map_size, method=Image.Resampling.LANCZOS)
            # 略降背景对比度，让真实行程的路线、编号和费用始终可读。
            map_bg = Image.blend(map_bg, Image.new("RGB", map_size, "#FFFDF4"), .16)
        else:
            map_bg = Image.new("RGB", map_size, "#E9F3F1")
        mask = Image.new("L", map_bg.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, map_bg.width-1, map_bg.height-1), radius=34, fill=255)
        image.paste(map_bg, (map_box[0], map_box[1]), mask)
        draw = ImageDraw.Draw(image)
        # 有目的地插画时不再叠画通用山形和随机小建筑，避免画面杂乱。
        if not scenic:
            scenery = Image.new("RGB", image.size, "#EAF4F2")
            self._draw_landscape(ImageDraw.Draw(scenery), map_box, color)
            image.paste(scenery.crop(map_box), (map_box[0], map_box[1]), mask)
        draw = ImageDraw.Draw(image)

        lat0 = sum(p["lat"] for p in points) / len(points)
        factor = math.cos(math.radians(lat0))
        geo = [(p["lng"] * factor, p["lat"]) for p in points]
        minx, maxx = min(x for x, _ in geo), max(x for x, _ in geo)
        miny, maxy = min(y for _, y in geo), max(y for _, y in geo)
        sx, sy = map_box[2]-map_box[0]-150, map_box[3]-map_box[1]-150
        scale = min(sx / max(maxx-minx, .006), sy / max(maxy-miny, .006))
        cx, cy = (map_box[0]+map_box[2])/2, (map_box[1]+map_box[3])/2
        def xy(lng, lat):
            return (cx + (lng*factor-(minx+maxx)/2)*scale,
                    cy - (lat-(miny+maxy)/2)*scale)

        # 从真实景点名生成不同的山水、古街、塔寺、桥和展馆小景，先选离站点较远的空位。
        raw_marker_points = [xy(point["lng"], point["lat"]) for point in points]
        scene_slots = [(map_box[0]+x, map_box[1]+y) for x,y in
            ((135,150),(350,155),(565,150),(790,150),(990,155),(215,355),(835,355))]
        used_scenes = []
        for index, poi in enumerate([] if scenic else stops[:3]):
            candidates = []
            for sx0, sy0 in scene_slots:
                clearance = min((math.hypot(sx0-mx,sy0-my) for mx,my in raw_marker_points), default=999)
                scene_clearance = min((math.hypot(sx0-ux,sy0-uy) for ux,uy in used_scenes), default=999)
                candidates.append((min(clearance, scene_clearance), sx0, sy0))
            _, scene_x, scene_y = max(candidates, key=lambda item:item[0])
            used_scenes.append((scene_x,scene_y))
            draw.ellipse((scene_x-76,scene_y-46,scene_x+76,scene_y+48), fill="#FFFDF6", outline="#FFFFFF", width=4)
            self._draw_landmark(draw, (scene_x,scene_y-5), self._landmark_kind(poi.get("name", "")),
                PALETTE[(day["day"]+index) % len(PALETTE)], .66)

        route_layer = Image.new("RGBA", image.size)
        route_draw = ImageDraw.Draw(route_layer)
        by_id = {p["id"]: p for p in points}
        start_leg = day.get("start_leg") or {}
        if start_point and stops:
            path = start_leg.get("geometry") or []
            if len(path) >= 2:
                coords = [xy(*point) for point in path]
                route_draw.line(coords, fill=(255,255,255,230), width=16, joint="curve")
                route_draw.line(coords, fill="#477F9C", width=9, joint="curve")
            else:
                x1, y1 = xy(start_point["lng"], start_point["lat"])
                x2, y2 = xy(stops[0]["lng"], stops[0]["lat"])
                route_draw.line((x1,y1,x2,y2), fill=(255,255,255,230), width=14)
                route_draw.line((x1,y1,x2,y2), fill="#477F9C", width=7)
        for leg in day.get("legs", []):
            route = leg.get("recommended", {})
            path = route.get("geometry") or []
            if len(path) >= 2:
                coords = [xy(*point) for point in path]
                route_draw.line(coords, fill=(255, 255, 255, 230), width=16, joint="curve")
                route_draw.line(coords, fill=color, width=9, joint="curve")
            elif leg.get("from_id") in by_id and leg.get("to_id") in by_id:
                a, b = by_id[leg["from_id"]], by_id[leg["to_id"]]
                x1, y1 = xy(a["lng"], a["lat"])
                x2, y2 = xy(b["lng"], b["lat"])
                route_draw.line((x1, y1, x2, y2), fill=(255,255,255,230), width=14)
                route_draw.line((x1, y1, x2, y2), fill=color, width=7)
        route_crop = route_layer.crop(map_box)
        image.paste(route_crop, (map_box[0], map_box[1]), route_crop)
        draw = ImageDraw.Draw(image)

        markers, occupied = [], []
        for index, point in enumerate(points):
            actual_x, actual_y = xy(point["lng"], point["lat"])
            x, y = actual_x, actual_y
            # 同点或近邻候选用引线分散到空位，避免编号圆点互相遮挡。
            if any(math.hypot(x-ox, y-oy) < 76 for ox, oy in occupied):
                candidates = []
                for radius in (84, 132, 180):
                    for angle in range(0, 360, 30):
                        theta = math.radians(angle)
                        candidate_x = min(max(actual_x+math.cos(theta)*radius, map_box[0]+42), map_box[2]-42)
                        candidate_y = min(max(actual_y+math.sin(theta)*radius, map_box[1]+42), map_box[3]-42)
                        clearance = min((math.hypot(candidate_x-ox, candidate_y-oy) for ox,oy in occupied), default=999)
                        candidates.append((clearance, candidate_x, candidate_y))
                _, x, y = max(candidates, key=lambda item: item[0])
            if math.hypot(x-actual_x, y-actual_y) > 2:
                draw.line((actual_x, actual_y, x, y), fill="white", width=6)
                draw.line((actual_x, actual_y, x, y), fill=color, width=3)
            occupied.append((x, y))
            is_start = point.get("id") == start_id
            is_hotel = index >= len(stops) and not is_start
            number = "起" if is_start else (f"H{index-len(stops)+1}" if is_hotel else str(index+1))
            radius = 30
            draw.ellipse((x-radius+4,y-radius+6,x+radius+4,y+radius+6), fill="#9CB0BC")
            draw.ellipse((x-radius,y-radius,x+radius,y+radius), fill="#E9A976" if is_hotel else color, outline="white", width=5)
            draw.text((x, y), number, font=self.font(23, True), fill="white", anchor="mm")
            markers.append({"id": point["id"], "x": x/width, "y": y/height, "label": number})
        draw.rounded_rectangle((82, 306, 320, 356), radius=20, fill="#FFFCF6")
        draw.text((104, 316), "今日路线手账", font=smallfont, fill=INK)
        draw.rounded_rectangle((822, 306, 1118, 356), radius=20, fill="#FFFCF6")
        draw.text((841, 316), "依编号串联 · 线路示意", font=self.font(19), fill=MUTED)

        # 沿线路贴上交通方式、距离和费用；Q 版小车明确区分步行、公交、火车与飞机。
        badge_boxes = []
        def route_badge(cx, cy, mode, distance, price=None, duration=None, alternate_price=None):
            mode_key = str(mode or "").lower()
            vehicle_mode = "flight" if mode_key in ("flight", "plane") else "train" if mode_key in ("train", "rail") else "taxi" if mode_key in ("driving", "taxi") else "bus" if mode_key in ("transit", "bus", "coach") else "walk"
            info = [MODE.get(mode_key, "公共交通" if vehicle_mode == "bus" else "步行")]
            if distance is not None:
                info.append(f"{float(distance)/1000:.1f} km")
            if duration:
                info.append(f"{round(float(duration)/60)} 分")
            if price is not None:
                info.append(f"¥{float(price):.0f}")
            elif alternate_price is not None:
                info.append(f"公交备选 ¥{float(alternate_price):.0f}")
            text = " · ".join(info)
            label_font = self.font(17, True)
            box_w = min(620, max(240, draw.textbbox((0, 0), text, font=label_font)[2]+86))
            candidates = [(cx,cy),(cx,cy-105),(cx+145,cy),(cx,cy+105),(cx-145,cy)]
            def candidate_score(candidate):
                px, py = candidate
                px = min(max(px, map_box[0]+box_w/2+16), map_box[2]-box_w/2-16)
                py = min(max(py, map_box[1]+93), map_box[3]-72)
                marker_clearance = min((math.hypot(px-ox, py-oy) for ox,oy in occupied), default=999)
                box = (px-box_w/2, py-27, px+box_w/2, py+27)
                overlap = sum(not (box[2] < old[0] or box[0] > old[2] or box[3] < old[1] or box[1] > old[3]) for old in badge_boxes)
                return marker_clearance - overlap*500, px, py
            _, cx, cy = max((candidate_score(candidate) for candidate in candidates), key=lambda item:item[0])
            x0 = int(cx-box_w/2)
            y0 = int(cy-27)
            badge_boxes.append((x0,y0,x0+box_w,y0+54))
            draw.rounded_rectangle((x0, y0, x0+box_w, y0+54), radius=22, fill="#FFFCF6", outline="#FFFFFF", width=3)
            self._draw_vehicle(draw, vehicle_mode, x0+34, y0+27, .42)
            draw.text((x0+63, y0+14), text, font=label_font, fill=INK)

        if start_point and stops:
            a = xy(start_point["lng"], start_point["lat"])
            b = xy(stops[0]["lng"], stops[0]["lat"])
            route_badge((a[0]+b[0])/2, (a[1]+b[1])/2, start_leg.get("mode"), start_leg.get("distance_m"), start_leg.get("price"), start_leg.get("duration_s"))
        for i, leg in enumerate(day.get("legs", [])):
            route = leg.get("recommended", {})
            a = by_id.get(leg.get("from_id")); b = by_id.get(leg.get("to_id"))
            if a and b:
                ax, ay = xy(a["lng"], a["lat"]); bx, by = xy(b["lng"], b["lat"])
                alternatives = leg.get("alternatives", [])
                transit = next((item for item in alternatives if item.get("mode") == "transit"), {})
                taxi = route.get("taxi_estimate") or transit.get("taxi_estimate") or {}
                price = route.get("price")
                if route.get("mode") == "transit" and price is None:
                    price = transit.get("price")
                if route.get("mode") == "driving" and taxi.get("total_price") is not None:
                    price = taxi["total_price"]
                alternate_price = transit.get("price") if route.get("mode") != "transit" else None
                route_badge((ax+bx)/2, (ay+by)/2, route.get("mode"), route.get("distance_m"),
                    price, route.get("duration_s"), alternate_price)

        # 景点名称也出现在画面内。先测量文字，再避开交通贴纸与其他站点标签。
        label_boxes = list(badge_boxes)
        for index, point in enumerate(points):
            if index >= len(stops) and point.get("id") != start_id:
                continue
            mx, my = occupied[index]
            name = str(point.get("name") or "起点")[:12]
            label_font = self.font(20, True)
            label_width = min(330, max(112, draw.textbbox((0, 0), name, font=label_font)[2] + 38))
            candidates = [(mx+42,my-58),(mx+42,my+35),(mx-label_width-42,my-58),
                          (mx-label_width-42,my+35),(mx-label_width/2,my-93)]
            def label_score(candidate):
                lx, ly = candidate
                lx = min(max(lx,map_box[0]+12),map_box[2]-label_width-12)
                ly = min(max(ly,map_box[1]+66),map_box[3]-47)
                box = (lx,ly,lx+label_width,ly+41)
                overlap = sum(not (box[2]+7 < old[0] or box[0]-7 > old[2] or
                    box[3]+7 < old[1] or box[1]-7 > old[3]) for old in label_boxes)
                pin_overlap = sum(box[0]-12 < px < box[2]+12 and box[1]-12 < py < box[3]+12
                    for j,(px,py) in enumerate(occupied) if j != index)
                return (-overlap*1000-pin_overlap*500, -abs(lx-mx), lx, ly, box)
            _, _, lx, ly, box = max((label_score(c) for c in candidates), key=lambda c:(c[0],c[1]))
            label_boxes.append(box)
            draw.rounded_rectangle(box, radius=17, fill="#FFFDF6", outline="#FFFFFF", width=2)
            draw.text((lx+18,ly+9), name, font=label_font, fill=INK)

        # 清单用编号与地图对应，标题、路线耗时和住宿候选均独立排版，不压在地图上。
        draw.text((78, 966), "今天从哪里出发", font=sectionfont, fill=INK)
        y = 1022
        start_leg = day.get("start_leg") or {}
        if start_point:
            start_name = day.get("start_label") or start_point.get("name") or "市区参考起点"
            start_mode = MODE.get(start_leg.get("mode"), "待查询")
            start_distance = start_leg.get("distance_m")
            start_duration = start_leg.get("duration_s")
            transit_price = start_leg.get("price")
            taxi = start_leg.get("taxi_estimate") or {}
            metrics = []
            if start_distance is not None:
                metrics.append(f"{start_distance/1000:.1f} km / {round((start_duration or 0)/60)} 分钟")
            if transit_price is not None:
                metrics.append(f"公共交通 ¥{float(transit_price):.0f}")
            if taxi.get("total_price") is not None:
                metrics.append(f"打车约 ¥{float(taxi['total_price']):.0f}")
            draw.rounded_rectangle((72, y, 1128, y+88), radius=20, fill="#FFF0E8")
            draw.text((96, y+8), f"起点  {start_name}  →  {stops[0]['name'][:20]}", font=self.font(23, True), fill=INK)
            detail = " · ".join([start_mode, *metrics]) or "路线待查询"
            draw.text((98, y+48), detail[:70], font=self.font(18), fill="#A36B52")
            y += 98
        elif day["day"] > 1:
            draw.rounded_rectangle((72, y, 1128, y+56), radius=20, fill="#FFF0E8")
            draw.text((96, y+13), f"起点  {day.get('start_label', '目的地市区')} → {stops[0]['name'][:20]}  ·  起点路线暂未取得", font=smallfont, fill=INK)
            y += 65
        for i, poi in enumerate(stops):
            draw.rounded_rectangle((72, y, 1128, y+58), radius=20, fill="#F0F7F8")
            draw.ellipse((91,y+10,129,y+48), fill=color)
            draw.text((110, y+29), str(i+1), font=self.font(20, True), fill="white", anchor="mm")
            label = str(poi["name"])[:28]
            draw.text((148, y+11), f"{poi.get('suggested_time','')}  {label}", font=bodyfont, fill=INK)
            y += 66
            if i < len(day.get("legs", [])):
                route = day["legs"][i].get("recommended", {})
                detail_parts = [f"连接 {MODE.get(route.get('mode'), '交通')}  ·  {route.get('distance_m',0)/1000:.1f} km  ·  约 {round(route.get('duration_s',0)/60)} 分钟"]
                transit_alternative = next((alt for alt in day["legs"][i].get("alternatives", []) if alt.get("mode") == "transit"), {})
                if transit_alternative.get("price") is not None:
                    detail_parts.append(f"公交 ¥{float(transit_alternative['price']):.0f}")
                taxi = transit_alternative.get("taxi_estimate") or {}
                if taxi.get("total_price") is not None:
                    detail_parts.append(f"打车约 ¥{float(taxi['total_price']):.0f}")
                detail = "  ·  ".join(detail_parts)
                draw.text((156, y-8), detail, font=smallfont, fill=color)
                y += 27

        hotel_y = max(y+8, 1328)
        if hotels:
            draw.text((78, hotel_y), "附近住宿候选", font=self.font(30, True), fill="#7A624A")
            hotel_y += 48
            for i, hotel in enumerate(hotels[:3]):
                draw.rounded_rectangle((78, hotel_y, 1122, hotel_y+48), radius=17, fill="#FBF1E4")
                draw.text((100, hotel_y+8), f"H{i+1}  {str(hotel['name'])[:28]}  ·  候选位置，房价/空房待平台核验", font=smallfont, fill="#745A42")
                hotel_y += 55

        footer_y = height - 190
        draw.line((78, footer_y, 1122, footer_y), fill="#DCE6E8", width=2)
        draw.text((82, footer_y+20), "地点与路线来自百度地图 MCP；本图为旅行手账插画，不代替实时导航。", font=self.font(20), fill=MUTED)
        has_flight = any(seg.get("mode") == "flight" for seg in ((transport.get("recommended") or {}).get("segments") or []))
        baggage_note = "飞机托运行李额度需按所选航司规则确认；地图未返回免费行李额度。" if has_flight else "交通票价与班次以地图查询结果及承运方实时规则为准。"
        draw.text((82, footer_y+54), baggage_note, font=self.font(20), fill=MUTED)

        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        # 多次同时打开同一天地图时，使用独立临时文件后原子替换。
        temporary = output.with_name(f"{output.stem}.{uuid4().hex}.tmp")
        image.save(temporary, format="PNG")
        os.replace(temporary, output)
        return {"width": width, "height": height, "markers": markers, "expression": expression,
                "crs": "BD09", "schematic": True, "render_version": self.version,
                "scenic_background": scenic}
