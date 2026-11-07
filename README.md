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

```text
Flutter Android
  ├─ REST/WebSocket → FastAPI 后端 → SQLite（按账号隔离）
  ├─ 实时陪伴 → ASR/LLM/TTS 服务
  └─ 数字人 → LiveTalking WebRTC（本机 GPU 推理服务）

请求事件 → MiaoHarness → Jev 意图路由（低置信度回退规则）
                         ├─ 原生 Skill → ToolGateway → 业务能力/MCP
                         └─ TaskPlanner → 依赖工作流 → TaskScheduler → 专职 Agent
```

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
