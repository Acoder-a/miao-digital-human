"""64 个全国热门旅游景点预置库（覆盖 18+ 热门旅游城市，含真实经纬度、票价、开放时间与推荐语）及初始游记。"""
from __future__ import annotations

SEED_SPOTS: list[dict] = [
    # 北京 (5)
    {"name": "故宫博物院", "city": "北京", "category": "人文历史", "address": "北京市东城区景山前街4号", "lng": 116.3970, "lat": 39.9180, "ticket_price": 60, "open_hours": "08:30-17:00", "rating": 4.9, "view_count": 9850, "favorite_count": 2840, "description": "明清两代皇家宫殿建筑群，世界五大宫之首，红墙黄瓦尽显中式美学。", "ai_recommend_reason": "必去中华文明地标，建议提前7天预约并搭配景山俯瞰中轴线。"},
    {"name": "八达岭长城", "city": "北京", "category": "人文历史", "address": "北京市延庆区G6京藏高速58号出口", "lng": 116.0169, "lat": 40.3598, "ticket_price": 40, "open_hours": "06:30-16:30", "rating": 4.8, "view_count": 8420, "favorite_count": 2190, "description": "万里长城精华段，地势险峻、城关巍峨，乘京张高铁半小时直达。", "ai_recommend_reason": "登北八楼好汉坡视野最佳，上午早出发可完美避开人流高峰。"},
    {"name": "颐和园", "city": "北京", "category": "自然风光", "address": "北京市海淀区新建宫门路19号", "lng": 116.2755, "lat": 39.9999, "ticket_price": 30, "open_hours": "06:30-19:00", "rating": 4.9, "view_count": 7610, "favorite_count": 1980, "description": "保存最完整的清代皇家园林，昆明湖与万寿山相映成趣，十七孔桥金光穿洞闻名遐迩。", "ai_recommend_reason": "适合轻松半日漫步与泛舟，长廊彩绘和佛香阁非常出片。"},
    {"name": "北京环球度假区", "city": "北京", "category": "亲子休闲", "address": "北京市通州区京哈高速与东六环交汇处", "lng": 116.6820, "lat": 39.8548, "ticket_price": 418, "open_hours": "09:00-20:00", "rating": 4.8, "view_count": 8910, "favorite_count": 2650, "description": "哈利波特魔法世界、变形金刚基地、小黄人乐园七大沉浸式主题景区。", "ai_recommend_reason": "亲子与年轻人必玩主题乐园，建议早享卡先刷霸天虎与禁忌之旅。"},
    {"name": "南锣鼓巷与什刹海", "city": "北京", "category": "美食街区", "address": "北京市东城区南锣鼓巷", "lng": 116.4034, "lat": 39.9371, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.6, "view_count": 6320, "favorite_count": 1410, "description": "老北京胡同风情与夜间酒吧水岸，汇聚文宇奶酪、爆肚、糖葫芦等地道小吃。", "ai_recommend_reason": "傍晚从胡同逛到后海吹风听歌，感受最地道的京味烟火气。"},

    # 上海 (4)
    {"name": "外滩万国建筑博览群", "city": "上海", "category": "网红打卡", "address": "上海市黄浦区中山东一路", "lng": 121.4903, "lat": 31.2397, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.9, "view_count": 9620, "favorite_count": 2710, "description": "黄浦江畔经典天际线，一侧是百年欧式建筑群，对岸是陆家嘴三件套璀璨夜景。", "ai_recommend_reason": "19:00亮灯瞬间最震撼，推荐乘2元轮渡横跨黄浦江看两岸霓虹。"},
    {"name": "上海迪士尼度假区", "city": "上海", "category": "亲子休闲", "address": "上海市浦东新区川沙新镇黄赵路310号", "lng": 121.6580, "lat": 31.1440, "ticket_price": 475, "open_hours": "08:30-21:30", "rating": 4.9, "view_count": 9430, "favorite_count": 2980, "description": "全球首座疯狂动物城主题园区与奇幻童话城堡烟花秀，梦幻指数满分。", "ai_recommend_reason": "疯狂动物城热力追踪和晚间城堡烟花绝不能错过。"},
    {"name": "豫园与城隍庙", "city": "上海", "category": "美食街区", "address": "上海市黄浦区福佑路168号", "lng": 121.4922, "lat": 31.2272, "ticket_price": 40, "open_hours": "09:00-16:30", "rating": 4.7, "view_count": 6840, "favorite_count": 1520, "description": "明代江南古典园林九曲桥与南翔小笼包、生煎等海派小吃聚集地。", "ai_recommend_reason": "古典园林与地道本帮小吃一站搞定，夜晚灯会氛围极佳。"},
    {"name": "武康路历史风貌街区", "city": "上海", "category": "网红打卡", "address": "上海市徐汇区武康路", "lng": 121.4368, "lat": 31.2063, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.7, "view_count": 7250, "favorite_count": 1830, "description": "法国梧桐掩映下的百年洋房街区，武康大楼与精品咖啡馆林立。", "ai_recommend_reason": "上海 Citywalk 顶流路线，上午阳光斜射武康大楼最好拍。"},

    # 南京 (5)
    {"name": "钟山风景区·中山陵", "city": "南京", "category": "人文历史", "address": "南京市玄武区石象路7号", "lng": 118.8548, "lat": 32.0644, "ticket_price": 0, "open_hours": "08:30-17:00", "rating": 4.9, "view_count": 8860, "favorite_count": 2410, "description": "紫金山南麓依山而筑的宏伟建筑群，392级台阶气势恢宏，串联美龄宫与音乐台。", "ai_recommend_reason": "可串联明孝陵石象路、美龄宫与音乐台喂白鸽，构成南京最美一日游。"},
    {"name": "明孝陵景区", "city": "南京", "category": "人文历史", "address": "南京市玄武区石象路7号", "lng": 118.8431, "lat": 32.0580, "ticket_price": 70, "open_hours": "06:30-18:00", "rating": 4.8, "view_count": 7320, "favorite_count": 1920, "description": "世界文化遗产，被誉为“南京最美600米”的石象路神道四季皆画。", "ai_recommend_reason": "深秋红枫银杏和早春梅花山堪称一绝，早上6:30前入园可免票。"},
    {"name": "美龄宫", "city": "南京", "category": "网红打卡", "address": "南京市玄武区小红山", "lng": 118.8473, "lat": 32.0528, "ticket_price": 30, "open_hours": "07:30-18:00", "rating": 4.8, "view_count": 7890, "favorite_count": 2230, "description": "俯瞰宛如一条法桐“宝石项链”镶嵌在紫金山间，民国建筑典范。", "ai_recommend_reason": "浪漫建筑美学代表，距离苜蓿园地铁站步行即可到达。"},
    {"name": "夫子庙秦淮风光带", "city": "南京", "category": "美食街区", "address": "南京市秦淮区贡院街152号", "lng": 118.7890, "lat": 32.0209, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.7, "view_count": 8510, "favorite_count": 2080, "description": "十里秦淮画舫凌波，鸭血粉丝汤、盐水鸭、梅花糕等金陵小吃荟萃。", "ai_recommend_reason": "夜游秦淮河画舫配合老门东逛吃，体验六朝古都繁华夜色。"},
    {"name": "南京博物院", "city": "南京", "category": "人文历史", "address": "南京市玄武区中山东路321号", "lng": 118.8245, "lat": 32.0410, "ticket_price": 0, "open_hours": "09:00-17:00", "rating": 4.9, "view_count": 8240, "favorite_count": 2350, "description": "中国三大博物馆之一，历史馆、特展馆与沉浸式民国馆令人流连忘返。", "ai_recommend_reason": "免费高水准博物馆，民国馆复古街景拍照极其出片。"},

    # 杭州 (4)
    {"name": "杭州西湖风景名胜区", "city": "杭州", "category": "自然风光", "address": "杭州市西湖区龙井路1号", "lng": 120.1489, "lat": 30.2427, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.9, "view_count": 9740, "favorite_count": 2910, "description": "断桥残雪、苏堤春晓、三潭印月与雷峰夕照，十景如诗如画。", "ai_recommend_reason": "环湖骑行或乘摇橹船游西湖，晴雨各有韵味。"},
    {"name": "灵隐寺与飞来峰", "city": "杭州", "category": "人文历史", "address": "杭州市西湖区法云弄1号", "lng": 120.1014, "lat": 30.2408, "ticket_price": 75, "open_hours": "07:00-18:00", "rating": 4.8, "view_count": 7820, "favorite_count": 2040, "description": "千年古刹藏于古树翠竹之间，飞来峰五代至元代石窟造像精美绝伦。", "ai_recommend_reason": "清幽禅意之旅，顺路可去法喜寺打卡网红机位和品尝素面。"},
    {"name": "西溪国家湿地公园", "city": "杭州", "category": "自然风光", "address": "杭州市西湖区天目山路518号", "lng": 120.0641, "lat": 30.2683, "ticket_price": 80, "open_hours": "08:00-17:30", "rating": 4.7, "view_count": 5640, "favorite_count": 1320, "description": "城市中的天然生态湿地，曲水寻梅、秋芦飞雪，适合慢节奏乘船游览。", "ai_recommend_reason": "空气极佳的天然氧吧，亲子与轻松休闲首选。"},
    {"name": "河坊街与南宋御街", "city": "杭州", "category": "美食街区", "address": "杭州市上城区河坊街", "lng": 120.1714, "lat": 30.2406, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.6, "view_count": 6120, "favorite_count": 1290, "description": "南宋古都风情街区，聚集定胜糕、葱包桧、片儿川与百年老字号。", "ai_recommend_reason": "逛完西湖顺路吃杭帮菜和小吃，夜晚灯笼亮起很有古风感。"},

    # 成都 (4)
    {"name": "成都大熊猫繁育研究基地", "city": "成都", "category": "亲子休闲", "address": "成都市成华区外北熊猫大道1375号", "lng": 104.1456, "lat": 30.7376, "ticket_price": 55, "open_hours": "07:30-18:00", "rating": 4.9, "view_count": 9310, "favorite_count": 2860, "description": "近距离看顶流女明星“花花”和活泼大熊猫幼崽吃竹子、爬树的治愈圣地。", "ai_recommend_reason": "务必上午9点前入园，熊猫最活跃，南门进直奔6号别墅。"},
    {"name": "宽窄巷子", "city": "成都", "category": "美食街区", "address": "成都市青羊区金河路口宽窄巷子", "lng": 104.0537, "lat": 30.6634, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.7, "view_count": 7980, "favorite_count": 1850, "description": "宽巷子、窄巷子与井巷子三条清代老街，喝盖碗茶、采耳、看川剧变脸。", "ai_recommend_reason": "感受成都慢生活代表街区，周边奎星楼街小吃更地道实惠。"},
    {"name": "武侯祠与锦里古街", "city": "成都", "category": "人文历史", "address": "成都市武侯区武侯祠大街231号", "lng": 104.0486, "lat": 30.6461, "ticket_price": 50, "open_hours": "09:00-18:00", "rating": 4.8, "view_count": 7540, "favorite_count": 1910, "description": "全国唯一君臣合祀祠庙，红墙竹影网红拍照点紧邻灯火通明的锦里古街。", "ai_recommend_reason": "三国迷朝圣地，下午逛武侯祠、傍晚无缝切换锦里夜景。"},
    {"name": "都江堰景区", "city": "成都", "category": "自然风光", "address": "成都市都江堰市公园路", "lng": 103.6105, "lat": 31.0007, "ticket_price": 80, "open_hours": "08:00-18:00", "rating": 4.9, "view_count": 7120, "favorite_count": 1880, "description": "两千多年仍在发挥作用的古代水利奇迹，南桥夜晚“蓝眼泪”梦幻迷人。", "ai_recommend_reason": "犀浦站动车半小时直达，建议与青城山组成两日游。"},

    # 重庆 (4)
    {"name": "洪崖洞民俗风貌区", "city": "重庆", "category": "网红打卡", "address": "重庆市渝中区嘉陵江滨江路88号", "lng": 106.5789, "lat": 29.5621, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 9520, "favorite_count": 2760, "description": "依山就势11层吊脚楼奇观，夜幕下宛如《千与千寻》魔幻城堡。", "ai_recommend_reason": "19:30亮灯后去千厮门大桥或大剧院江滩拍全景最惊艳。"},
    {"name": "李子坝轻轨穿楼", "city": "重庆", "category": "网红打卡", "address": "重庆市渝中区李子坝正街39号", "lng": 106.5367, "lat": 29.5529, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.6, "view_count": 7650, "favorite_count": 1620, "description": "8D魔幻山城代表奇观，轨道交通2号线直接从居民楼6-8层呼啸穿过。", "ai_recommend_reason": "可坐2号线体验穿楼，再到楼下观景台拍“手吞轻轨”创意照。"},
    {"name": "解放碑与八一好吃街", "city": "重庆", "category": "美食街区", "address": "重庆市渝中区民族路177号", "lng": 106.5772, "lat": 29.5572, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.7, "view_count": 8210, "favorite_count": 1890, "description": "重庆城市地标与麻辣小吃天堂，山城小汤圆、酸辣粉、鬼包子、九宫格火锅云集。", "ai_recommend_reason": "住解放碑附近交通最方便，步行即可串联洪崖洞与长江索道。"},
    {"name": "武隆天生三桥", "city": "重庆", "category": "自然风光", "address": "重庆市武隆区仙女山街道", "lng": 107.8012, "lat": 29.4290, "ticket_price": 125, "open_hours": "08:30-16:30", "rating": 4.9, "view_count": 6890, "favorite_count": 1790, "description": "世界自然遗产喀斯特地貌奇观，三座天然巨型石拱桥气势磅礴，《满城尽带黄金甲》取景地。", "ai_recommend_reason": "大自然的鬼斧神工，全程多为下坡路线对体力很友好。"},

    # 西安 (4)
    {"name": "秦始皇帝陵博物院（兵马俑）", "city": "西安", "category": "人文历史", "address": "西安市临潼区秦陵北路", "lng": 109.2785, "lat": 34.3841, "ticket_price": 120, "open_hours": "08:30-17:00", "rating": 4.9, "view_count": 9480, "favorite_count": 2740, "description": "世界第八大奇迹，千人千面的地下秦军军阵震撼人心。", "ai_recommend_reason": "强烈建议请专业讲解或听电子导览，一号坑视觉冲击力极强。"},
    {"name": "大唐不夜城", "city": "西安", "category": "网红打卡", "address": "西安市雁塔区慈恩路46号", "lng": 108.9641, "lat": 34.2127, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 9120, "favorite_count": 2590, "description": "盛唐风情步行街，盛唐密盒、不倒翁小姐姐与汉服巡游带你一秒梦回长安。", "ai_recommend_reason": "晚上7点后演出最密集，穿汉服在大雁塔下夜拍氛围感拉满。"},
    {"name": "西安城墙（永宁门）", "city": "西安", "category": "人文历史", "address": "西安市碑林区南大街2号", "lng": 108.9467, "lat": 34.2508, "ticket_price": 54, "open_hours": "08:00-22:00", "rating": 4.8, "view_count": 7680, "favorite_count": 1950, "description": "中国现存规模最大、保存最完整的古代城垣，城墙上骑行俯瞰古今交融。", "ai_recommend_reason": "傍晚5点从永宁门登城骑行看日落和城墙亮灯，浪漫又惬意。"},
    {"name": "回民街与洒金桥", "city": "西安", "category": "美食街区", "address": "西安市莲湖区北院门", "lng": 108.9425, "lat": 34.2633, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.6, "view_count": 7890, "favorite_count": 1720, "description": "碳水爱好者的快乐老家，肉夹馍、羊肉泡馍、胡辣汤、甄糕、冰峰一网打尽。", "ai_recommend_reason": "想吃本地人常去的老字号，推荐往旁边的洒金桥与大皮院深逛。"},

    # 秦皇岛/北戴河 (4 — 贴合河北农大渤海校区主场!)
    {"name": "北戴河鸽子窝公园", "city": "秦皇岛", "category": "自然风光", "address": "秦皇岛市北戴河区鸽赤路25号", "lng": 119.5186, "lat": 39.8407, "ticket_price": 25, "open_hours": "04:00-18:30", "rating": 4.8, "view_count": 7420, "favorite_count": 1960, "description": "中国最佳海上日出观赏地之一，鹰角亭与大片湿地滩涂每年吸引万千候鸟栖息。", "ai_recommend_reason": "清晨看海上日出和退潮赶海拾贝，河北滨海必打卡第一站。"},
    {"name": "山海关天下第一关与老龙头", "city": "秦皇岛", "category": "人文历史", "address": "秦皇岛市山海关区东大街1号", "lng": 119.7545, "lat": 40.0092, "ticket_price": 50, "open_hours": "07:30-17:30", "rating": 4.8, "view_count": 7150, "favorite_count": 1840, "description": "万里长城东起点，老龙头如巨龙入海，城海相接气象万千。", "ai_recommend_reason": "既能登天下第一关，又能看长城直接伸入渤海的独特景观。"},
    {"name": "阿那亚礼堂与孤独图书馆", "city": "秦皇岛", "category": "网红打卡", "address": "秦皇岛市昌黎县黄金海岸阿那亚社区", "lng": 119.3422, "lat": 39.6731, "ticket_price": 0, "open_hours": "09:00-18:00", "rating": 4.9, "view_count": 8790, "favorite_count": 2580, "description": "极简白色海边礼堂与面朝大海的孤独图书馆，京津冀文艺青年圣地。", "ai_recommend_reason": "需提前在阿那亚 App 预约，日出和蓝调时刻拍海边礼堂美到窒息。"},
    {"name": "仙螺岛跨海索道", "city": "秦皇岛", "category": "亲子休闲", "address": "秦皇岛市抚宁区南戴河环海路", "lng": 119.4408, "lat": 39.7929, "ticket_price": 65, "open_hours": "08:00-17:30", "rating": 4.7, "view_count": 6430, "favorite_count": 1580, "description": "全国首条1038米跨海敞开式索道，双脚悬空飞越碧海蓝天，浪漫指数拉满。", "ai_recommend_reason": "坐露天缆车吹海风看海鸥，非常适合情侣和朋友打卡。"},

    # 青岛 (4)
    {"name": "栈桥与圣弥厄尔大教堂", "city": "青岛", "category": "网红打卡", "address": "青岛市市南区太平路12号", "lng": 120.3198, "lat": 36.0604, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 8350, "favorite_count": 2120, "description": "百年栈桥回澜阁与红瓦绿树欧式教堂群，冬春时节海鸥漫天飞舞。", "ai_recommend_reason": "经典红瓦绿树碧海蓝天画面，喂海鸥与老城区漫步必去。"},
    {"name": "八大关与第二海水浴场", "city": "青岛", "category": "自然风光", "address": "青岛市市南区武胜关支路10号", "lng": 120.3489, "lat": 36.0507, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 7210, "favorite_count": 1810, "description": "十条幽静花木大道串联二十余国风格老别墅，海堤洞穴是绝美日落机位。", "ai_recommend_reason": "公主楼、花石楼与海边堤坝串联，拍照和慢逛体验极佳。"},
    {"name": "崂山风景区", "city": "青岛", "category": "自然风光", "address": "青岛市崂山区崂山风景区", "lng": 120.6186, "lat": 36.1376, "ticket_price": 90, "open_hours": "07:00-17:30", "rating": 4.8, "view_count": 6890, "favorite_count": 1690, "description": "海上名山第一，仰口与太清环海公路山海相连，沿途青山渔村如油画。", "ai_recommend_reason": "强烈推荐太清线环海公路，左山右海风景绝美。"},
    {"name": "台东步行街与啤酒博物馆", "city": "青岛", "category": "美食街区", "address": "青岛市市北区登州路56号", "lng": 120.3446, "lat": 36.0827, "ticket_price": 60, "open_hours": "08:30-17:30", "rating": 4.7, "view_count": 6980, "favorite_count": 1640, "description": "品尝最新鲜的青岛原浆啤酒，再逛台东夜市吃海鲜烧烤和辣炒蛤蜊。", "ai_recommend_reason": "啤酒博物馆送原浆试饮，出馆直接去啤酒街吃海鲜超爽。"},

    # 三亚 (4)
    {"name": "亚龙湾热带天堂森林公园", "city": "三亚", "category": "自然风光", "address": "三亚市吉阳区亚龙湾路665号", "lng": 109.6401, "lat": 18.2345, "ticket_price": 158, "open_hours": "07:30-18:00", "rating": 4.8, "view_count": 7940, "favorite_count": 2150, "description": "俯瞰“天下第一湾”月牙形湛蓝海湾，体验过江龙索桥与全海景玻璃栈道。", "ai_recommend_reason": "玻璃栈道俯瞰整片亚龙湾果冻海，晴天随手一拍都是壁纸。"},
    {"name": "蜈支洲岛", "city": "三亚", "category": "亲子休闲", "address": "三亚市海棠区林旺镇后海村", "lng": 109.7634, "lat": 18.3137, "ticket_price": 144, "open_hours": "08:00-17:30", "rating": 4.8, "view_count": 8410, "favorite_count": 2380, "description": "中国马尔代夫，海水能见度高达27米，潜水、摩托艇、拖伞等水上项目齐全。", "ai_recommend_reason": "玻璃海天花板，情侣桥和观日岩必打卡。"},
    {"name": "南山文化旅游区", "city": "三亚", "category": "人文历史", "address": "三亚市崖州区南山村", "lng": 109.2089, "lat": 18.2932, "ticket_price": 129, "open_hours": "08:00-17:00", "rating": 4.8, "view_count": 7630, "favorite_count": 1920, "description": "108米高的海上观音圣像庄严壮观，椰林海风中感受宁静祥和。", "ai_recommend_reason": "三亚最具代表性祈福地标，建议买电瓶车票节省体力。"},
    {"name": "后海村与椰梦长廊", "city": "三亚", "category": "网红打卡", "address": "三亚市天涯区三亚湾路", "lng": 109.4576, "lat": 18.2869, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.7, "view_count": 7560, "favorite_count": 2030, "description": "20公里椰林沙滩看橘子海日落，后海村新手冲浪与夜间音乐市集氛围绝佳。", "ai_recommend_reason": "下午5:30去椰梦长廊海韵酒店对面拍椰林日落剪影最美。"},

    # 桂林 (3)
    {"name": "漓江风景名胜区（阳朔段）", "city": "桂林", "category": "自然风光", "address": "桂林市阳朔县兴坪镇", "lng": 110.5262, "lat": 24.9228, "ticket_price": 215, "open_hours": "08:00-17:00", "rating": 4.9, "view_count": 8720, "favorite_count": 2490, "description": "百里漓江画廊，20元人民币背景黄布倒影与九马画山如水墨丹青。", "ai_recommend_reason": "乘三星/四星游船或兴坪竹筏漂流，舟行碧波上、人在画中游。"},
    {"name": "遇龙河竹筏漂流", "city": "桂林", "category": "亲子休闲", "address": "桂林市阳朔县遇龙河景区", "lng": 110.4437, "lat": 24.7982, "ticket_price": 160, "open_hours": "08:00-17:00", "rating": 4.9, "view_count": 8150, "favorite_count": 2360, "description": "纯人工撑筏静静漂过十里画廊与冲坝水花，田园山水如梦似幻。", "ai_recommend_reason": "金龙桥-旧县或水厄底-综合码头两段精华最值得坐。"},
    {"name": "象鼻山景区", "city": "桂林", "category": "自然风光", "address": "桂林市象山区民主路1号", "lng": 110.2954, "lat": 25.2665, "ticket_price": 0, "open_hours": "07:00-21:30", "rating": 4.7, "view_count": 7230, "favorite_count": 1710, "description": "桂林城徽地标，酷似一头伸鼻汲饮漓江水的巨象，免费预约入园。", "ai_recommend_reason": "免费打卡小学语文课本里的桂林山水，1号门进最快看到全景。"},

    # 苏州 (3)
    {"name": "拙政园", "city": "苏州", "category": "人文历史", "address": "苏州市姑苏区东北街178号", "lng": 120.6290, "lat": 31.3243, "ticket_price": 80, "open_hours": "07:30-17:30", "rating": 4.9, "view_count": 8460, "favorite_count": 2310, "description": "中国四大名园之首，一步一景、移步换景的江南私家园林巅峰之作。", "ai_recommend_reason": "紧邻贝聿铭设计的苏州博物馆和狮子林，建议清早7:30首批入园。"},
    {"name": "平江路历史文化街区", "city": "苏州", "category": "美食街区", "address": "苏州市姑苏区白塔东路65号", "lng": 120.6341, "lat": 31.3145, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 8090, "favorite_count": 2140, "description": "小桥流水人家、评弹软语、手摇船穿过石拱桥，桂花糕与苏式面香气扑鼻。", "ai_recommend_reason": "听一曲琵琶评弹《声声慢》，沉浸式体验姑苏水乡温柔。"},
    {"name": "周庄古镇", "city": "苏州", "category": "人文历史", "address": "苏州市昆山市周庄镇全福路43号", "lng": 120.8492, "lat": 31.1157, "ticket_price": 100, "open_hours": "07:30-21:00", "rating": 4.7, "view_count": 6640, "favorite_count": 1560, "description": "中国第一水乡，双桥、沈厅与夜色摇橹船诉说九百年江南故事。", "ai_recommend_reason": "建议在古镇住一晚，清晨无游客时的水巷倒影最动人。"},

    # 厦门 (3)
    {"name": "鼓浪屿风景名胜区", "city": "厦门", "category": "网红打卡", "address": "厦门市思明区鼓浪屿", "lng": 118.0672, "lat": 24.4456, "ticket_price": 35, "open_hours": "全天开放", "rating": 4.8, "view_count": 8840, "favorite_count": 2430, "description": "海上花园钢琴之岛，最美转角、日光岩与红砖万国老洋房相映。", "ai_recommend_reason": "提前网上买往返船票，避开主街往小巷里走更能体会静谧文艺。"},
    {"name": "环岛路与曾厝垵", "city": "厦门", "category": "自然风光", "address": "厦门市思明区环岛南路", "lng": 118.1282, "lat": 24.4265, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.7, "view_count": 7490, "favorite_count": 1820, "description": "沿黄金海岸线骑行吹海风，黄厝沙滩看日出，沙坡尾逛文创市集。", "ai_recommend_reason": "音乐广场到黄厝沙滩一段海景最绝，日落时分骑行超治愈。"},
    {"name": "厦门园林植物园", "city": "厦门", "category": "自然风光", "address": "厦门市思明区虎园路25号", "lng": 118.1011, "lat": 24.4486, "ticket_price": 30, "open_hours": "06:30-18:00", "rating": 4.8, "view_count": 7380, "favorite_count": 1990, "description": "仙气缭绕的热带雨林喷雾与巨型多肉仙人掌区，森系大片制造机。", "ai_recommend_reason": "雨林区定时喷雾时丁达尔效应绝美，乘山海扶梯还能看海景。"},

    # 丽江 & 大理 (4)
    {"name": "丽江古城（大研古镇）", "city": "丽江", "category": "人文历史", "address": "丽江市古城区民主路", "lng": 100.2330, "lat": 26.8721, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 8630, "favorite_count": 2290, "description": "世界文化遗产纳西古镇，四方街、大水车与青石板巷里雪山抬头可见。", "ai_recommend_reason": "上狮子山观景台喝咖啡俯瞰青瓦屋顶与玉龙雪山同框。"},
    {"name": "玉龙雪山与蓝月谷", "city": "丽江", "category": "自然风光", "address": "丽江市玉龙纳西族自治县", "lng": 100.1753, "lat": 27.1056, "ticket_price": 100, "open_hours": "07:00-16:00", "rating": 4.9, "view_count": 9180, "favorite_count": 2720, "description": "海拔4680米冰川公园与蒂芙尼蓝的蓝月谷湖水交相辉映。", "ai_recommend_reason": "大索道票需提前抢购，山脚蓝月谷晴天像打翻的蓝宝石颜料盘。"},
    {"name": "洱海生态廊道（S弯）", "city": "大理", "category": "网红打卡", "address": "大理市湾桥镇磻溪村", "lng": 100.1748, "lat": 25.7749, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.9, "view_count": 8950, "favorite_count": 2610, "description": "苍山雪映洱海月，沿着生态廊道骑行吹风，磻溪S弯与喜洲麦田如电影画面。", "ai_recommend_reason": "早起7点去磻溪S弯看日出人最少，顺路去喜洲吃现烤破酥粑粑。"},
    {"name": "大理古城与崇圣寺三塔", "city": "大理", "category": "人文历史", "address": "大理市一塔路", "lng": 100.1618, "lat": 25.6941, "ticket_price": 75, "open_hours": "07:30-18:30", "rating": 4.7, "view_count": 7290, "favorite_count": 1760, "description": "南诏古都风情与千年三塔倒影，慢节奏旅居天花板。", "ai_recommend_reason": "人民路与洋人街夜晚充满民谣气息，适合放空发呆。"},

    # 武汉 (3)
    {"name": "黄鹤楼", "city": "武汉", "category": "人文历史", "address": "武汉市武昌区蛇山西山坡特1号", "lng": 114.3025, "lat": 30.5446, "ticket_price": 70, "open_hours": "08:30-18:00", "rating": 4.8, "view_count": 8190, "favorite_count": 2050, "description": "天下江山第一楼，登楼远眺武汉长江大桥与滚滚长江东逝水。", "ai_recommend_reason": "地铁司门口黄鹤楼站C口红墙是必拍经典同框机位。"},
    {"name": "武汉东湖绿道", "city": "武汉", "category": "自然风光", "address": "武汉市武昌区沿湖大道16号", "lng": 114.4061, "lat": 30.5518, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 7120, "favorite_count": 1780, "description": "超百公里湖滨生态绿道，春季磨山樱花园浪漫粉雪，凌波门看日出跳东湖。", "ai_recommend_reason": "骑共享单车穿梭湖光山色，3-4月樱花季堪称全国顶流。"},
    {"name": "粮道街与江汉路", "city": "武汉", "category": "美食街区", "address": "武汉市武昌区粮道街", "lng": 114.3081, "lat": 30.5540, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.7, "view_count": 7430, "favorite_count": 1840, "description": "碳水过早天花板，热干面、三鲜豆皮、油饼包烧麦、糊汤粉让你从早吃到晚。", "ai_recommend_reason": "体验武汉地道“过早”文化，吃完坐1.5元轮渡横渡长江超惬意。"},

    # 长沙 (3)
    {"name": "橘子洲景区", "city": "长沙", "category": "自然风光", "address": "长沙市岳麓区橘子洲头2号", "lng": 112.9617, "lat": 28.1812, "ticket_price": 0, "open_hours": "07:00-22:00", "rating": 4.9, "view_count": 8910, "favorite_count": 2480, "description": "湘江江心绿洲，独立寒秋的青年毛泽东艺术雕塑气魄非凡。", "ai_recommend_reason": "需提前免费预约，乘小火车直达洲头打卡雕塑省时省力。"},
    {"name": "岳麓山与爱晚亭", "city": "长沙", "category": "人文历史", "address": "长沙市岳麓区登高路58号", "lng": 112.9369, "lat": 28.1835, "ticket_price": 0, "open_hours": "06:00-22:00", "rating": 4.8, "view_count": 7740, "favorite_count": 1960, "description": "千年岳麓书院与深秋红枫爱晚亭，山顶俯瞰湘江与长沙城全景。", "ai_recommend_reason": "推荐缆车上山、滑道下山，顺路逛湖南大学小吃街。"},
    {"name": "五一广场与坡子街", "city": "长沙", "category": "美食街区", "address": "长沙市天心区坡子街", "lng": 112.9766, "lat": 28.1904, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 8820, "favorite_count": 2340, "description": "不夜星城美食心脏，茶颜悦色、臭豆腐、糖油粑粑、小龙虾凌晨依然人声鼎沸。", "ai_recommend_reason": "夜宵和美食控天堂，超级文和友复古街景也很适合打卡。"},

    # 哈尔滨 (3)
    {"name": "哈尔滨冰雪大世界", "city": "哈尔滨", "category": "亲子休闲", "address": "哈尔滨市松北区太阳岛西侧", "lng": 126.5594, "lat": 45.7751, "ticket_price": 328, "open_hours": "11:00-22:00", "rating": 4.9, "view_count": 9580, "favorite_count": 2920, "description": "全球规模最大的冰雪主题梦幻城堡王国，巨型冰雕与超长冰滑梯惊艳冬季。", "ai_recommend_reason": "下午3点入园既能拍白日冰晶又能看4点半梦幻亮灯，注意防寒。"},
    {"name": "中央大街与圣索菲亚教堂", "city": "哈尔滨", "category": "网红打卡", "address": "哈尔滨市道里区中央大街", "lng": 126.6194, "lat": 45.7729, "ticket_price": 20, "open_hours": "08:30-17:00", "rating": 4.8, "view_count": 8760, "favorite_count": 2410, "description": "百年面包石步行街欧陆风情满满，零下20度吃马迭尔冰棍配教堂雪景。", "ai_recommend_reason": "圣索菲亚教堂夜晚亮灯+飘雪如同置身童话欧洲。"},
    {"name": "太阳岛风景区", "city": "哈尔滨", "category": "自然风光", "address": "哈尔滨市松北区警备路3号", "lng": 126.5975, "lat": 45.7885, "ticket_price": 0, "open_hours": "08:30-17:00", "rating": 4.7, "view_count": 6120, "favorite_count": 1430, "description": "松花江畔城市生态绿岛，冬季雪博会巨型雪雕与夏季避暑森林皆迷人。", "ai_recommend_reason": "坐松花江跨江观光索道上岛，俯瞰江景体验极佳。"},

    # 张家界 & 九寨沟 & 拉萨 (4)
    {"name": "张家界国家森林公园", "city": "张家界", "category": "自然风光", "address": "张家界市武陵源区", "lng": 110.4342, "lat": 29.3256, "ticket_price": 227, "open_hours": "07:00-17:00", "rating": 4.9, "view_count": 8690, "favorite_count": 2520, "description": "三千奇峰拔地而起，《阿凡达》悬浮山原型乾坤柱云海翻腾。", "ai_recommend_reason": "门票4天有效，袁家界、天子山与金鞭溪串联震撼无比。"},
    {"name": "天门山国家森林公园", "city": "张家界", "category": "自然风光", "address": "张家界市永定区大庸路", "lng": 110.4791, "lat": 29.0548, "ticket_price": 278, "open_hours": "07:30-16:00", "rating": 4.9, "view_count": 8240, "favorite_count": 2280, "description": "世界最长高山客运索道直达云端，天门洞999级天梯与悬崖玻璃栈道惊险刺激。", "ai_recommend_reason": "推荐A线大索道上山、穿山扶梯下天门洞，体验最完整。"},
    {"name": "九寨沟风景名胜区", "city": "阿坝", "category": "自然风光", "address": "四川省阿坝州九寨沟县漳扎镇", "lng": 103.9186, "lat": 33.2600, "ticket_price": 190, "open_hours": "07:30-17:00", "rating": 4.9, "view_count": 9260, "favorite_count": 2890, "description": "九寨归来不看水，五花海、镜海、珍珠滩瀑布色彩斑斓如人间瑶池。", "ai_recommend_reason": "Y字形三条沟观光车衔接高效，上午先看镜海倒影与五花海。"},
    {"name": "布达拉宫", "city": "拉萨", "category": "人文历史", "address": "拉萨市城关区北京中路35号", "lng": 91.1172, "lat": 29.6555, "ticket_price": 200, "open_hours": "09:00-15:00", "rating": 4.9, "view_count": 8810, "favorite_count": 2670, "description": "世界屋脊上的红白宫殿奇迹，雪域高原最神圣的建筑与文化瑰宝。", "ai_recommend_reason": "药王山观景台是50元人民币同款机位，注意初到高原放慢节奏。"},

    # 补充京沪宁杭川渝陕经典 (10)
    {"name": "天坛公园", "city": "北京", "category": "人文历史", "address": "北京市东城区天坛东里甲1号", "lng": 116.4108, "lat": 39.8822, "ticket_price": 34, "open_hours": "06:00-21:00", "rating": 4.9, "view_count": 8150, "favorite_count": 2210, "description": "明清皇帝祭天祈谷圣地，祈年殿三重蓝瓦攒尖顶气韵非凡。", "ai_recommend_reason": "祈年殿+回音壁+圜丘坛一脉贯通，周五周六夜晚亮灯超震撼。"},
    {"name": "圆明园遗址公园", "city": "北京", "category": "人文历史", "address": "北京市海淀区清华西路28号", "lng": 116.3005, "lat": 40.0081, "ticket_price": 25, "open_hours": "07:00-19:00", "rating": 4.7, "view_count": 6420, "favorite_count": 1540, "description": "万园之园的历史见证，西洋楼大水法遗址与福海荷花相映成趣。", "ai_recommend_reason": "建议租电瓶车或乘游船游览，感受历史沧桑与园林之美。"},
    {"name": "东方明珠与陆家嘴天际线", "city": "上海", "category": "网红打卡", "address": "上海市浦东新区世纪大道1号", "lng": 121.4997, "lat": 31.2397, "ticket_price": 199, "open_hours": "09:00-21:00", "rating": 4.8, "view_count": 8870, "favorite_count": 2390, "description": "魔都摩天大楼地标群，259米全透明悬空观光廊俯瞰黄浦江两岸。", "ai_recommend_reason": "傍晚登塔一次看尽日落与魔都夜景，串联上海中心118层超震撼。"},
    {"name": "玄武湖公园与鸡鸣寺", "city": "南京", "category": "自然风光", "address": "南京市玄武区玄武巷1号", "lng": 118.7966, "lat": 32.0715, "ticket_price": 0, "open_hours": "06:00-22:00", "rating": 4.8, "view_count": 7680, "favorite_count": 2030, "description": "中国最大皇家园林湖泊，五洲相连、明城墙环绕，春季鸡鸣寺樱花大道如云似雪。", "ai_recommend_reason": "登解放门明城墙一手揽鸡鸣寺黄墙、一手望玄武湖碧波。"},
    {"name": "牛首山文化旅游区", "city": "南京", "category": "网红打卡", "address": "南京市江宁区宁丹大道18号", "lng": 118.7380, "lat": 31.9235, "ticket_price": 145, "open_hours": "08:30-17:30", "rating": 4.9, "view_count": 8390, "favorite_count": 2450, "description": "耗资40亿打造的佛顶宫地下千佛殿金碧辉煌，震撼建筑美学殿堂。", "ai_recommend_reason": "提前一天购票立减，佛顶宫大穹顶与水池倒影极其出片。"},
    {"name": "千岛湖风景名胜区", "city": "杭州", "category": "自然风光", "address": "杭州市淳安县梦姑路348号", "lng": 119.0419, "lat": 29.6050, "ticket_price": 130, "open_hours": "08:00-16:30", "rating": 4.8, "view_count": 7210, "favorite_count": 1890, "description": "1078座翠岛星罗棋布于清澈碧湖，梅峰观岛与环湖骑行心旷神怡。", "ai_recommend_reason": "一定要尝正宗千岛湖有机鱼头汤，梅峰岛缆车俯瞰群岛最美。"},
    {"name": "青城山风景名胜区", "city": "成都", "category": "自然风光", "address": "成都市都江堰市青城山镇", "lng": 103.5681, "lat": 30.8998, "ticket_price": 80, "open_hours": "08:00-17:30", "rating": 4.8, "view_count": 6980, "favorite_count": 1760, "description": "青城天下幽，道教发源地之一，古木参天、月城湖碧水清幽。", "ai_recommend_reason": "前山看道观文化、后山看飞瀑幽谷，夏季避暑洗肺绝佳。"},
    {"name": "华山风景名胜区", "city": "渭南", "category": "自然风光", "address": "陕西省渭南市华阴市玉泉路南段", "lng": 110.0890, "lat": 34.4900, "ticket_price": 160, "open_hours": "07:00-19:00", "rating": 4.9, "view_count": 8640, "favorite_count": 2480, "description": "奇险天下第一山，西峰绝壁索道、长空栈道与东峰观日台气势恢宏。", "ai_recommend_reason": "推荐西上北下最省力经典路线，西安北站高铁30分钟直达。"},
    {"name": "华清宫与长恨歌", "city": "西安", "category": "人文历史", "address": "西安市临潼区华清路38号", "lng": 109.2116, "lat": 34.3642, "ticket_price": 120, "open_hours": "07:30-19:00", "rating": 4.8, "view_count": 7840, "favorite_count": 2110, "description": "唐代皇家温泉行宫，骊山实景演出《长恨歌》堪称中国山水演艺天花板。", "ai_recommend_reason": "和兵马俑安排在同一天，晚上一定提前抢《长恨歌》中区门票。"},
    {"name": "磁器口古镇", "city": "重庆", "category": "美食街区", "address": "重庆市沙坪坝区磁南街1号", "lng": 106.4526, "lat": 29.5792, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.6, "view_count": 6940, "favorite_count": 1580, "description": "一条石板路千年磁器口，陈麻花、毛血旺与老茶馆尽显巴渝古韵。", "ai_recommend_reason": "避开主街往后街宝轮寺和江边走，更安静有老重庆味道。"},

    # 黄山 & 宏村 (3)
    {"name": "黄山风景区", "city": "黄山", "category": "自然风光", "address": "安徽省黄山市黄山区汤口镇", "lng": 118.1748, "lat": 30.1327, "ticket_price": 190, "open_hours": "06:30-17:30", "rating": 4.9, "view_count": 9120, "favorite_count": 2760, "description": "五岳归来不看山，黄山归来不看岳；奇松、怪石、云海、温泉四绝冠绝天下。", "ai_recommend_reason": "推荐云谷索道上山游始信峰、光明顶、迎客松，西海大峡谷网红小火车必坐。"},
    {"name": "宏村古村落", "city": "黄山", "category": "人文历史", "address": "安徽省黄山市黟县宏村镇", "lng": 117.9866, "lat": 30.0029, "ticket_price": 94, "open_hours": "全天开放", "rating": 4.8, "view_count": 7850, "favorite_count": 2190, "description": "中国画里乡村，粉墙黛瓦倒映月沼与南湖，牛形水系巧夺天工。", "ai_recommend_reason": "清晨7点南湖画桥晨雾最仙，住一晚徽派民宿体验夜色灯笼。"},
    {"name": "西递古村落", "city": "黄山", "category": "人文历史", "address": "安徽省黄山市黟县西递镇", "lng": 117.9425, "lat": 29.9035, "ticket_price": 94, "open_hours": "全天开放", "rating": 4.7, "view_count": 5980, "favorite_count": 1460, "description": "明清徽派木雕石雕砖雕博物馆，胡文光牌楼气势非凡，比宏村更清静原生态。", "ai_recommend_reason": "和宏村相距仅20分钟车程，细品百年徽商宅院故事。"},

    # 洛阳 (4)
    {"name": "龙门石窟", "city": "洛阳", "category": "人文历史", "address": "洛阳市洛龙区龙门中街13号", "lng": 112.4730, "lat": 34.5556, "ticket_price": 90, "open_hours": "08:00-18:00", "rating": 4.9, "view_count": 8720, "favorite_count": 2410, "description": "世界文化遗产，伊河两岸十万余尊造像中卢舍那大佛慈祥庄严。", "ai_recommend_reason": "傍晚亮灯时西山石窟倒映伊河极其震撼，一定走到东山看全景。"},
    {"name": "老君山风景名胜区", "city": "洛阳", "category": "自然风光", "address": "洛阳市栾川县七里坪村", "lng": 111.6437, "lat": 33.7221, "ticket_price": 100, "open_hours": "07:00-18:00", "rating": 4.9, "view_count": 9040, "favorite_count": 2780, "description": "远赴人间惊鸿宴，一睹人间盛世颜；金顶道观群矗立云海雪峰之上。", "ai_recommend_reason": "一级+二级索道直达十里画屏，傍晚守候金顶亮灯与绝美晚霞。"},
    {"name": "白马寺", "city": "洛阳", "category": "人文历史", "address": "洛阳市瀍河区洛白路6号", "lng": 112.6001, "lat": 34.7239, "ticket_price": 35, "open_hours": "07:40-18:00", "rating": 4.8, "view_count": 7120, "favorite_count": 1850, "description": "中国第一古刹，同时汇聚中、印、缅、泰四国风格佛殿群。", "ai_recommend_reason": "不用出国就能拍出东南亚金殿大片，历史与建筑双重享受。"},
    {"name": "洛邑古城与应天门", "city": "洛阳", "category": "网红打卡", "address": "洛阳市老城区九都东路", "lng": 112.4820, "lat": 34.6776, "ticket_price": 0, "open_hours": "09:00-22:30", "rating": 4.8, "view_count": 8260, "favorite_count": 2290, "description": "全国汉服浓度最高的神都夜景地标，文峰塔、小桥灯影与应天门灯光秀交辉。", "ai_recommend_reason": "神都汉服体验性价比天花板，傍晚换装逛古城超梦幻。"},

    # 济南 & 泰安 & 曲阜 (3)
    {"name": "泰山风景名胜区", "city": "泰安", "category": "自然风光", "address": "泰安市泰山区红门路45号", "lng": 117.1011, "lat": 36.2562, "ticket_price": 115, "open_hours": "全天开放", "rating": 4.9, "view_count": 8930, "favorite_count": 2560, "description": "五岳独尊，十八盘直入南天门，玉皇顶观云海日出气吞山河。", "ai_recommend_reason": "体力好可红门夜爬看日出，轻松游可选天外村乘车+中天门索道。"},
    {"name": "趵突泉与大明湖", "city": "济南", "category": "自然风光", "address": "济南市历下区趵突泉南路1号", "lng": 117.0158, "lat": 36.6612, "ticket_price": 40, "open_hours": "07:00-19:00", "rating": 4.8, "view_count": 7680, "favorite_count": 1950, "description": "天下第一泉三股泉水喷涌不息，串联曲水亭街、黑虎泉与大明湖超然楼亮灯。", "ai_recommend_reason": "步行就能串联泉城精华，傍晚19:00前到大明湖看超然楼瞬间亮灯。"},
    {"name": "曲阜三孔景区", "city": "济宁", "category": "人文历史", "address": "济宁市曲阜市鼓楼北街17号", "lng": 116.9896, "lat": 35.5973, "ticket_price": 140, "open_hours": "08:00-17:00", "rating": 4.8, "view_count": 6430, "favorite_count": 1520, "description": "孔庙、孔府、孔林世界文化遗产，儒家文化发源圣地，古柏苍翠庄严。", "ai_recommend_reason": "早上8点可看万仞宫墙开城仪式，请讲解能听懂无数典故。"},

    # 敦煌 & 张掖 & 兰州 (4)
    {"name": "敦煌莫高窟", "city": "敦煌", "category": "人文历史", "address": "甘肃省酒泉市敦煌市东南25公里", "lng": 94.8091, "lat": 40.0359, "ticket_price": 238, "open_hours": "08:00-18:00", "rating": 4.9, "view_count": 8890, "favorite_count": 2690, "description": "丝绸之路千年艺术宝库，735个洞窟壁画与彩塑跨越十个朝代。", "ai_recommend_reason": "旺季务必提前30天抢A类票（含两场球幕数字电影+8个实体窟）。"},
    {"name": "鸣沙山月牙泉", "city": "敦煌", "category": "自然风光", "address": "甘肃省酒泉市敦煌市鸣山路", "lng": 94.6683, "lat": 40.0865, "ticket_price": 110, "open_hours": "06:00-20:00", "rating": 4.9, "view_count": 8610, "favorite_count": 2540, "description": "大漠奇观沙泉共生，骑骆驼听驼铃、看沙漠落日与星空万人演唱会。", "ai_recommend_reason": "下午5点后入园不晒，爬上东山脊俯拍月牙泉亮灯绝美。"},
    {"name": "张掖七彩丹霞", "city": "张掖", "category": "自然风光", "address": "甘肃省张掖市临泽县倪家营镇", "lng": 100.0680, "lat": 38.9675, "ticket_price": 93, "open_hours": "06:30-19:00", "rating": 4.8, "view_count": 7820, "favorite_count": 2130, "description": "上帝打翻的调色盘，亿万年地质演化的红橙黄白彩丘层理分明。", "ai_recommend_reason": "雨后初晴和日落前一小时色彩最饱和，4号七彩虹霞台视角最佳。"},
    {"name": "黄河中山桥与正宁路夜市", "city": "兰州", "category": "美食街区", "address": "兰州市城关区滨河中路", "lng": 103.8180, "lat": 36.0638, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.7, "view_count": 6740, "favorite_count": 1590, "description": "天下黄河第一桥连接白塔山夜景，牛奶鸡蛋醪糟、牛肉面与羊排香气四溢。", "ai_recommend_reason": "傍晚坐羊皮筏子看黄河落日，再逛夜市吃地道西北小吃。"},

    # 新疆 (4)
    {"name": "喀纳斯景区", "city": "阿勒泰", "category": "自然风光", "address": "新疆阿勒泰地区布尔津县", "lng": 87.0156, "lat": 48.7169, "ticket_price": 230, "open_hours": "08:00-20:00", "rating": 4.9, "view_count": 8920, "favorite_count": 2740, "description": "神仙湾晨雾、月亮湾碧水、卧龙湾林海与禾木图瓦木屋构成的童话秘境。", "ai_recommend_reason": "9月中下旬秋色封神，登观鱼台俯瞰整个翡翠色喀纳斯湖。"},
    {"name": "赛里木湖", "city": "博尔塔拉", "category": "自然风光", "address": "新疆博尔塔拉州博乐市30国道旁", "lng": 81.1680, "lat": 44.5978, "ticket_price": 145, "open_hours": "08:00-22:00", "rating": 4.9, "view_count": 9080, "favorite_count": 2810, "description": "大西洋最后一滴眼泪，雪山、草原、野花与湛蓝冰湖同框的绝世圣湖。", "ai_recommend_reason": "强烈建议自驾逆时针环湖90公里，S弯公路与克勒涌珠必停。"},
    {"name": "那拉提空中草原", "city": "伊犁", "category": "自然风光", "address": "新疆伊犁州新源县那拉提镇", "lng": 84.0185, "lat": 43.2550, "ticket_price": 135, "open_hours": "08:30-20:00", "rating": 4.9, "view_count": 8310, "favorite_count": 2420, "description": "世界四大草原之一，雪岭云杉、溪流毡房与成群牛羊宛如瑞士画卷。", "ai_recommend_reason": "空中草原线最震撼，6-8月绿草如茵野花遍地，自驾门票需提前约。"},
    {"name": "喀什古城", "city": "喀什", "category": "人文历史", "address": "新疆喀什市解放北路", "lng": 75.9891, "lat": 39.4712, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.9, "view_count": 8120, "favorite_count": 2350, "description": "活着的千年西域迷宫古城，百年老茶馆、艾提尕尔清真寺与汗巴扎烟火气十足。", "ai_recommend_reason": "早上10:30东门开城仪式热闹非凡，穿行高台民居仿佛穿越丝路。"},

    # 广州 & 深圳 (4)
    {"name": "广州塔与珠江夜游", "city": "广州", "category": "网红打卡", "address": "广州市海珠区阅江西路222号", "lng": 113.3245, "lat": 23.1065, "ticket_price": 150, "open_hours": "09:30-22:30", "rating": 4.8, "view_count": 8650, "favorite_count": 2280, "description": "600米小蛮腰凌空曼妙，455米高空摩天轮与珠江两岸流光溢彩。", "ai_recommend_reason": "海心桥步行拍广州塔倒影免费又绝美，再乘珠江游船吹晚风。"},
    {"name": "广州长隆野生动物世界", "city": "广州", "category": "亲子休闲", "address": "广州市番禺区汉溪大道东299号", "lng": 113.3292, "lat": 22.9998, "ticket_price": 300, "open_hours": "09:30-18:00", "rating": 4.9, "view_count": 8840, "favorite_count": 2560, "description": "全国口碑第一的野生动物主题园，空中缆车俯瞰非洲大草原与考拉熊猫馆。", "ai_recommend_reason": "北门进先坐免费小火车穿越五大洲，再乘空中缆车看长颈鹿和斑马。"},
    {"name": "永庆坊与陈家祠", "city": "广州", "category": "美食街区", "address": "广州市荔湾区恩宁路99号", "lng": 113.2378, "lat": 23.1165, "ticket_price": 10, "open_hours": "09:00-17:30", "rating": 4.8, "view_count": 7540, "favorite_count": 1980, "description": "岭南西关骑楼老街、月亮桥夜景与岭南建筑工艺巅峰陈家祠，广式早茶云集。", "ai_recommend_reason": "逛完陈家祠去西关吃肠粉、艇仔粥、双皮奶，晚上拍永庆坊月亮桥。"},
    {"name": "深圳湾公园与世界之窗", "city": "深圳", "category": "亲子休闲", "address": "深圳市南山区深南大道9037号", "lng": 113.9730, "lat": 22.5364, "ticket_price": 220, "open_hours": "09:00-21:30", "rating": 4.7, "view_count": 7420, "favorite_count": 1820, "description": "地铁出站即看海的深圳湾候鸟栈道，加全球微缩地标世界之窗烟花夜秀。", "ai_recommend_reason": "深圳湾公园骑行看跨海大桥日落免费超治愈，冬季满天海鸥。"},

    # 福州 & 泉州 (3)
    {"name": "三坊七巷历史文化街区", "city": "福州", "category": "人文历史", "address": "福州市鼓楼区南后街", "lng": 119.2966, "lat": 26.0825, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 7320, "favorite_count": 1860, "description": "一片三坊七巷，半部中国近代史；爱心树、马鞍墙与鱼丸肉燕香气四溢。", "ai_recommend_reason": "免费漫步明清古坊巷，顺路打卡林则徐纪念馆和爱心榕树。"},
    {"name": "平潭岛（蓝眼泪海岸）", "city": "福州", "category": "自然风光", "address": "福州市平潭县北港村与长江澳", "lng": 119.7890, "lat": 25.5880, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.9, "view_count": 8240, "favorite_count": 2380, "description": "北部生态廊道风车海、长江澳日落滩涂与春夏荧光蓝眼泪浪漫奇观。", "ai_recommend_reason": "租小电驴沿环岛最美公路兜风，4-6月夜晚有机会追到蓝眼泪。"},
    {"name": "泉州西街与开元寺", "city": "泉州", "category": "美食街区", "address": "泉州市鲤城区西街176号", "lng": 118.5872, "lat": 24.9140, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.9, "view_count": 8410, "favorite_count": 2430, "description": "半城烟火半城仙，千年东西双塔、蟳埔簪花围与面线糊姜母鸭令人沉醉。", "ai_recommend_reason": "上西街天台咖啡馆拍东西塔同框，坐2元小白公交穿梭古城。"},

    # 扬州 & 无锡 (3)
    {"name": "瘦西湖风景名胜区", "city": "扬州", "category": "自然风光", "address": "扬州市邗江区大虹桥路28号", "lng": 119.4239, "lat": 32.4112, "ticket_price": 100, "open_hours": "06:00-17:30", "rating": 4.9, "view_count": 7980, "favorite_count": 2180, "description": "烟花三月下扬州，五亭桥、白塔、二十四桥与两岸垂柳构成水墨长卷。", "ai_recommend_reason": "清晨先吃一顿趣园早茶，再入瘦西湖乘摇橹船听扬州小调。"},
    {"name": "无锡太湖鼋头渚", "city": "无锡", "category": "自然风光", "address": "无锡市滨湖区鼋渚路1号", "lng": 120.2266, "lat": 31.5256, "ticket_price": 90, "open_hours": "08:00-17:00", "rating": 4.9, "view_count": 8350, "favorite_count": 2360, "description": "太湖佳绝处，毕竟在鼋头；世界三大赏樱胜地之一，长春桥夜樱如梦似幻。", "ai_recommend_reason": "3月下旬樱花谷美到窒息，坐游船登太湖仙岛喂红嘴鸥超惬意。"},
    {"name": "个园与东关街", "city": "扬州", "category": "美食街区", "address": "扬州市广陵区盐阜东路10号", "lng": 119.4496, "lat": 32.4021, "ticket_price": 45, "open_hours": "07:30-17:15", "rating": 4.7, "view_count": 6540, "favorite_count": 1620, "description": "中国四大名园之一四季假山叠石巧绝，出园即达百年东关街美食老街。", "ai_recommend_reason": "赏完竹影四季假山直接去东关街吃藕粉圆子和扬州炒饭。"},

    # 昆明 & 西双版纳 (3)
    {"name": "昆明石林风景区", "city": "昆明", "category": "自然风光", "address": "昆明市石林彝族自治县", "lng": 103.3248, "lat": 24.8126, "ticket_price": 130, "open_hours": "07:30-17:30", "rating": 4.7, "view_count": 6920, "favorite_count": 1690, "description": "世界喀斯特地貌精华，2.7亿年奇峰剑石林立，阿诗玛石像栩栩如生。", "ai_recommend_reason": "昆明南站高铁20分钟直达，大石林望峰亭俯瞰石海最震撼。"},
    {"name": "西双版纳告庄西双景星光夜市", "city": "西双版纳", "category": "美食街区", "address": "云南省景洪市告庄西双景", "lng": 100.8180, "lat": 22.0125, "ticket_price": 0, "open_hours": "17:00-24:00", "rating": 4.8, "view_count": 8560, "favorite_count": 2410, "description": "亚洲最大星光夜市，金色大金塔下千摊灯火，傣味烧烤、老挝冰咖啡与旅拍圣地。", "ai_recommend_reason": "晚上8点登高处俯拍星光夜市灯海，尝香茅草烤鱼与舂鸡脚。"},
    {"name": "中科院西双版纳热带植物园", "city": "西双版纳", "category": "亲子休闲", "address": "云南省西双版纳州勐腊县勐仑镇", "lng": 101.2512, "lat": 21.9306, "ticket_price": 80, "open_hours": "08:00-18:00", "rating": 4.9, "view_count": 7680, "favorite_count": 2140, "description": "13000余种热带奇花异草王国，巨型王莲、棕榈园与夏日夜晚萤火虫森林。", "ai_recommend_reason": "西区平缓适合拍照赏王莲，东区热带雨林徒步看绞杀榕奇观。"},

    # 贵州 (3)
    {"name": "黄果树瀑布景区", "city": "安顺", "category": "自然风光", "address": "贵州省安顺市镇宁县黄果树镇", "lng": 105.6660, "lat": 25.9918, "ticket_price": 160, "open_hours": "07:00-18:00", "rating": 4.9, "view_count": 8740, "favorite_count": 2480, "description": "亚洲第一大瀑布，穿行水帘洞近距离感受飞瀑轰鸣与彩虹挂空。", "ai_recommend_reason": "大瀑布+天星桥下半段银链坠潭+陡坡塘，6-9月丰水期气势最磅礴。"},
    {"name": "荔波小七孔景区", "city": "黔南", "category": "自然风光", "address": "贵州省黔南州荔波县", "lng": 107.7289, "lat": 25.2571, "ticket_price": 120, "open_hours": "07:30-16:30", "rating": 4.9, "view_count": 8890, "favorite_count": 2650, "description": "地球腰带上的绿宝石，卧龙潭Tiffany蓝瀑、水上森林与百年七孔古桥如仙境。", "ai_recommend_reason": "推荐西门进东门出一路下坡最轻松，卧龙潭和翠谷瀑布必拍。"},
    {"name": "西江千户苗寨", "city": "黔东南", "category": "网红打卡", "address": "贵州省黔东南州雷山县西江镇", "lng": 108.1745, "lat": 26.4945, "ticket_price": 110, "open_hours": "全天开放", "rating": 4.8, "view_count": 8420, "favorite_count": 2340, "description": "世界最大苗族聚居村寨，万家吊脚楼灯火点亮山谷宛如星河坠落。", "ai_recommend_reason": "傍晚乘观光车上观景台看万家灯火渐次亮起，体验长桌宴酸汤鱼。"},

    # 天津 & 承德 & 保定 (4)
    {"name": "五大道与天津之眼", "city": "天津", "category": "网红打卡", "address": "天津市和平区重庆道83号", "lng": 117.2036, "lat": 39.1128, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 7860, "favorite_count": 2010, "description": "万国建筑博览馆民园广场与海河之上的巨型摩天轮，听一场地道相声超解压。", "ai_recommend_reason": "傍晚沿解放桥步行至天津之眼看海河夜景，感受欧陆津门浪漫。"},
    {"name": "承德避暑山庄", "city": "承德", "category": "人文历史", "address": "河北省承德市双桥区丽正门大街", "lng": 117.9372, "lat": 40.9912, "ticket_price": 130, "open_hours": "07:00-18:00", "rating": 4.8, "view_count": 7450, "favorite_count": 1920, "description": "中国现存最大皇家园林，集江南水乡、塞北草原与群峰幽谷于一园。", "ai_recommend_reason": "顺路打卡外八庙小布达拉宫（普陀宗乘之庙），京津冀避暑首选。"},
    {"name": "白洋淀风景名胜区", "city": "保定", "category": "自然风光", "address": "河北省保定市安新县旅游路", "lng": 115.9652, "lat": 38.9260, "ticket_price": 40, "open_hours": "07:30-17:30", "rating": 4.7, "view_count": 6680, "favorite_count": 1640, "description": "华北明珠千顷芦苇荡与万亩荷花淀，乘木船穿梭水巷体验水乡风情。", "ai_recommend_reason": "7-8月荷花大观园盛开最美，顺路品尝现烤咸鸭蛋与铁锅炖杂鱼。"},
    {"name": "野三坡百里峡", "city": "保定", "category": "自然风光", "address": "河北省保定市涞水县野三坡镇", "lng": 115.3830, "lat": 39.6340, "ticket_price": 110, "open_hours": "07:30-17:30", "rating": 4.7, "view_count": 6210, "favorite_count": 1490, "description": "天下第一峡，三条幽深峡谷峭壁千仞、一线天奇观清凉避暑。", "ai_recommend_reason": "夏季峡谷内平均气温仅22℃，适合京津冀周末自驾徒步。"},

    # 江西 & 东北大连沈阳 & 内蒙古 (6)
    {"name": "婺源篁岭晒秋景区", "city": "上饶", "category": "网红打卡", "address": "江西省上饶市婺源县江湾镇篁岭村", "lng": 118.1268, "lat": 29.3270, "ticket_price": 145, "open_hours": "08:00-17:30", "rating": 4.9, "view_count": 8520, "favorite_count": 2460, "description": "挂在山崖上的徽州古村，春季万亩梯田油菜花海、秋季红椒皇菊晒秋闻名世界。", "ai_recommend_reason": "乘索道直达崖上古村，爱国墙、晒工坊与垒心桥玻璃栈道必打卡。"},
    {"name": "庐山风景名胜区", "city": "九江", "category": "自然风光", "address": "江西省九江市庐山市牯岭镇", "lng": 115.9735, "lat": 29.5630, "ticket_price": 160, "open_hours": "全天开放", "rating": 4.8, "view_count": 7890, "favorite_count": 2110, "description": "云中山城牯岭镇、含鄱口日出、三叠泉飞瀑与美庐别墅汇聚人文山水。", "ai_recommend_reason": "乘交通索道7分钟直达山顶小镇，春夏避暑、冬季赏雾凇绝美。"},
    {"name": "滕王阁旅游区", "city": "南昌", "category": "人文历史", "address": "南昌市东湖区仿古街58号", "lng": 115.8814, "lat": 28.6812, "ticket_price": 50, "open_hours": "08:00-18:30", "rating": 4.8, "view_count": 7420, "favorite_count": 1880, "description": "江南三大名楼之首，落霞与孤鹜齐飞，秋水共长天一色的千古名篇诞生地。", "ai_recommend_reason": "背诵《滕王阁序》全文可免门票！夜晚登阁看赣江一江两岸灯光秀。"},
    {"name": "大连星海广场与滨海路", "city": "大连", "category": "自然风光", "address": "大连市沙河口区中山路572号", "lng": 121.5865, "lat": 38.8828, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.8, "view_count": 7940, "favorite_count": 2080, "description": "亚洲最大海滨广场、跨海大桥日落、莲花山喂梅花鹿与山海木栈道。", "ai_recommend_reason": "银沙滩拍跨海大桥S弯必去，滨海路木栈道一路山海相伴超治愈。"},
    {"name": "沈阳故宫与张学良旧居", "city": "沈阳", "category": "人文历史", "address": "沈阳市沈河区沈阳路171号", "lng": 123.4500, "lat": 41.7962, "ticket_price": 50, "open_hours": "08:30-17:00", "rating": 4.8, "view_count": 7580, "favorite_count": 1940, "description": "中国仅存的两大皇家宫殿建筑群之一，大政殿十王亭尽显满族建筑风韵。", "ai_recommend_reason": "红墙映雪极具质感，逛完顺路去西塔街吃地道烤肉和冷面。"},
    {"name": "呼伦贝尔大草原（莫日格勒河）", "city": "呼伦贝尔", "category": "自然风光", "address": "内蒙古呼伦贝尔市陈巴尔虎旗", "lng": 119.8650, "lat": 49.5520, "ticket_price": 0, "open_hours": "全天开放", "rating": 4.9, "view_count": 8360, "favorite_count": 2490, "description": "老舍笔下天下第一曲水莫日格勒河蜿蜒碧野，风吹草低见牛羊的辽阔画卷。", "ai_recommend_reason": "7-8月最绿，住星空蒙古包看银河、骑马穿越草原腹地。"},
]

