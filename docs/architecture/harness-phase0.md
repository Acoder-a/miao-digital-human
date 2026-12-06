# Harness 重构 · Phase 0 工作区基线

盘点对象是 `codex/livetalking-unification` 上以 `e64d067` 为 HEAD 的本地工作区。该提交之后的 LangGraph 图、旅行子图、生活手账、主动关怀、评测集、测试和部分图片尚未全部纳入版本控制。下阶段必须从这个工作区迁移。单独检出该提交会丢失本次比较所用的代码。

## 对外契约

[契约快照](harness-phase0-contract.json) 来自当前 `miaoban.api:app` 的 `app.openapi()`。包含 72 个 HTTP 路径、76 个方法与路径组合、24 个组件模型，以及源码登记的 1 个 WebSocket 路径。SSE 已计入 HTTP。快照按操作和模型分别计算摘要，便于对新增接口与原有接口分别比较。摘要输入为排序键、紧凑分隔符、UTF-8 编码且保留 Unicode 的 JSON。用独立临时数据目录导入应用即可复核。

| 契约 | 后续迁移的检查点 |
| --- | --- |
| 服务入口 | 现有 `backend/run_server.py`、`uvicorn miaoban.api:app`、`from miaoban.api import create_app` 均有调用方。拆包后在 `api/__init__.py` 显式导出工厂和应用，并保留旧启动入口。 |
| 鉴权与账号 | 保留 HTTP 中间件、路由依赖、既有应用令牌通道和 WebSocket 自身的鉴权。对任务、媒体、旅行以及后续审计查询使用当前认证账号的运行时。 |
| 事件流 | `GET /api/v1/agent/jobs/{job_id}/events` 使用 `text/event-stream`。两个游标同时存在时取 `after` 和 `Last-Event-ID` 的较大值，非法头返回 400。保留事件 id、类型、心跳、结束条件和跨账号拒绝行为。 |
| 实时通话 | `/api/v1/companion/calls/{call_id}/realtime` 使用 WebSocket。保留 PCM 与控制消息、打断、克隆音色和鉴权。LiveTalking 的 WebRTC 信令和音视频仍走独立服务。 |
| Android 与 Flutter | `namespace` 与 `applicationId` 均为 `cn.miaoban.miaoban_app`。保留 `cn.miaoban/desktop_pet`、`cn.miaoban/face_emotion`、`cn.miaoban/device` 的方法名、参数及返回值。Flutter 页面移动时保留现有 GoRouter 路径。 |

OpenAPI 只描述显式声明的契约。直接返回的字典字段、媒体二进制内容、WS 消息、实际错误码、游标归属和数据库隔离还需要行为测试。新增审计路由会改变整体摘要，应逐项比较既有操作。

## 后端迁移映射

表内路径以 `backend/miaoban/` 为根。多目标行表示按职责拆分。

