"""智慧旅游景点库、双层攻略引擎、真实地理子地标与百度 MCP 实景导览服务。

复刻并适配自实训课智慧旅游板块：
- 120+ 全国热门景点库（覆盖 54 城）增量去重入库；
- 旗舰景区人工精校 GCJ-02 建筑坐标 + 其余景区百度 Place v2 检索与 spot_real_pois 缓存；
- 百度地图官方 MCP（Streamable HTTP, trust_env=False）单次会话并发拉取实时天气与真实道路轨迹（BD-09 → GCJ-02 纠偏 + 30 分钟 mcp_cache）；
- 游客端探索筛选、Top3 领奖台口碑榜单、收藏/打卡足迹与个人旅行空间（按账号隔离，不暴露底层监控日志）。
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from miaoban.agents.travel.provider import bd09_to_gcj02, gcj02_to_bd09
from miaoban.agents.travel.seed_spots import SEED_SPOTS
from miaoban.agents.travel.spot_guides import _infer_theme, get_spot_guide_and_map

logger = logging.getLogger(__name__)


class _RedactAkFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "ak=" not in record.getMessage().lower()


for _lname in ("httpx", "httpcore", "mcp.client.streamable_http"):
    _lg = logging.getLogger(_lname)
    if not any(isinstance(f, _RedactAkFilter) for f in _lg.filters):
        _lg.addFilter(_RedactAkFilter())


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_hot_score(rating: float, view_count: int, favorite_count: int) -> float:
    return round(float(rating) * 20.0 + int(view_count) * 0.015 + int(favorite_count) * 0.05, 2)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
    )
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _infer_node_type(name: str, tag: str = "") -> str:
    txt = f"{name} {tag}"
    if any(k in txt for k in ("地铁", "站", "公交", "停车")):
        return "metro"
    if any(k in txt for k in ("索道", "缆车", "过山车", "极速", "飞跃", "天梯")):
        return "cablecar"
    if any(k in txt for k in ("塔", "楼", "阁", "灯塔")):
        return "pagoda"
    if any(k in txt for k in ("宫", "殿", "城堡", "博物馆", "纪念馆", "陵", "寺", "庙", "院")):
        return "palace"
    if any(k in txt for k in ("亭", "台", "廊", "桥")):
        return "pavilion"
    if any(k in txt for k in ("门", "坊", "入口", "检票", "广场")):
        return "gate"
    if any(k in txt for k in ("湖", "池", "海", "滩", "溪", "泉", "瀑", "湾", "岛", "码头", "喷泉")):
        return "lake"
    if any(k in txt for k in ("剧场", "音乐", "舞台", "演出", "秀")):
        return "stage"
    if any(k in txt for k in ("食", "街", "巷", "茶", "餐厅", "咖啡", "夜市", "市集")):
        return "food"
    if any(k in txt for k in ("峰", "山", "谷", "林", "崖", "洞")):
        return "nature"
    return "viewpoint"


# 旗舰景区精准真实 GCJ-02 建筑坐标
CURATED_REAL_GEO: dict[str, dict[str, Any]] = {
    "上海迪士尼度假区": {
        "center": [31.1434, 121.6580],
        "zoom": 16,
        "nodes": [
            {"id": "n1", "name": "迪士尼地铁站·主入口", "type": "metro", "lat": 31.1413, "lng": 121.6626, "stay_min": 15, "highlight": "11号线直达入园起点", "desc": "地铁11号线迪士尼站出站步行5分钟即达主检票口与蒸汽船米奇喷泉。", "photo_tip": "进园第一站必在蒸汽船米奇喷泉与钟楼前合影。", "is_must": True},
            {"id": "n2", "name": "米奇大街", "type": "gate", "lat": 31.1422, "lng": 121.6581, "stay_min": 30, "highlight": "梦幻童话迎宾大道", "desc": "全球迪士尼首个以米奇和伙伴们为主题的迎宾大道，汇聚甜心糖果屋与帕帕里诺冰激凌。", "photo_tip": "清晨刚开园时顺光拍米奇花坛与远处的奇幻童话城堡同框。", "is_must": True},
            {"id": "n3", "name": "奇幻童话城堡", "type": "palace", "lat": 31.1449, "lng": 121.6579, "stay_min": 50, "highlight": "全球最高迪士尼城堡", "desc": "上海迪士尼C位地标，内设漫游童话时光与皇家宴会厅，夜晚奇梦之光幻影烟花秀在此上演。", "photo_tip": "城堡前奇想花园水池倒影与右侧爱丽丝迷宫入口最出片。", "is_must": True},
            {"id": "n4", "name": "疯狂动物城", "type": "pavilion", "lat": 31.1476, "lng": 121.6597, "stay_min": 75, "highlight": "全球首座实景主题区", "desc": "1:1 还原电影街景，王牌项目「热力追踪」沉浸感爆棚，还能打卡爪爪冰棍。", "photo_tip": "大象甜品店门口和动物城天际线主街随手拍都是电影画面。", "is_must": True},
            {"id": "n5", "name": "创极速光轮（明日世界）", "type": "cablecar", "lat": 31.1448, "lng": 121.6623, "stay_min": 65, "highlight": "科幻光影极速过山车", "desc": "俯卧式光轮摩托以近百公里时速冲出蓝色流线型穹顶，科技感与刺激感拉满。", "photo_tip": "夜晚蓝色穹顶全亮时拍科幻剪影极其震撼。", "is_must": True},
            {"id": "n6", "name": "翱翔·飞跃地平线", "type": "stage", "lat": 31.1440, "lng": 121.6542, "stay_min": 70, "highlight": "全园人气第一5D球幕", "desc": "悬空滑翔穿越埃菲尔铁塔、非洲草原、长城与上海夜景，配以微风与青草香氛。", "photo_tip": "建议入园首冲或看准午间低谷排队，尽量坐第一排视野无遮挡。", "is_must": True},
            {"id": "n7", "name": "加勒比海盗·沉落宝藏之战", "type": "lake", "lat": 31.1462, "lng": 121.6548, "stay_min": 55, "highlight": "裸眼巨幕沉船海战", "desc": "乘海盗船潜入海底深渊与杰克船长并肩作战，巨型球幕与实景海盗船令人惊叹。", "photo_tip": "宝藏湾海盗船甲板和巴波萨烧烤餐厅非常适合拍冒险风照片。", "is_must": True},
            {"id": "n8", "name": "迪士尼小镇·星愿湖", "type": "food", "lat": 31.1398, "lng": 121.6584, "stay_min": 45, "highlight": "湖畔餐饮与大鸭子打卡", "desc": "免票开放的欧风步行小镇与星愿湖，中午可凭门票二次入园出来吃高性价比美食。", "photo_tip": "傍晚在星愿湖栈道拍巨型唐老鸭与晚霞倒影。", "is_must": False},
        ],
        "routes": [
            {"id": "r_vip", "name": "特种兵逆时针刷项精华线", "color": "#ec4899", "mode": "高效刷项目", "duration": "约 8.5 小时", "distance": "约 4.6 km", "difficulty": "适中", "summary": "入园直冲明日世界创极速光轮→疯狂动物城热力追踪→加勒比海盗→飞跃地平线→城堡烟花。", "stops": ["n1", "n2", "n5", "n4", "n7", "n6", "n3"]},
            {"id": "r_family", "name": "亲子童话轻松畅玩线", "color": "#3b82f6", "mode": "亲子慢游", "duration": "约 6.5 小时", "distance": "约 3.2 km", "difficulty": "轻松", "summary": "米奇大街→奇幻童话城堡→疯狂动物城→中午去迪士尼小镇午餐→星愿湖散步看烟花。", "stops": ["n1", "n2", "n3", "n4", "n8"]},
        ],
    },
    "钟山风景区·中山陵": {
        "center": [32.0595, 118.8515],
        "zoom": 15,
        "nodes": [
            {"id": "n1", "name": "下马坊地铁站", "type": "metro", "lat": 32.0454, "lng": 118.8473, "stay_min": 10, "highlight": "2号线景区南门枢纽", "desc": "地铁2号线下马坊站出站即达钟山风景区南入口，旁边设有观光车乘车点与游客中心。", "photo_tip": "入口古牌坊与梧桐林荫道极具金陵韵味。", "is_must": True},
            {"id": "n2", "name": "美龄宫", "type": "palace", "lat": 32.0531, "lng": 118.8475, "stay_min": 50, "highlight": "小红山法桐宝石项链", "desc": "民国小红山官邸，航拍宛如翡翠项链镶嵌紫金山间，室内完整保留宴会厅与书房。", "photo_tip": "二楼凸出回廊与绿琉璃瓦屋檐上午光线最柔和。", "is_must": True},
            {"id": "n3", "name": "明孝陵·石象路", "type": "gate", "lat": 32.0578, "lng": 118.8434, "stay_min": 90, "highlight": "南京最美600米神道", "desc": "世界文化遗产朱元璋陵寝，600米石象路两侧石兽林立，深秋红枫银杏如油画。", "photo_tip": "早上7点前光线斜穿树影洒在石象上，人少景绝。", "is_must": True},
            {"id": "n4", "name": "博爱坊·中山陵祭堂", "type": "palace", "lat": 32.0644, "lng": 118.8548, "stay_min": 75, "highlight": "392级台阶俯瞰金陵", "desc": "依紫金山南麓而筑的宏伟建筑群，登392级台阶至祭堂，回望只见平台不见阶梯。", "photo_tip": "祭堂平台远眺南京城天际线视野极其开阔。", "is_must": True},
            {"id": "n5", "name": "中山陵音乐台", "type": "stage", "lat": 32.0616, "lng": 118.8568, "stay_min": 45, "highlight": "白鸽盘旋半圆回廊", "desc": "中西合璧半圆形露天剧场，紫藤长廊与大片草坪间成群白鸽起舞，浪漫治愈。", "photo_tip": "上午9-11点在草坪低角度连拍白鸽齐飞与照壁。", "is_must": True},
            {"id": "n6", "name": "紫金山索道", "type": "cablecar", "lat": 32.0695, "lng": 118.8495, "stay_min": 40, "highlight": "凌空穿行紫金山林海", "desc": "全国最长单线循环观光索道，穿行苍翠松林直达头陀岭，一览玄武湖与主城全景。", "photo_tip": "下山方向面向主城与紫峰大厦，黄昏日落最绝。", "is_must": False},
            {"id": "n7", "name": "流徽榭（水榭）", "type": "lake", "lat": 32.0566, "lng": 118.8597, "stay_min": 30, "highlight": "水杉湖畔静谧水亭", "desc": "藏于水杉林间的白色滨水凉亭，碧水倒映杉林与青山，是暴走途中的绝佳歇脚点。", "photo_tip": "湖对岸拍白色水榭与水杉对称倒影极具诗意。", "is_must": False},
            {"id": "n8", "name": "灵谷寺·无梁殿", "type": "pagoda", "lat": 32.0560, "lng": 118.8698, "stay_min": 65, "highlight": "明代无梁殿与萤火虫谷", "desc": "明代全砖砌无梁殿建筑奇迹与九层灵谷塔，夏夜森林萤火虫星海闻名全国。", "photo_tip": "登灵谷塔顶360°俯瞰紫金山苍翠林海。", "is_must": True},
        ],
        "routes": [
            {"id": "r_shuttle", "name": "观光车全景精华线", "color": "#a855f7", "mode": "观光车 + 步行", "duration": "约 5.5 小时", "distance": "约 6.8 km", "difficulty": "轻松", "summary": "复刻景区观光车黄金动线：下马坊→美龄宫→中山陵→音乐台→流徽榭→灵谷寺。", "stops": ["n1", "n2", "n4", "n5", "n7", "n8"]},
            {"id": "r_heritage", "name": "世界遗产人文深度线", "color": "#f59e0b", "mode": "步行 + 索道", "duration": "约 6.5 小时", "distance": "约 8.2 km", "difficulty": "适中", "summary": "串联明孝陵石象路、紫金山索道登顶全景、中山陵祭堂与音乐台白鸽。", "stops": ["n1", "n3", "n6", "n4", "n5"]},
        ],
    },
    "故宫博物院": {
        "center": [39.9180, 116.3970],
        "zoom": 16,
        "nodes": [
            {"id": "n1", "name": "午门（唯一检票口）", "type": "gate", "lat": 39.9130, "lng": 116.3970, "stay_min": 20, "highlight": "五凤楼宏伟入口", "desc": "紫禁城正南门，凹字形城台气势恢宏，也是重磅特展主展厅。", "photo_tip": "进午门后拍内金水桥与太和门对称中轴。", "is_must": True},
            {"id": "n2", "name": "太和殿（金銮殿）", "type": "palace", "lat": 39.9163, "lng": 116.3970, "stay_min": 45, "highlight": "三大殿之首", "desc": "中国现存最大木结构大殿，汉白玉三层须弥座威严无比。", "photo_tip": "太和殿广场东南角斜拍重檐庑殿顶最震撼。", "is_must": True},
            {"id": "n3", "name": "中和殿·保和殿", "type": "palace", "lat": 39.9178, "lng": 116.3970, "stay_min": 35, "highlight": "250吨云龙大石雕", "desc": "保和殿北侧台阶中央镶嵌紫禁城最大整块汉白玉九龙御路石雕。", "photo_tip": "绕至保和殿后方仰拍九龙云纹石刻细节。", "is_must": True},
            {"id": "n4", "name": "乾清宫·坤宁宫", "type": "palace", "lat": 39.9197, "lng": 116.3970, "stay_min": 40, "highlight": "正大光明匾", "desc": "内廷后三宫核心，乾清宫正大光明匾后曾藏清代秘密立储建储匣。", "photo_tip": "乾清门铜鎏金狮子与红墙门洞构图极佳。", "is_must": True},
            {"id": "n5", "name": "珍宝馆（宁寿宫）", "type": "pavilion", "lat": 39.9192, "lng": 116.4006, "stay_min": 65, "highlight": "九龙壁与皇室奇珍", "desc": "乾隆养老宫殿区，九龙壁、珍妃井与无数金玉皇室珍宝汇聚于此。", "photo_tip": "晴天上午阳光直射九龙壁琉璃色彩最通透。", "is_must": True},
            {"id": "n6", "name": "慈宁宫·寿康宫", "type": "palace", "lat": 39.9182, "lng": 116.3935, "stay_min": 45, "highlight": "西路静谧红墙花苑", "desc": "西路太后宫苑与雕塑馆，红墙夹道人少静谧，秋日银杏满院金黄。", "photo_tip": "西六宫红墙夹道是拍古风人像的绝佳秘境。", "is_must": False},
            {"id": "n7", "name": "御花园", "type": "nature", "lat": 39.9219, "lng": 116.3970, "stay_min": 35, "highlight": "堆秀山与古柏奇石", "desc": "明清帝后游赏休憩的皇家花园，万春亭、千秋亭与连理柏精巧雅致。", "photo_tip": "千秋亭藻井与古柏红墙极具中式园林意境。", "is_must": True},
            {"id": "n8", "name": "神武门与角楼", "type": "gate", "lat": 39.9233, "lng": 116.3970, "stay_min": 25, "highlight": "护城河角楼倒影", "desc": "紫禁城北门出口，对面即景山公园，向西步行至西北角楼可拍绝美倒影。", "photo_tip": "日落蓝调时刻西北角楼护城河倒影堪称北京名片。", "is_must": True},
        ],
        "routes": [
            {"id": "r_axis", "name": "皇家经典中轴线（半日）", "color": "#ef4444", "mode": "步行游览", "duration": "约 3.5 小时", "distance": "约 2.4 km", "difficulty": "轻松", "summary": "午门→太和殿→保和殿→乾清宫→御花园→神武门，贯通紫禁城磅礴中轴。", "stops": ["n1", "n2", "n3", "n4", "n7", "n8"]},
            {"id": "r_deep", "name": "珍宝馆+东西六宫深度线", "color": "#f59e0b", "mode": "深度慢游", "duration": "约 5.5 小时", "distance": "约 4.1 km", "difficulty": "适中", "summary": "中轴线叠加慈宁宫西路与珍宝馆九龙壁，一次看尽紫禁城核心珍藏。", "stops": ["n1", "n6", "n2", "n3", "n5", "n4", "n7", "n8"]},
        ],
    },
    "杭州西湖风景名胜区": {
        "center": [30.2460, 120.1480],
        "zoom": 14,
        "nodes": [
            {"id": "n1", "name": "断桥残雪·白堤", "type": "gate", "lat": 30.2586, "lng": 120.1516, "stay_min": 35, "highlight": "白蛇传浪漫起点", "desc": "西湖北岸经典入口，沿白堤漫步桃柳夹岸，远眺保俶塔与宝石山。", "photo_tip": "清晨薄雾中的断桥倒影人少意境绝佳。", "is_must": True},
            {"id": "n2", "name": "孤山·平湖秋月", "type": "pavilion", "lat": 30.2528, "lng": 120.1449, "stay_min": 40, "highlight": "临水赏月最佳平台", "desc": "孤山南麓临水平台，背倚西泠印社，三面临湖视野极为开阔。", "photo_tip": "黄昏夕阳剪影与湖面游船同框极美。", "is_must": True},
            {"id": "n3", "name": "曲院风荷·苏堤", "type": "nature", "lat": 30.2498, "lng": 120.1338, "stay_min": 55, "highlight": "六桥烟柳画中行", "desc": "2.8公里苏堤贯穿西湖南北，夏季曲院风荷荷花连天接碧。", "photo_tip": "在映波桥或锁澜桥远拍雷峰塔与湖光山色。", "is_must": True},
            {"id": "n4", "name": "三潭印月（小瀛洲）", "type": "lake", "lat": 30.2392, "lng": 120.1445, "stay_min": 60, "highlight": "一元人民币背景", "desc": "西湖湖心最大岛屿，岛中有湖、湖中有岛，三座石塔伫立碧波。", "photo_tip": "岛南端我心相印亭前是1元纸币同款打卡机位。", "is_must": True},
            {"id": "n5", "name": "花港观鱼", "type": "nature", "lat": 30.2323, "lng": 120.1384, "stay_min": 40, "highlight": "红鱼池与牡丹园", "desc": "苏堤南端经典园林，红鱼成群游弋绿波，春季樱花海棠满园。", "photo_tip": "红鱼池木桥俯拍锦鲤与水面倒影。", "is_must": False},
            {"id": "n6", "name": "雷峰塔景区", "type": "pagoda", "lat": 30.2312, "lng": 120.1489, "stay_min": 55, "highlight": "西湖全景制高点", "desc": "南屏山夕照峰巅五层八角金塔，电梯直达顶层360°俯瞰整座西湖。", "photo_tip": "雷峰塔四层平台拍三潭印月与苏堤全景绝美。", "is_must": True},
            {"id": "n7", "name": "湖滨音乐喷泉", "type": "viewpoint", "lat": 30.2540, "lng": 120.1615, "stay_min": 35, "highlight": "日落与19:30喷泉秀", "desc": "西湖东岸繁华湖滨步道，每晚19:30上演音乐喷泉，集贤亭日落封神。", "photo_tip": "在集贤亭拍日落晚霞剪影堪称西湖天花板。", "is_must": True},
        ],
        "routes": [
            {"id": "r_classic", "name": "西湖十景水陆环游线", "color": "#06b6d4", "mode": "漫步 + 游船", "duration": "约 5 小时", "distance": "约 7.8 km", "difficulty": "轻松", "summary": "断桥白堤→孤山→乘船登三潭印月→花港观鱼→雷峰塔→湖滨夜景。", "stops": ["n1", "n2", "n4", "n5", "n6", "n7"]},
            {"id": "r_bike", "name": "苏堤白堤森系骑行线", "color": "#10b981", "mode": "骑行 + 步行", "duration": "约 3.5 小时", "distance": "约 8.6 km", "difficulty": "轻松", "summary": "沿白堤、孤山、曲院风荷与苏堤六桥一路看尽西湖烟柳画桥。", "stops": ["n1", "n2", "n3", "n5", "n6"]},
        ],
    },
}


def _nearest_neighbor_order(nodes: list[dict[str, Any]]) -> list[str]:
    if len(nodes) <= 2:
        return [n["id"] for n in nodes]
    remaining = list(nodes)
    ordered = [remaining.pop(0)]
    while remaining:
        last = ordered[-1]
        remaining.sort(key=lambda x: haversine_km(last["lat"], last["lng"], x["lat"], x["lng"]))
        ordered.append(remaining.pop(0))
    return [n["id"] for n in ordered]


def _route_distance_km(node_map: dict[str, dict[str, Any]], stop_ids: list[str]) -> float:
    total = 0.0
    for i in range(len(stop_ids) - 1):
        a = node_map.get(stop_ids[i])
        b = node_map.get(stop_ids[i + 1])
        if a and b:
            total += haversine_km(a["lat"], a["lng"], b["lat"], b["lng"])
    return round(max(0.6, total * 1.25), 1)


def _build_routes_from_nodes(nodes: list[dict[str, Any]], base_routes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    node_map = {n["id"]: n for n in nodes}
    full_stops = _nearest_neighbor_order(nodes)
    full_dist = _route_distance_km(node_map, full_stops)
    full_hours = max(2.0, round(full_dist * 0.45 + len(full_stops) * 0.35, 1))
    short_stops = full_stops[: max(3, min(5, len(full_stops)))]
    short_dist = _route_distance_km(node_map, short_stops)
    short_hours = max(1.5, round(short_dist * 0.45 + len(short_stops) * 0.35, 1))
    c1 = base_routes[0]["color"] if base_routes else "#8b5cf6"
    c2 = base_routes[1]["color"] if len(base_routes) > 1 else "#10b981"
    return [
        {
            "id": "r_real_full",
            "name": "实景全景串联线",
            "color": c1,
            "mode": "步行 + 景区交通",
            "duration": f"约 {full_hours} 小时",
            "distance": f"约 {full_dist} km",
            "difficulty": "适中" if full_dist > 4.5 else "轻松",
            "summary": f"按真实地理位置顺路串联 {len(full_stops)} 处周边实景地标与核心建筑，不走回头路。",
            "stops": full_stops,
        },
        {
            "id": "r_real_quick",
            "name": "核心地标轻松打卡线",
            "color": c2,
            "mode": "悠闲步行",
            "duration": f"约 {short_hours} 小时",
            "distance": f"约 {short_dist} km",
            "difficulty": "轻松",
            "summary": f"精选前 {len(short_stops)} 个高人气核心点位，节奏舒适适合半日深度拍照。",
            "stops": short_stops,
        },
    ]


def _extract_mcp_json(result: Any) -> dict[str, Any] | None:
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        return structured
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return parsed
            except (ValueError, TypeError):
                continue
    return None


def _no_proxy_client_factory(
    headers: dict[str, str] | None = None,
    timeout: httpx.Timeout | None = None,
    auth: httpx.Auth | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers=headers,
        timeout=timeout or httpx.Timeout(20.0, read=25.0),
        auth=auth,
        trust_env=False,
    )


async def _call_baidu_mcp_batch(ak: str, calls: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any] | None]:
    if not ak or not calls:
        return [None] * len(calls)
    url = "https://mcp.map.baidu.com/mcp?" + urlencode({"ak": ak})
    outputs: list[dict[str, Any] | None] = [None] * len(calls)
    try:
        async with streamablehttp_client(
            url,
            timeout=timedelta(seconds=18),
            sse_read_timeout=timedelta(seconds=25),
            httpx_client_factory=_no_proxy_client_factory,
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                async def _run_one(idx: int, tool_name: str, args: dict[str, Any]) -> None:
                    try:
                        res = await session.call_tool(tool_name, args)
                        parsed = _extract_mcp_json(res)
                        if isinstance(parsed, dict) and parsed.get("status", 0) in (0, "0"):
                            outputs[idx] = parsed
                    except Exception:
                        outputs[idx] = None

                await asyncio.gather(*(_run_one(i, name, args) for i, (name, args) in enumerate(calls)))
        return outputs
    except Exception as exc:
        logger.warning("Baidu Maps MCP batch failed: %s", type(exc).__name__)
        return outputs


def _parse_mcp_direction(raw: dict[str, Any]) -> dict[str, Any] | None:
    routes = (raw.get("result") or {}).get("routes") or []
    if not routes or not isinstance(routes[0], dict):
        return None
    route = routes[0]
    try:
        distance_m = float(route.get("distance", 0))
        duration_s = float(route.get("duration", 0))
    except (TypeError, ValueError):
        return None

    coords_gcj02: list[list[float]] = []
    instructions: list[str] = []

    def walk(steps: Any) -> None:
        if isinstance(steps, list):
            for st in steps:
                walk(st)
        elif isinstance(steps, dict):
            inst = re.sub(r"<[^>]+>", "", str(steps.get("instruction") or steps.get("instructions") or "")).strip()
            if inst:
                instructions.append(inst[:120])
            path = steps.get("path")
            if isinstance(path, str) and path:
                for pair in path.split(";"):
                    parts = pair.split(",")
                    if len(parts) != 2:
                        continue
                    try:
                        bd_lng, bd_lat = float(parts[0]), float(parts[1])
                        if -180 <= bd_lng <= 180 and -90 <= bd_lat <= 90:
                            glng, glat = bd09_to_gcj02(bd_lng, bd_lat)
                            if not coords_gcj02 or (
                                abs(coords_gcj02[-1][0] - glat) > 1e-6 or abs(coords_gcj02[-1][1] - glng) > 1e-6
                            ):
                                coords_gcj02.append([glat, glng])
                    except ValueError:
                        continue
            for key in ("steps", "sub_steps", "schemes"):
                if key in steps:
                    walk(steps[key])

    walk(route.get("steps") or [])
    if len(coords_gcj02) > 90:
        step_n = max(1, len(coords_gcj02) // 80)
        coords_gcj02 = coords_gcj02[::step_n] + [coords_gcj02[-1]]
    return {
        "distance_m": round(distance_m),
        "duration_s": round(duration_s),
        "duration_min": max(1, round(duration_s / 60.0)),
        "path": coords_gcj02,
        "instructions": instructions[:6],
    }


def _parse_mcp_weather(raw: dict[str, Any]) -> dict[str, Any] | None:
    result = raw.get("result") or {}
    if not isinstance(result, dict):
        return None
    now = result.get("now") or {}
    loc = result.get("location") or {}
    forecasts_raw = result.get("forecasts") or []
    if not now and not forecasts_raw:
        return None
    forecasts = [
        {
            "date": str(f.get("date") or ""),
            "week": str(f.get("week") or ""),
            "text_day": str(f.get("text_day") or ""),
            "text_night": str(f.get("text_night") or ""),
            "low": f.get("low"),
            "high": f.get("high"),
            "wc_day": str(f.get("wc_day") or ""),
        }
        for f in forecasts_raw[:4]
        if isinstance(f, dict)
    ]
    return {
        "city": str(loc.get("city") or loc.get("name") or ""),
        "district": str(loc.get("name") or ""),
        "temp": now.get("temp"),
        "feels_like": now.get("feels_like"),
        "text": str(now.get("text") or ""),
        "rh": now.get("rh"),
        "wind_class": str(now.get("wind_class") or ""),
        "wind_dir": str(now.get("wind_dir") or ""),
        "uptime": str(now.get("uptime") or ""),
        "forecasts": forecasts,
    }


class TravelSpotCatalog:
    """景点库 + 双层攻略 + 真实地标/MCP 缓存 + 收藏打卡服务（SQLite 持久化）。"""

    def __init__(self, db_path: Path, baidu_ak: str = "") -> None:
        self.db_path = Path(db_path)
        self.baidu_ak = baidu_ak
        self.cover_dir = self.db_path.parent / "travel_spot_covers"
        self.cover_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _db(self):
        conn = sqlite3.connect(self.db_path, timeout=20.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._db() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS scenic_spot (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    city TEXT NOT NULL,
                    category TEXT NOT NULL,
                    address TEXT NOT NULL DEFAULT '',
                    lng REAL,
                    lat REAL,
                    ticket_price REAL NOT NULL DEFAULT 0,
                    open_hours TEXT NOT NULL DEFAULT '08:30-17:30',
                    rating REAL NOT NULL DEFAULT 4.7,
                    view_count INTEGER NOT NULL DEFAULT 100,
                    favorite_count INTEGER NOT NULL DEFAULT 20,
                    hot_score REAL NOT NULL DEFAULT 95.0,
                    description TEXT NOT NULL DEFAULT '',
                    ai_recommend_reason TEXT NOT NULL DEFAULT '',
                    status INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_spot_name_city ON scenic_spot(name, city);

                CREATE TABLE IF NOT EXISTS spot_real_pois (
                    spot_id INTEGER PRIMARY KEY,
                    pois_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS mcp_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_spot_favorite (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL,
                    spot_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(username, spot_id)
                );

                CREATE TABLE IF NOT EXISTS user_spot_checkin (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL,
                    spot_id INTEGER NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            existing = {
                (r["name"], r["city"])
                for r in db.execute("SELECT name, city FROM scenic_spot").fetchall()
            }
            now = _now_iso()
            for item in SEED_SPOTS:
                if (item["name"], item["city"]) in existing:
                    continue
                hot = compute_hot_score(item["rating"], item["view_count"], item["favorite_count"])
                db.execute(
                    """
                    INSERT OR IGNORE INTO scenic_spot(
                        name, city, category, address, lng, lat, ticket_price, open_hours,
                        rating, view_count, favorite_count, hot_score, description,
                        ai_recommend_reason, status, created_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)
                    """,
                    (
                        item["name"], item["city"], item["category"], item["address"],
                        item["lng"], item["lat"], item["ticket_price"], item["open_hours"],
                        item["rating"], item["view_count"], item["favorite_count"], hot,
                        item["description"], item["ai_recommend_reason"], now,
                    ),
                )

    def _attach_cover(self, spot: dict[str, Any], fav_ids: set[int] | None = None) -> dict[str, Any]:
        theme = _infer_theme(spot)
        out = dict(spot)
        out["cover_theme"] = theme
        out["cover_asset"] = f"assets/travel_maps/map-{theme}.jpg"
        out["cover_url"] = f"/api/v1/travel/spots/{int(spot['id'])}/cover"
        if fav_ids is not None:
            out["is_favorited"] = int(spot["id"]) in fav_ids
        return out

    async def get_spot_cover_path(self, spot_id: int) -> Path | None:
        """为每个景点获取并本地持久化缓存专属的真实地标实景封面图（每个景区唯一不重复）。"""
        target = self.cover_dir / f"spot_{spot_id}.jpg"
        if target.is_file() and target.stat().st_size > 3000:
            return target
        spot = self.get_spot(spot_id)
        if not spot:
            return None
        city = str(spot.get("city") or "").strip()
        name = str(spot.get("name") or "").strip()
        queries = [
            f"{city} {name} 地标 实景 风景",
            f"{name} 景区 实景",
            f"{city} {name}",
        ]
        try:
            async with httpx.AsyncClient(
                timeout=10.0,
                follow_redirects=True,
                trust_env=False,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            ) as client:
                for q in queries:
                    url = "https://tse2.mm.bing.net/th?" + urlencode({
                        "q": q, "w": "720", "h": "420", "c": "7", "rs": "1", "p": "0",
                    })
                    resp = await client.get(url)
                    ctype = resp.headers.get("content-type", "").lower()
                    if resp.status_code == 200 and ctype.startswith("image/") and len(resp.content) > 3000:
                        tmp = target.with_suffix(".tmp")
                        tmp.write_bytes(resp.content)
                        tmp.replace(target)
                        return target
        except Exception as exc:
            logger.warning("Spot cover fetch failed id=%s err=%s", spot_id, type(exc).__name__)
        return None

    def _user_fav_ids(self, username: str) -> set[int]:
        with self._db() as db:
            rows = db.execute(
                "SELECT spot_id FROM user_spot_favorite WHERE username=?",
                (username,),
            ).fetchall()
        return {int(r["spot_id"]) for r in rows}

    def filters(self) -> dict[str, Any]:
        with self._db() as db:
            cities = [r[0] for r in db.execute("SELECT DISTINCT city FROM scenic_spot WHERE status=1 ORDER BY city").fetchall()]
            categories = [r[0] for r in db.execute("SELECT DISTINCT category FROM scenic_spot WHERE status=1 ORDER BY category").fetchall()]
            total = db.execute("SELECT COUNT(*) FROM scenic_spot WHERE status=1").fetchone()[0]
        return {"cities": cities, "categories": categories, "total": total}

    def list_spots(
        self,
        *,
        keyword: str = "",
        city: str = "",
        category: str = "",
        page: int = 1,
        page_size: int = 20,
        username: str = "",
    ) -> dict[str, Any]:
        where = ["status = 1"]
        params: list[Any] = []
        if keyword.strip():
            kw = f"%{keyword.strip()}%"
            where.append("(name LIKE ? OR city LIKE ? OR description LIKE ? OR ai_recommend_reason LIKE ?)")
            params.extend([kw, kw, kw, kw])
        if city.strip():
            where.append("city = ?")
            params.append(city.strip())
        if category.strip():
            where.append("category = ?")
            params.append(category.strip())
        clause = " WHERE " + " AND ".join(where)
        with self._db() as db:
            total = db.execute(f"SELECT COUNT(*) FROM scenic_spot{clause}", params).fetchone()[0]
            rows = db.execute(
                f"SELECT * FROM scenic_spot{clause} ORDER BY hot_score DESC, id ASC LIMIT ? OFFSET ?",
                [*params, page_size, (page - 1) * page_size],
            ).fetchall()
        fav_ids = self._user_fav_ids(username) if username else set()
        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": [self._attach_cover(dict(r), fav_ids) for r in rows],
        }

    def rankings(
        self,
        *,
        city: str = "",
        category: str = "",
        limit: int = 20,
        username: str = "",
    ) -> dict[str, Any]:
        where = ["status = 1"]
        params: list[Any] = []
        if city.strip():
            where.append("city = ?")
            params.append(city.strip())
        if category.strip():
            where.append("category = ?")
            params.append(category.strip())
        clause = " WHERE " + " AND ".join(where)
        with self._db() as db:
            rows = db.execute(
                f"SELECT * FROM scenic_spot{clause} ORDER BY hot_score DESC, view_count DESC LIMIT ?",
                [*params, limit],
            ).fetchall()
        fav_ids = self._user_fav_ids(username) if username else set()
        items = []
        for idx, r in enumerate(rows, 1):
            d = self._attach_cover(dict(r), fav_ids)
            d["rank"] = idx
            items.append(d)
        return {"items": items}

    def get_spot(self, spot_id: int) -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM scenic_spot WHERE id=?", (spot_id,)).fetchone()
        return dict(row) if row else None

    async def _fetch_baidu_real_sub_pois(self, spot: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.baidu_ak or not spot.get("lat") or not spot.get("lng"):
            return []
        lat, lng = float(spot["lat"]), float(spot["lng"])
        spot_name = str(spot.get("name") or "")
        try:
            async with httpx.AsyncClient(timeout=8.0, trust_env=False) as client:
                resp = await client.get(
                    "https://api.map.baidu.com/place/v2/search",
                    params={
                        "query": "旅游景点$景点$宫$殿$塔$桥$湖$馆$门$亭$广场$乐园",
                        "location": f"{lat},{lng}",
                        "radius": 2000,
                        "output": "json",
                        "scope": 2,
                        "page_size": 14,
                        "ak": self.baidu_ak,
                    },
                )
                data = resp.json()
        except Exception:
            return []
        if data.get("status") != 0:
            return []
        seen: set[str] = set()
        nodes: list[dict[str, Any]] = []
        for item in data.get("results") or []:
            name = str(item.get("name") or "").strip()
            loc = item.get("location") or {}
            if not name or "lat" not in loc or "lng" not in loc or name in seen or len(name) > 22:
                continue
            glng, glat = bd09_to_gcj02(float(loc["lng"]), float(loc["lat"]))
            if haversine_km(lat, lng, glat, glng) > 3.2:
                continue
            seen.add(name)
            detail = item.get("detail_info") or {}
            tag = str(detail.get("tag") or "景点")
            addr = str(item.get("address") or f"{spot.get('city', '')}{spot_name}内")
            rating = detail.get("overall_rating")
            idx = len(nodes) + 1
            nodes.append({
                "id": f"n{idx}",
                "name": name,
                "type": _infer_node_type(name, tag),
                "lat": glat,
                "lng": glng,
                "stay_min": 30 + (idx % 3) * 15,
                "highlight": tag.split(";")[-1] if tag else "实景地标",
                "desc": f"位于【{spot_name}】真实地理区域内的热门点位（位置：{addr}）" + (f"，综合评分 {rating}。" if rating else "。"),
                "photo_tip": f"建议在{name}正面开阔处顺光取景，建筑与环境层次感最佳。",
                "is_must": idx <= 4,
            })
            if len(nodes) >= 8:
                break
        return nodes

    async def enrich_real_geo(self, spot: dict[str, Any], map_data: dict[str, Any]) -> dict[str, Any]:
        name = str(spot.get("name") or "")
        spot_id = int(spot.get("id") or 0)
        center_lat = float(spot.get("lat") or 32.06)
        center_lng = float(spot.get("lng") or 118.85)

        if name in CURATED_REAL_GEO:
            curated = CURATED_REAL_GEO[name]
            nodes = []
            for idx, n in enumerate(curated["nodes"]):
                old = map_data["nodes"][idx] if idx < len(map_data["nodes"]) else {}
                nodes.append({**old, **n})
            return {
                **map_data,
                "center": curated["center"],
                "zoom": curated["zoom"],
                "is_real_geo": True,
                "nodes": nodes,
                "routes": curated["routes"],
            }

        cached_nodes: list[dict[str, Any]] = []
        if spot_id:
            with self._db() as db:
                row = db.execute("SELECT pois_json FROM spot_real_pois WHERE spot_id=?", (spot_id,)).fetchone()
                if row:
                    try:
                        cached_nodes = json.loads(row["pois_json"])
                    except ValueError:
                        cached_nodes = []

        if not cached_nodes:
            fetched = await self._fetch_baidu_real_sub_pois(spot)
            if len(fetched) >= 3:
                cached_nodes = fetched
                if spot_id:
                    with self._db() as db:
                        db.execute(
                            "INSERT OR REPLACE INTO spot_real_pois(spot_id, pois_json, updated_at) VALUES (?,?,?)",
                            (spot_id, json.dumps(cached_nodes, ensure_ascii=False), _now_iso()),
                        )

        if len(cached_nodes) >= 3:
            avg_lat = sum(n["lat"] for n in cached_nodes) / len(cached_nodes)
            avg_lng = sum(n["lng"] for n in cached_nodes) / len(cached_nodes)
            routes = _build_routes_from_nodes(cached_nodes, map_data.get("routes") or [])
            return {
                **map_data,
                "center": [round(avg_lat, 6), round(avg_lng, 6)],
                "zoom": 15,
                "is_real_geo": True,
                "nodes": cached_nodes,
                "routes": routes,
            }

        fallback_nodes = []
        for n in map_data.get("nodes") or []:
            glat = round(center_lat - float(n.get("z") or 0) * 0.00045, 6)
            glng = round(center_lng + float(n.get("x") or 0) * 0.00055, 6)
            fallback_nodes.append({**n, "lat": glat, "lng": glng})
        return {
            **map_data,
            "center": [center_lat, center_lng],
            "zoom": 15,
            "is_real_geo": True,
            "nodes": fallback_nodes,
        }

    def _read_mcp_cache(self, key: str, ttl_seconds: int = 1800) -> dict[str, Any] | None:
        try:
            with self._db() as db:
                row = db.execute("SELECT payload_json, updated_at FROM mcp_cache WHERE cache_key=?", (key,)).fetchone()
            if not row:
                return None
            updated = datetime.fromisoformat(row["updated_at"])
            if (datetime.now(timezone.utc) - updated).total_seconds() > ttl_seconds:
                return None
            return json.loads(row["payload_json"])
        except Exception:
            return None

    def _write_mcp_cache(self, key: str, payload: dict[str, Any]) -> None:
        try:
            with self._db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO mcp_cache(cache_key, payload_json, updated_at) VALUES (?,?,?)",
                    (key, json.dumps(payload, ensure_ascii=False), _now_iso()),
                )
        except Exception:
            pass

    async def load_spot_mcp_bundle(
        self,
        spot_id: int,
        enriched_map: dict[str, Any],
        *,
        route_id: str = "",
        mode: str = "walking",
    ) -> dict[str, Any]:
        routes = enriched_map.get("routes") or []
        target_route = next((r for r in routes if r["id"] == route_id), routes[0] if routes else None)
        rid = target_route["id"] if target_route else "default"
        safe_mode = mode if mode in {"walking", "driving", "riding"} else "walking"

        cache_key = f"spot:{spot_id}:route:{rid}:mode:{safe_mode}"
        cached = self._read_mcp_cache(cache_key, ttl_seconds=1800)
        if cached:
            return cached

        node_map = {n["id"]: n for n in (enriched_map.get("nodes") or [])}
        stops_geo: list[tuple[str, float, float]] = []
        if target_route:
            for sid in target_route.get("stops") or []:
                n = node_map.get(sid)
                if n and n.get("lat") and n.get("lng"):
                    stops_geo.append((sid, float(n["lat"]), float(n["lng"])))

        center = enriched_map.get("center") or [32.06, 118.85]
        c_bd_lng, c_bd_lat = gcj02_to_bd09(float(center[1]), float(center[0]))
        calls: list[tuple[str, dict[str, Any]]] = [
            ("map_weather", {"location": f"{c_bd_lng},{c_bd_lat}", "data_type": "all"}),
        ]
        leg_pairs: list[tuple[str, str]] = []
        for i in range(len(stops_geo) - 1):
            id_a, lat_a, lng_a = stops_geo[i]
            id_b, lat_b, lng_b = stops_geo[i + 1]
            bd_lng_a, bd_lat_a = gcj02_to_bd09(lng_a, lat_a)
            bd_lng_b, bd_lat_b = gcj02_to_bd09(lng_b, lat_b)
            calls.append((
                "map_directions",
                {"origin": f"{bd_lat_a},{bd_lng_a}", "destination": f"{bd_lat_b},{bd_lng_b}", "model": safe_mode},
            ))
            leg_pairs.append((id_a, id_b))

        results = await _call_baidu_mcp_batch(self.baidu_ak, calls)
        weather = _parse_mcp_weather(results[0]) if results and results[0] else None

        legs: list[dict[str, Any]] = []
        full_path: list[list[float]] = []
        total_dist_m = 0
        total_dur_s = 0
        for idx, (id_a, id_b) in enumerate(leg_pairs):
            raw = results[idx + 1] if idx + 1 < len(results) else None
            parsed = _parse_mcp_direction(raw) if raw else None
            if parsed and parsed["path"]:
                total_dist_m += parsed["distance_m"]
                total_dur_s += parsed["duration_s"]
                legs.append({
                    "from_id": id_a,
                    "to_id": id_b,
                    "distance_m": parsed["distance_m"],
                    "duration_s": parsed["duration_s"],
                    "duration_min": parsed["duration_min"],
                    "mode": safe_mode,
                    "path": parsed["path"],
                    "instructions": parsed["instructions"],
                })
                full_path.extend(parsed["path"])

        bundle = {
            "route_id": rid,
            "weather": weather,
            "route_mcp": {
                "mode": safe_mode,
                "total_distance_m": total_dist_m,
                "total_duration_s": total_dur_s,
                "total_duration_min": max(1, round(total_dur_s / 60.0)) if total_dur_s else 0,
                "path": full_path,
                "legs": legs,
                "mcp_verified": bool(legs),
            },
        }
        if bundle.get("weather") or bundle["route_mcp"]["mcp_verified"]:
            self._write_mcp_cache(cache_key, bundle)
        return bundle

    async def spot_detail(self, spot_id: int, username: str, mode: str = "walking") -> dict[str, Any]:
        with self._db() as db:
            row = db.execute("SELECT * FROM scenic_spot WHERE id=?", (spot_id,)).fetchone()
            if not row:
                raise KeyError(spot_id)
            spot = dict(row)
            new_views = int(spot["view_count"]) + 1
            new_hot = compute_hot_score(spot["rating"], new_views, spot["favorite_count"])
            db.execute(
                "UPDATE scenic_spot SET view_count=?, hot_score=? WHERE id=?",
                (new_views, new_hot, spot_id),
            )
            spot["view_count"] = new_views
            spot["hot_score"] = new_hot
            is_fav = bool(
                db.execute(
                    "SELECT 1 FROM user_spot_favorite WHERE username=? AND spot_id=?",
                    (username, spot_id),
                ).fetchone()
            )
            checkins = [
                dict(r)
                for r in db.execute(
                    "SELECT id, username, note, created_at FROM user_spot_checkin WHERE spot_id=? ORDER BY id DESC LIMIT 12",
                    (spot_id,),
                ).fetchall()
            ]
        guide_bundle = get_spot_guide_and_map(spot)
        enriched_map = await self.enrich_real_geo(spot, guide_bundle)
        mcp_bundle = await self.load_spot_mcp_bundle(spot_id, enriched_map, mode=mode)
        spot_out = self._attach_cover(spot)
        spot_out["is_favorited"] = is_fav
        return {
            "spot": spot_out,
            "is_favorited": is_fav,
            "checkins": checkins,
            "guide": guide_bundle["guide"],
            "map_data": enriched_map,
            "weather": mcp_bundle.get("weather"),
            "route_mcp": mcp_bundle.get("route_mcp"),
        }

    async def spot_route_mcp(self, spot_id: int, route_id: str = "", mode: str = "walking") -> dict[str, Any]:
        spot = self.get_spot(spot_id)
        if not spot:
            raise KeyError(spot_id)
        guide_bundle = get_spot_guide_and_map(spot)
        enriched_map = await self.enrich_real_geo(spot, guide_bundle)
        return await self.load_spot_mcp_bundle(spot_id, enriched_map, route_id=route_id, mode=mode)

    def toggle_favorite(self, spot_id: int, username: str) -> dict[str, Any]:
        with self._db() as db:
            row = db.execute("SELECT * FROM scenic_spot WHERE id=?", (spot_id,)).fetchone()
            if not row:
                raise KeyError(spot_id)
            exists = db.execute(
                "SELECT id FROM user_spot_favorite WHERE username=? AND spot_id=?",
                (username, spot_id),
            ).fetchone()
            fav_count = int(row["favorite_count"])
            if exists:
                db.execute("DELETE FROM user_spot_favorite WHERE id=?", (exists["id"],))
                fav_count = max(0, fav_count - 1)
                favorited = False
            else:
                db.execute(
                    "INSERT INTO user_spot_favorite(username, spot_id, created_at) VALUES (?,?,?)",
                    (username, spot_id, _now_iso()),
                )
                fav_count += 1
                favorited = True
            hot = compute_hot_score(row["rating"], row["view_count"], fav_count)
            db.execute(
                "UPDATE scenic_spot SET favorite_count=?, hot_score=? WHERE id=?",
                (fav_count, hot, spot_id),
            )
        return {"spot_id": spot_id, "is_favorited": favorited, "favorite_count": fav_count}

    def add_checkin(self, spot_id: int, username: str, note: str = "") -> dict[str, Any]:
        with self._db() as db:
            row = db.execute("SELECT id, name, city FROM scenic_spot WHERE id=?", (spot_id,)).fetchone()
            if not row:
                raise KeyError(spot_id)
            now = _now_iso()
            cur = db.execute(
                "INSERT INTO user_spot_checkin(username, spot_id, note, created_at) VALUES (?,?,?,?)",
                (username, spot_id, note.strip()[:300] or f"打卡了{row['name']}！", now),
            )
        return {
            "id": cur.lastrowid,
            "spot_id": spot_id,
            "spot_name": row["name"],
            "city": row["city"],
            "note": note.strip()[:300] or f"打卡了{row['name']}！",
            "created_at": now,
        }

    def user_space(self, username: str) -> dict[str, Any]:
        with self._db() as db:
            fav_rows = db.execute(
                """
                SELECT s.*, f.created_at AS favorited_at
                FROM user_spot_favorite f
                JOIN scenic_spot s ON s.id = f.spot_id
                WHERE f.username = ?
                ORDER BY f.id DESC
                """,
                (username,),
            ).fetchall()
            checkin_rows = db.execute(
                """
                SELECT c.id, c.spot_id, c.note, c.created_at, s.name AS spot_name, s.city, s.category
                FROM user_spot_checkin c
                JOIN scenic_spot s ON s.id = c.spot_id
                WHERE c.username = ?
                ORDER BY c.id DESC
                LIMIT 50
                """,
                (username,),
            ).fetchall()
        favs = [self._attach_cover(dict(r)) for r in fav_rows]
        for f in favs:
            f["is_favorited"] = True
        cities_visited = sorted({r["city"] for r in checkin_rows})
        return {
            "favorites": favs,
            "checkins": [dict(r) for r in checkin_rows],
            "stats": {
                "favorite_count": len(favs),
                "checkin_count": len(checkin_rows),
                "city_count": len(cities_visited),
            },
        }
