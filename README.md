# 喵伴｜多模态个人智能助理与数字人

喵伴是一个面向生活记录、语音陪伴、录音整理、个人记忆和旅行规划的 Android 应用。仓库包含 Flutter 客户端、Python/FastAPI 后端、MiaoHarness Agent 编排层、旅行规划服务，以及 LiveTalking 数字人接入代码。

> 当前源码版本：Android `1.0.15+115`。这是开发仓库；模型权重、运行环境、用户媒体和密钥不随 Git 提供。数字人是否能运行取决于本地 GPU 服务与模型是否正确安装，源码接入不等于任意环境下已验收实时生成。

## 功能概览

- **生活记录**：手机拍照、录音、视频，媒体上传至账号隔离的后端目录。
- **语音陪伴**：账号内人物资料、对话、语音合成和长期记忆；调用后端配置的模型服务。
- **录音整理**：录音转写、摘要/报告生成、待办建议及用户确认流程。
- **图片创作**：图片理解、动漫化、配文与拼图任务。
- **旅行规划**：出发地、目的地、日期、预算和交通偏好；通过地图数据与规划逻辑生成每日行程、地图/手账图及交通信息。交通票价和班次依赖实际数据源可用性，需出行前复核。
- **数字人实验接入**：Flutter 通过 LiveTalking 客户端建立 WebRTC 会话并传递语音驱动素材；本地 GPU 运行时和模型需单独准备。详见 [`docs/live-talking.md`](docs/live-talking.md)。

## 技术架构

以下架构图采用 Mermaid，可在 GitHub 直接查看，节点名称与实现保持一致。

```mermaid
flowchart TD
    U[用户 / Android App] --> API[FastAPI 业务接口]
    API --> H[MiaoHarness 运行时]
    H --> D[Jev 意图识别 / 规则回退]
    D --> O[AgentOrchestrator 路由分发]
    O --> G[ToolGateway 权限与调用入口]
    G --> S[原生 Skill 注册表]
    G --> M[MCP 客户端 / 百度地图]
    S --> P[TaskPlanner 固定依赖计划]
    P --> T[TaskScheduler 调度与状态保存]
    T --> A[专职 Agent]
    A --> DB[(SQLite / 账号数据)]
    A --> AI[模型和媒体服务]
    U --> V[LiveTalking WebRTC 实验链路]
```

```text
Flutter Android
  ├─ REST/WebSocket → FastAPI 后端 → SQLite（按账号隔离）
  ├─ 实时陪伴 → ASR/LLM/TTS 服务
  └─ 数字人 → LiveTalking WebRTC（本机 GPU 推理服务）

请求事件 → MiaoHarness → Jev 意图路由（低置信度回退规则）
                         ├─ 原生 Skill → ToolGateway → 业务能力/MCP
                         └─ TaskPlanner → 依赖工作流 → TaskScheduler → 专职 Agent
```

### 中文架构图

![多 Agent 架构图](docs/architecture/multi-agent-zh.png)

![MiaoHarness 架构图](docs/architecture/harness-zh.png)

图示为主要流程的概览：部分 Skill 直接执行，旅行 Skill 可再次通过网关调用 MCP；监督 Agent 也可为旧任务入口提供路由提示。具体实现以源码和下方说明为准。

### Agent 与 Harness

Agent 采用统一执行接口和显式注册，不由模型临时创建。当前角色包括 Supervisor、Media、Comic、Recording、Task、Memory、Expression。Jev/规则决定有限业务路由；对多步骤业务，TaskPlanner 根据任务类型构造受约束的依赖计划，TaskScheduler 按依赖执行、传递前序结果、并行运行互不依赖步骤，并持久化状态、限制并发和执行超时。这属于**路由加工作流编排型 Multi-Agent**，不描述为 Agent 自主协商。

MiaoHarness 管理事件、会话、状态、超时和取消；ToolGateway 统一执行原生 Skill 与 MCP 工具，校验参数、白名单和权限。Skill 将待办提取、记忆检索、录音整理、动漫化、照片元数据查询、表情及旅行规划包装为结构化输入输出能力。照片查询当前按文件名匹配元数据，不是图像语义搜索。旅行规划调用百度地图 MCP（需配置有效服务凭证）；另有只读演示知识 MCP。

### 数据与安全

账号按手机号单向哈希隔离数据目录；密码使用 PBKDF2-HMAC-SHA256 摘要保存。模型密钥仅放服务端 `.env`，不要放入 APK。写操作按工具策略要求确认。上传人物照片、声音或视频前应获得本人授权。用户媒体、记忆和数据库属于私人数据，应备份并避免提交。

## 目录

