# 喵伴旅行：实现与手动验收

本模块在现有项目中增加旅行规划，并复用账户鉴权、SQLite、Qwen 客户端、Jev 决策与 ToolGateway。当前旅行地图视觉版已部署到现有后端，并生成 `0.9.37 (68)` ARM64 调试 APK。地图视觉变更通过离线测试和服务健康检查；本版尚未在真机重新完成整条旅行流程验收。

## 文件结构

```text
backend/miaoban/travel/
  api.py        鉴权后的旅行接口
  models.py     旅行输入与任务提交模型
  provider.py   百度 MCP 参数适配、数据标准化、调用审计
  engines.py    相邻地点分组、实际交通比较、营业时段、酒店位置排序
  renderer.py   真实坐标驱动的 PNG 手账地图
  service.py    TravelPlanningSkill、任务阶段、持久化、取消与历史
miaoban_app/lib/features/travel/travel_pages.dart
miaoban_app/lib/services/travel_service.dart
backend/tests/test_travel_offline.py
scripts/verify-travel.ps1
scripts/verify_travel_live.py
```

## 配置与依赖

服务端 `backend/.env` 读取 `BAIDU_MAPS_API_KEY`。本次用户提供的 AK 已写入该本地文件；`.env` 被 backend/.gitignore 排除。示例文件只保留空值，Flutter 不接收 AK。系统环境变量优先于本地文件。更换部署机器需自行配置该机器环境，本次未修改远程服务器。

声明但未安装：Python `mcp>=1.28,<2`、`jsonschema>=4.23,<5`，Flutter `url_launcher ^6.3.2`。MCP 使用维护中的官方 1.x SDK，明确限制 `<2`，避免自动升级到不兼容的 2.x API。其他媒体、WebView 和图片生成依赖沿用项目。

中文图片字体优先使用 `TRAVEL_FONT_PATH`；Windows 会查找微软雅黑/宋体，Linux 会查找 Noto Sans CJK。无中文字体时保留文字行程并展示明确警告，不输出方框乱码图片。Linux 部署前需配置有使用授权的中文字体。

地图服务端 AK 需具备百度 MCP 相应权限。`maps_configured=true` 只说明存在配置，**不表示已验证连通性、权限或余额**。不要把 `.env` 加入分享压缩包、日志或 APK。网关、反向代理日志也应禁记 AK 查询参数。

## 执行链路

首页或生活 → 喵伴旅行独立首页 → 规划新旅行 → 表单/自然语言提取 → FastAPI → Harness/Jev → `native:travel_plan` → `TravelPlanningSkill` → ToolGateway → 百度官方 Streamable HTTP MCP。

移动端页面分为独立层级：`/travel` 是旅行功能首页，`/travel/new` 是规划表单，`/travel/history` 是旅行手账，行程详情与每日地图继续使用独立路由。旅行首页会展示服务状态、能力说明与最近三条计划。

- 旅行表单为明确操作：Jev 结果保留决策来源，但服务端固定旅行入口避免误路由至漫画生成；普通 Harness 对话也增加了 `travel_plan` 意图。
- 自然语言先提取到表单，用户可调整后提交。Qwen 只编排来自地图的真实 POI ID、建议停留时长和陪伴文字，不生成坐标、路程或酒店报价。
- MCP 官方 SDK 完成初始化、分页 `tools/list`、`tools/call`、会话关闭；远程 Schema 经 jsonschema 验证。未发现工具/权限不足/超时会返回错误，禁止回退为模型伪造结果。
- 运行阶段写入当前账户 SQLite；客户端每 3 秒读取真实状态，不用百分比模拟进度。退出页面不会取消后台任务；明确点击取消才取消任务。
- 每账户最多同时运行两个旅行任务。单任务限 20 分钟。重试创建新计划，不覆盖旧计划。服务重启把未结束任务标记失败，不自动再次消费额度。
- 工具审计记录名称、参数、时间、耗时、成功状态；地点与交通结果保存数据来源及采集时间。任务中的相同地点不跨账户共享。
- Persona 使用当前陪伴者性格配置，指导 Qwen 的概要语气；进度使用喵伴思考动画，结束使用微笑。

## 数据边界

首期限定国内单城市、1–7 天；这是保守的调用量与行程复杂度限制。默认每天最多 3 个地点，亲子/轻松休闲最多 2 个。地图位置仅用于分组和便利度初筛，绝不代替真实交通里程。

每段比较步行、公交/地铁、驾车。推荐使用供应商实际返回的距离和时间，保留各方式缺失原因与公交文字步骤。驾车可参考打车，但没有实时打车报价。无法取得任何路线时停止该方案并保留已经完成部分。

每日 09:00 开始的时间线、停留和休息都是**规划建议**。能够识别明确的每日 HH:mm–HH:mm 营业时段；星期/节假日/季节条件提示人工核实，不假装自动确认预约或营业。实际交通过长或营业时段不合适会移除当日过载地点。

酒店仅按位置便利度筛选：核心景点邻近排序、到每天首站的实际驾车耗时、附近真实地铁站和便利店。未接入 OTA，**没有实时房价、库存、可订状态或价格匹配保证**。预算是全员额度的建议分配，不能宣称总费用已控制在预算内。