| 当前文件或文件组 | 目标位置及迁移边界 |
| --- | --- |
| `api.py`、`travel/api.py` | `api/app.py` 组装认证、账号运行时和生命周期，其余按 auth、jobs、chat、companion、media、comic、reports、travel、chronicles 分路由。蓝图之外的待办、记忆、表情、账号数据和用量接口也要保留，可分别归属 tasks、memory、expressions、auth、jobs。健康检查保留在应用入口。 |
| `models.py`、`cloud_speech.py` | `models/{llm,image,asr,tts}.py`。实际录音适配器名称为 `AudioInputAdapter`。语音模型和实时对话协议分别迁移，保留调用签名。 |
| `prompts/*.md` | 原目录保留，包括蓝图外的 `media.md`、`supervisor.md`。迁移时核对模板定位及容器打包。 |
| `miaoharness/memory.py`、`core.py` 中的会话管理、聊天入口的历史装配 | `context/history.py` 负责会话持久化，`context/memory.py` 负责有来源的事实与检索。新增 builder、selector、compressor 并接入真实请求入口。 |
| `miaoharness/{skills,mcp,gateway,demo_mcp}.py`、`agents.py` 中的工具注册 | `tools/{registry,mcp,gateway,demo_mcp}.py`。核对本地 Skill 执行、MCP 子进程启动名、远程白名单和双向数据校验。 |
| `miaoharness/core.py`、`miaoharness/telemetry.py` | 事件、状态、授权、错误处理、路由编排分别归 runtime 与 agents。现有 `RunJournal` 同时维护事件和可更新的 trace；保留 SSE 续读兼容性，另建不可变审计语义。 |
| `graphs/{state,workflows,checkpoints}.py`、`schemas.py`、`engine.py`、`harness.py` | `runtime/{state,loop,approval,checkpoint,retry,policy}.py`。把计划构造与执行调度分开，保留现有 Job/Step 投影、账号检查点文件名、审批中断与恢复语义。 |
| `agents.py`、`miaoharness/decision.py`、`evaluator.py` | `agents/{manager,router,evaluator,media,comic,recording,task,memory,expression}.py`。把 Supervisor 和复合计划构造归入路由规划层。 |
| `comic_art.py`、`comic_captions.py`、`report_docx.py`、`chronicle.py` | 在对应漫画、录音、手账 Agent 旁保留专用拼版、配文和文档导出模块。 |
| `travel/{workflow,service,engines,provider,renderer,models}.py` | `agents/travel/` 内保留子图、业务模型和渲染资源访问。HTTP 适配器单独归 `api/travel.py`。 |
| `companion.py`、`affect.py`、`personality.py`、`proactive.py`、`miaoharness/persona.py` | `realtime/`，包括前述人格包和客户端形态适配。长任务图外保留实时通话流程。 |
| `config.py`、`auth.py`、`store.py`、`discovery.py` | `infra/`。当前配置按源码相对路径寻找本地环境文件；迁移时须验证同一配置文件、数据库和资源目录仍被使用。 |
| `../assets/`、`../evals/`、`../tests/` | 原位保留，覆盖新加入的旅行水彩背景、评测 JSON、路由和恢复测试。测试中的导入、mock 目标和模板路径需一并迁移。 |
| 根 `pytest.ini`、后端启动/容器配置 | 测试配置归 `backend/pyproject.toml`，从仓库根和 backend 分别验证测试发现。保留两份 requirements、Dockerfile、Compose、启动脚本与部署服务的工作目录语义。 |

## 客户端、脚本和文档迁移映射

| 当前目录或文件组 | 目标位置及保留事项 |
| --- | --- |
| `features/gallery/` | `companion_page`、实时通话、数字人视图、3D 工作室、机器人面板和语音包络归 `features/companion/`。`gallery_page` 与 `media_page` 为媒体页面，与 `features/camera/` 同归 `features/media/`。 |
| `features/device/`、`features/memories/` | 分别迁到 `features/settings/`、`features/memory/`。`/device`、`/display` 和 `/memories` 仍可访问。 |
| assistant、auth、characters、comic、home、tasks、travel | 保留业务目录。已有对话页、任务中心、报告页均在 assistant。盘点未发现独立 Flutter 手账页。 |
| `lib/services/` | backend_config、backend_service、backend_discovery、travel_service 归 api。companion_realtime_service、livetalking_client、verdure_asset_server 归 realtime。database_service、companion_chat_history、notification_service、screen_awake 归 local。audio、camera、media、expression、face_emotion_vision、device_adapter 归 media。 |
| `backend/{backup,restore_backup,rotate_backend_password}.py`、`backend/tools/` | 备份、恢复、轮换、账号检查和手机迁移归 `backend/scripts/ops/`。桌面及音频探测归 debug，独立业务验证归 verify。 |
| `backend/_*.py`、`backend/probe_*.py` | 归 `backend/scripts/debug/`，与正式 pytest 用例分开。迁移后修正相对路径与运行示例。 |
| 根 `tools/`、`scripts/`、`deployment/`、`backend/deploy.sh` | LiveTalking 启动、待机及补丁归 `scripts/livetalking/`。ADB、TURN、本地启动和打包归 dev。远程部署、修复归 deploy。旅行验证和预览归 verify。systemd、Nginx、云端示例配置归根 `deploy/`。中文一键入口保留转发。 |
| `docs/`、`docs/architecture/` | 当前架构、接入契约、旅行说明、面试问答及架构图片保留。旧版本验收、旧路由说明归 archive，同步修复入链。现行部署、联网、LiveTalking 操作说明与素材索引按实际使用保留。 |
| 本机存储、模型、第三方副本、缓存、日志、截图、构建产物及 `repomix-output.txt` | 留在本地。尤其不要将已忽略的配置、用户媒体、SQLite、检查点或仓库内容聚合文件随迁移加入 Git。 |