| 路径 | 内容 |
|---|---|
| `miaoban_app/` | Flutter Android 客户端源码、页面、服务和测试 |
| `backend/miaoban/` | FastAPI、业务模块、Agent、调度器及数据访问 |
| `backend/miaoban/miaoharness/` | Harness、Jev 决策、Skill 注册、MCP 客户端和工具网关 |
| `backend/miaoban/travel/` | 旅行规划、地图数据、行程模型与手账图渲染 |
| `tools/` | 本机后端、LiveTalking、ADB/USB 和构建辅助脚本 |
| `deployment/` | 服务部署模板、Nginx 配置与服务单元 |
| `docs/` | Agent/Harness、旅行、数字人、部署和验收文档 |
| `models/`、`storage/` | 本地模型和运行数据位置；不作为 Git 源码分发 |

## 本地开发

### 后端

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# 按需在本机 .env 配置模型、Jev、百度地图等服务凭证
.\run.ps1
```

后端 API 文档在服务启动后访问 `/docs`。不要把 `.env` 上传到 GitHub。

### Android

需要 Flutter、Android SDK、JDK 和可用的 Gradle 发行包。进入 `miaoban_app/` 后运行：

```powershell
flutter pub get
flutter run
```

项目构建辅助脚本位于 `miaoban_app/tool/` 与 `tools/`。USB 真机调试前确认 ADB 已授权。调试 APK 不等于正式签名发布包。

### LiveTalking 数字人

LiveTalking 需要单独的 Python/WSL、FFmpeg、兼容 CUDA 的 NVIDIA GPU、对应模型权重及 Avatar 缓存。RTX 3060 属于目标本机实验设备；手机通过局域网或 USB ADB reverse 访问电脑服务。公网部署前还要补齐鉴权、TLS、WebRTC ICE/TURN 与隔离。按 [`docs/live-talking.md`](docs/live-talking.md) 和 `tools/start-livetalking.ps1` 配置。权重不会从本仓库下载。

## 主要文档

- [MiaoHarness 与 Agent 架构](docs/miaoharness.md)
- [旅行规划与验收](docs/MIAOTRAVEL.md)
- [数字人 LiveTalking 接入](docs/live-talking.md)
- [后端 API 与运行说明](backend/README.md)
- [Android 客户端说明](miaoban_app/README.md)
- [部署说明](docs/public-deployment.md)

## 验证说明

测试和验收结果以各模块最新记录为准。旧文档可能保留历史版本的测试结论或待办状态；不能将历史记录视为当前公网部署、GPU 推理或实体手机的最新验收。外部模型服务、Jev、百度地图和 LiveTalking 均需相应凭证/运行时才能端到端验证。

## 上游与许可

数字人推理使用 LiveTalking 上游项目，代码与模型许可分别遵循上游声明；查看 [`docs/live-talking.md`](docs/live-talking.md) 及第三方声明。上游仓库：[lipku/LiveTalking](https://github.com/lipku/LiveTalking)。本项目只记录接入代码，不包含上游模型权重。

## 详细设计与业务流程

### 主要技术栈

| 层次 | 技术及用途 |
|---|---|
| 客户端 | Flutter / Dart、go_router、Dio、SQLite、camera、record、flutter_webrtc |
| 后端 | Python、FastAPI、Pydantic、asyncio、httpx、SQLite |
| 模型与媒体 | Qwen 系列文本与图像服务、faster-whisper、Pillow、语音合成服务 |
| Agent 工程 | 自研 TaskPlanner、TaskScheduler、MiaoHarness、Jev、SkillRegistry、MCP |
| 数字人 | LiveTalking、Wav2Lip、WebRTC、FFmpeg、CUDA；依赖外部运行环境 |

### 多 Agent 的职责与调度

| Agent | 主要职责 |
|---|---|
| Supervisor | 提供监督提示词和路由辅助；监督类不直接调用外部工具 |
| Media | 校验上传媒体并检查照片信息 |
| Comic | 图片编辑、动漫化与拼图 |
| Recording | 录音转写和报告整理 |
| Task | 提取待办建议，实际创建提醒需确认 |
| Memory | 检索个人资料并返回来源 |
| Expression | 将有限任务事件映射为表情展示 |

```mermaid
flowchart LR
    R[录音任务] --> T[Recording: 转写]
    T --> S[Recording: 生成报告]
    S --> X[Task: 提取待办建议]
    X --> C[用户确认]
    I[多张照片] --> M[Media: 逐张检查]
    M --> E[Comic: 逐张编辑]
    E --> L[Comic: 汇总拼图]
    L --> F[Expression: 成功事件]