SEED_SHARES: list[dict] = [
    {
        "title": "南京钟山风景区1日暴走攻略：美龄宫→音乐台→中山陵→明孝陵全串联",
        "city": "南京",
        "spot_name": "钟山风景区·中山陵",
        "content": "早上8点从苜蓿园地铁站出站，先打卡美龄宫法桐项链，再坐景区观光车直达音乐台喂白鸽，顺路登中山陵392级台阶俯瞰金陵城。下午漫步明孝陵石象路拍红叶，傍晚去夫子庙吃鸭血粉丝汤，一天节奏刚刚好！",
        "ai_summary": "苜蓿园出发高效串联美龄宫、音乐台、中山陵与明孝陵，兼顾观光车省力与美食收尾。",
        "tags": "南京,钟山风景区,一日游,攻略",
        "like_count": 328,
        "view_count": 2140,
        "audit_status": "APPROVED",
        "is_pinned": 1,
    },
    {
        "title": "河北秦皇岛周末看海指南：鸽子窝日出+阿那亚礼堂蓝调时刻",
        "city": "秦皇岛",
        "spot_name": "阿那亚礼堂与孤独图书馆",
        "content": "从渤海校区出发周末两日看海太舒服了！第一天清晨去鸽子窝公园看海上日出和退潮赶海，下午去山海关老龙头看长城入海；第二天提前约好阿那亚孤独图书馆与白色礼堂，傍晚海风吹着超级治愈。",
        "ai_summary": "秦皇岛两日看海经典动线：鸽子窝日出+老龙头+阿那亚礼堂，适合京津冀周末短途游。",
        "tags": "秦皇岛,北戴河,阿那亚,周末游",
        "like_count": 276,
        "view_count": 1890,
        "audit_status": "APPROVED",
        "is_pinned": 1,
    },
    {
        "title": "成都3天2晚慢生活：早起看顶流花花+宽窄巷子喝茶+都江堰蓝眼泪",
        "city": "成都",
        "spot_name": "成都大熊猫繁育研究基地",
        "content": "7点半冲进熊猫基地南门成功排到花花！中午去奎星楼街吃冒烤鸭和冰粉，第二天动车30分钟到都江堰，晚上南桥亮灯的蓝眼泪真的绝美。",
        "ai_summary": "涵盖熊猫基地抢先看花花、市区地道美食与都江堰夜景的高性价比3日行程。",
        "tags": "成都,大熊猫,美食,都江堰",
        "like_count": 241,
        "view_count": 1650,
        "audit_status": "APPROVED",
        "is_pinned": 0,
    },
    {
        "title": "哈尔滨冰雪大世界保暖与防踩坑实测，零下20度也能拍大片",
        "city": "哈尔滨",
        "spot_name": "哈尔滨冰雪大世界",
        "content": "一定带暖宝宝贴手机背面防关机！下午3点入园先拍冰雕通透感，4点半亮灯瞬间全场欢呼，大滑梯建议入园第一时间预约。晚上回中央大街吃锅包肉和铁锅炖太幸福了。",
        "ai_summary": "冰雪大世界错峰入园与防寒避坑经验，含手机保暖和项目预约顺序建议。",
        "tags": "哈尔滨,冰雪大世界,冬季游,避坑",
        "like_count": 312,
        "view_count": 2280,
        "audit_status": "APPROVED",
        "is_pinned": 0,
    },
    {
        "title": "大理洱海S弯日出骑行日记：苍山雪映着果冻海",
        "city": "大理",
        "spot_name": "洱海生态廊道（S弯）",
        "content": "早上6点40在磻溪村租了一辆单车，沿着洱海生态廊道一路骑到喜洲古镇，路过金黄麦田和成群红嘴鸥，吃了一个热腾腾的玫瑰喜洲粑粑，真的不想回城里上班了。",
        "ai_summary": "磻溪S弯至喜洲古镇的清晨骑行体验，避开人流且风景治愈。",
        "tags": "大理,洱海,骑行,文艺",
        "like_count": 195,
        "view_count": 1340,
        "audit_status": "APPROVED",
        "is_pinned": 0,
    },
    {
        "title": "西安大唐不夜城汉服夜游+兵马俑深度讲解体验（待审核投稿）",
        "city": "西安",
        "spot_name": "大唐不夜城",
        "content": "上午听完兵马俑深度讲解感觉历史课本活过来了，晚上在大雁塔旁做了一套唐制汉服妆造，沿着大唐不夜城看盛唐密盒互动演出，洒金桥的肉夹馍和甄糕强烈推荐！",
        "ai_summary": "兵马俑人文深度游搭配大唐不夜城汉服夜景与洒金桥美食清单。",
        "tags": "西安,汉服,兵马俑,夜游",
        "like_count": 88,
        "view_count": 620,
        "audit_status": "PENDING",
        "is_pinned": 0,
    },
    {
        "title": "重庆8D魔幻山城2日特种兵路线：洪崖洞+李子坝+长江索道",
        "city": "重庆",
        "spot_name": "洪崖洞民俗风貌区",
        "content": "导航在重庆真的会失灵，问本地阿姨最快！推荐住解放碑，白天坐2号线看李子坝穿楼、逛山城步道，晚上先吃老火锅再去千厮门大桥拍洪崖洞全景。",
        "ai_summary": "解放碑为核心的高效2日山城路线，覆盖轻轨穿楼、山城步道与洪崖洞夜景。",
        "tags": "重庆,洪崖洞,火锅,夜景",
        "like_count": 154,
        "view_count": 1120,
        "audit_status": "PENDING",
        "is_pinned": 0,
    },
]