天气只展示旅行日期与预报日期的交集。远期预报缺失会说明，不生成未来天气。

所有坐标统一为百度 BD-09，不与 GCJ-02/WGS84 混用。搜索与路线输入是 `lat,lng`，天气是 `lng,lat`，路段 path 是 `lng,lat;...`。后续接入其他地图应在独立边界显式转换，不能直接拼接。

## 两种地图

**漫画手账**：服务端为桂林和杭州使用已检查的山水插画，为其他目的地尝试用现有 Qwen 图像通道生成纯风景背景；生成结果经 Tesseract 中英文 OCR 检查，出现明显文字、无法检测或图像服务失败时退回程序化背景。Pillow 在背景上叠加地图返回的真实 POI 编号与名称、路线几何或示意连线，以及 Q 版飞机、火车、公交、出租车与步行图标；各段只标注已查询到的距离、耗时和费用。首日跨城交通展示出发/到达站、班次和时间。装饰性插画不能当作真实地形底图或导航，交通数值不由图像模型生成。旧行程再次请求图片时会按渲染版本重绘；新目的地首次生成背景可能需要等待图像服务。每天独立一张；保存到相册/分享采用 App 现有原生接口。

**实用地图**：通过百度官方 marker 网页展示选中地点，支持地图页面自身缩放；下方选择当天 POI，外部浏览器/地图入口查看位置与导航。完整交通步骤在行程详情中。本版未接入需独立 JS AK 的自建瓦片地图，不会把服务器 AK 暴露给 WebView；实用模式是官方单地点页面，不是原生全日多路线叠加地图。

自动生成其他城市背景需要服务器安装 `tesseract-ocr` 和 `tesseract-ocr-chi-sim`。未安装时仍能生成旅行线路图，但不会放行未经文字检查的模型插画。

## 手动验证（PowerShell）

以下命令均未由本次开发自动执行。先在现有 Python 虚拟环境补齐依赖；如已有对应版本无需重复安装：

```powershell
Set-Location 'E:\毕设设计'
# 将 python 换成实际后端虚拟环境的 python.exe。
python -m pip install 'mcp>=1.28,<2' 'jsonschema>=4.23,<5'
.\scripts\verify-travel.ps1 -Mode Offline -Python python

Set-Location '.\miaoban_app'
flutter pub get
flutter analyze
# 静态分析通过后，再按项目现有签名/后端地址配置进行打包。
flutter build apk --release
```

离线测试使用明确的合成测试数据，不联网；覆盖坐标拒绝、交通数据来源、无路线错误、营业时间、账户隔离、取消持久化及 PNG 投影。字体缺失时渲染测试跳过，必须自行安装字体并再次验证。

如果现有后端未运行，可在单独终端手动启动（端口按实际配置调整）：

```powershell
Set-Location 'E:\毕设设计\backend'
python -m uvicorn miaoban.api:create_app --factory --host 0.0.0.0 --port 8000
```

真实验收会调用地图与已配置的 Jev/Qwen，可能产生费用。需使用当前测试账户登录接口取得的 Bearer token，不能用百度 AK 替代账户 token：

```powershell
Set-Location 'E:\毕设设计'
$env:MIAOBAN_TEST_BEARER = Read-Host '粘贴测试账户的 Bearer token（不要带 Bearer 前缀）'
.\scripts\verify-travel.ps1 -Mode Live -BaseUrl 'http://127.0.0.1:8000' -AllowExternalCalls
Remove-Item Env:MIAOBAN_TEST_BEARER
```

脚本只连接你指定的已启动后端，创建 1 天成都计划、轮询、验证真实来源字段并下载 PNG 至 `travel-verification`。不会自动删除生成的计划。脚本检查通过仍不等于视觉/导航验收。

手机检查：
1. 首页 → 喵伴旅行 → 规划新旅行；提取“明天成都三天两人 2000 元”并修改任一字段，确认提交以修改结果为准。
2. 查看实际阶段、取消任务、断网重试、后台返回、服务重启后提示。
3. 日程切换、交通备选及换乘文字、未知价格、天气日期覆盖均应清晰。
4. 打开手账，缩放、换日、保存到相册、分享，检查中文与图例。
5. 实用地图切换 POI、打开外部导航。官方页面的跳转/应用拉起需真实手机验证。
6. 历史重开、改参数生成新计划、删除；切换账户不能读取前一账户行程或图片。
7. 错误 AK、地图权限不足、缺中文字体、无景点、超远路线应给出真实失败/降级信息。

## 官方依据

- https://lbsyun.baidu.com/docs/ai?title=mcpserver%2Fquickstart
- https://github.com/baidu-maps/mcp/blob/main/src/baidu-map/python/src/mcp_server_baidu_maps/map.py
- https://github.com/modelcontextprotocol/python-sdk/tree/v1.x

此前的旅行服务曾完成一次远程规划验证，记录见 `docs/travel-validation/deployment-20261023.md`。本次视觉更新验证了本地地图生成、后端健康状态与资源部署；新图像生成通道和真机端到端显示仍需实际行程再次核对。