## 四项工程缺口与验收重点

1. **上下文管线**。会话持久化、事实来源与检索已有实现。统一装配、选择与压缩需要覆盖实际聊天和规划入口，验证小预算下仍保留当前请求、来源与账号边界。
2. **预算**。已有步数、并发、超时、有限重试和费用记录。付费调用前需要原子预留预算，并发分支共同使用一份额度。价格未知需要保留未知状态。
3. **审计**。现有 trace 使用更新语句，事件接受调用点提供的字段。新账本需要只追加、事件字段白名单、账号内只读查询和跨账号拒绝测试。
4. **付费调用防重发**。现有恢复逻辑能复用已验证步骤，但供应商接单与本地保存结果之间仍有窗口。测试应模拟发送后断线、进程重启与并发恢复。状态不确定时停止自动重发，有供应商可查询凭据时再核对。

## Jev 与依赖盘点

工作树中原 Jev 模块处于待提交删除状态。运行时代码、样例配置和测试扫描未发现 Jev 实现。在线旅行验证脚本仍有一处历史提示文案，本机 Git 忽略的后端环境文件仍有旧配置；后续只处理明确属于 Jev 的项。历史架构说明按计划归档。两份 requirements 中直接声明的图框架依赖为 `langgraph` 与 `langgraph-checkpoint-sqlite`。

目前 `ToolGateway.execute_plan_step` 的授权类别是 read，任务图在编辑图片数达到四张时单独触发人工确认。迁移时应逐个标明写操作与付费动作，在发送外部请求前校验审批和预算，并测试通过直接接口、复合计划和恢复入口执行同一动作的行为。

## Phase 0 实测

| 检查 | 工作区结果 |
| --- | --- |
| `python -m pytest backend/tests -q` | 100/100 通过，99.72 秒。 |
| `python backend/evals/run_eval.py --offline` | 50/50 通过。 |
| Flutter 全量 `flutter test --no-pub` | 21/21 通过。 |
| `dart analyze lib test` | No issues found。 |
| Android `:app:compileDebugKotlin` | 使用项目既有 M 盘路径映射、JDK 17、离线缓存及 `-Ptarget-platform=android-arm64` 构建成功，26 秒。默认多 ABI 离线尝试缺少 ARMv7 调试依赖。 |
| Uvicorn 入口 | 独立进程成功导入 `miaoban.api:app`，与 `create_app()` 生成的 OpenAPI 及快照整体摘要相符。 |

Windows 测试子进程补齐了项目构建脚本所用的系统环境变量。以上验证范围为本地测试、静态分析、Kotlin 编译和契约盘点。真机通话、公网服务和真实计费调用未在本阶段执行。

## 阶段门

附件给出了六个阶段的顺序和最终目录，未逐项指定中间阶段边界。建议 Phase 1 拆分后端目录与 API，Phase 2 接入上下文与预算，Phase 3 接入审计与付费调用防重发，Phase 4 迁移 Flutter、脚本与文档，Phase 5 完整回归并逐项比较契约。每阶段均单独验收后再进入下一步。