```

计划中的每一步包含 Agent ID、动作、输入和依赖；调度器将已完成步骤的结果传递给后续步骤。没有依赖关系的步骤可并发执行，通过信号量限制并发量。任务、步骤状态及消息记录到 SQLite；失败或取消保留状态，重试创建新任务。系统重启时中断任务不会自动重放收费调用。

### Harness、Jev、Skill 与 MCP

MiaoHarness 接收事件，维护会话和事件状态。DecisionProviderManager 使用 Jev 生成结构化路由，响应无效、低置信度或服务不可用时使用本地规则；部分简单寒暄可直接走规则。Jev 只处理有限意图选择，不授权写操作。普通聊天走现有对话处理器；其他路由交给编排器与工具网关。

原生 Skill 声明 ID、输入/输出模型、权限和异步执行函数。注册表校验输入输出，ToolGateway 检查工具来源、白名单和权限，统一返回结果或错误。已注册能力包括 `reminder`、`memory_search`、`meeting_summary`、`anime_image`、`photo_search`、`emotion_expression` 和 `travel_plan`。照片查询按文件名过滤，未接入常规意图分发。MCP 客户端负责工具发现与调用；旅行地图服务需要服务端正确配置百度地图密钥，服务商不可用时不能保证地点、路线或报价完整。

### 记忆与检索

后端按账号维护独立 SQLite 数据和媒体目录；记忆检索基于现有 SQLite 检索流程与来源记录，回答使用检索到的资料并携带来源。陪伴人物还维护各自的对话记忆。记忆检索依赖已有数据，无法保证召回所有语义相近内容；当前不要将其描述为完整的向量数据库 RAG。资料删除与备份涉及私人内容，操作前应确认目标账号和范围。

### 旅行规划

客户端提交出发地、目的地、日期、天数、人数、预算和偏好，服务创建异步计划并记录阶段。规划服务调用地图工具获取可用地点、交通及其他数据，生成逐日内容、预算和手账地图；客户端可查询、取消、重试及刷新交通。具体航班、票价、行李额度和实时天气取决于数据源是否覆盖，查询失败应以界面返回状态为准，不能将预算预留当作实时票价。

### 语音陪伴与数字人

陪伴链路包括人物资料、音色、通话会话、语音识别、对话与语音合成；实时会话提供 WebSocket。数字人实验路径由客户端向 LiveTalking 准备人物视频并建立 WebRTC，将语音送入推理服务，再接收音视频。人物视频提供外观和原素材中的动作，声音克隆使用单独的声音样本；具体效果取决于素材、模型和 GPU 服务。手机显示静态封面时，应检查人物准备状态、电脑服务、连接和 WebRTC；它不能证明实时动画已经成功。

### 接口索引

| 模块 | 主要入口（`/api/v1` 下） |
|---|---|
| 状态与认证 | `/health`、`/auth/register`、`/auth/login`、`/auth/me` |
| 媒体 | `/media/photos`、`/media/videos`、`/recordings`、`/media` |
| Agent 任务 | `/agent/run`、`/agent/jobs`、`/agent/jobs/{id}/cancel`、`/agent/jobs/{id}/retry` |
| Harness | `/harness/capabilities`、`/harness/events`、`/harness/tools/execute`、`/harness/mcp/{server}/discover` |
| 录音与待办 | `/reports/generate`、`/reports/from-text`、`/tasks/extract`、`/tasks/{id}/confirm` |
| 漫画与记忆 | `/comics/generate`、`/comics/captions`、`/memories/search` |
| 陪伴 | `/companion/profiles`、`/companion/calls`、`/companion/calls/{id}/realtime`（WebSocket） |
| 旅行 | `/travel/capabilities`、`/travel/requirements`、`/travel/plans`、`/travel/plans/{id}/maps/{day}.png` |

请求字段、认证和返回结构以运行服务的 OpenAPI `/docs` 与源码为准。

### 配置与运行排查

`backend/.env.example` 给出配置名称：`QNAI_API_KEY` 与 `DASHSCOPE_API_KEY` 用于对应模型服务，`JEV_*` 控制意图网关，`BAIDU_MAPS_API_KEY` 配置地图，`MIAOBAN_DATA_DIR` 指定本地数据位置，`MIAOBAN_PUBLIC_API_ORIGIN` 用于需要回调访问的部署场景。实际环境请按服务权限单独配置；示例占位值不代表服务可用。

安装失败先检查 Flutter、Java、Android SDK 和 Gradle 是否可用；手机连不上本机服务时检查服务监听地址、手机与电脑网络或 ADB reverse；Jev 失败时查看是否发生规则回退；旅行查询失败时检查 MCP 配置与服务响应；数字人无动态时检查 LiveTalking 模型、Avatar、GPU、服务日志和 WebRTC 连接。克隆仓库后需要自行准备被 Git 忽略的资源，具体构建与运行结果应在目标环境验证。
