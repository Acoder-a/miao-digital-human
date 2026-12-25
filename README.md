<div align="center">

<img src="docs/architecture/hero-cover.jpg" alt="MiaoCompanion · 喵伴" width="100%" />

# 🐾 MiaoCompanion · 喵伴

**多模态个性化桌面伴侣与智能助理平台**

融合 **MiaoHarness 事件运行时**、**LangGraph 多 Agent 编排**、**百度地图官方 MCP 智慧旅行** 与 **本地 RVC 定制语音 / 桌宠跨应用陪看**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.128+-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Multi--Agent-1C3C3C?style=flat-square)](https://github.com/langchain-ai/langgraph)
[![Flutter](https://img.shields.io/badge/Flutter-Android-02569B?style=flat-square&logo=flutter&logoColor=white)](https://flutter.dev/)
[![MCP](https://img.shields.io/badge/Baidu_Maps-MCP_Streamable_HTTP-2932E1?style=flat-square)](https://lbsyun.baidu.com/)
[![Docker](https://img.shields.io/badge/Docker-Compose_Ready-2496ED?style=flat-square&logo=docker&logoColor=white)](backend/docker-compose.yml)

[核心能力](#-核心能力) · [系统架构](#-系统架构) · [快速启动](#-快速启动) · [Docker 部署](#-docker-一键部署) · [目录结构](#-目录结构)

</div>

---

## ✨ 核心能力

| 模块 | 核心亮点 |
| :--- | :--- |
| 🧠 **MiaoHarness 与记忆画像** | 按账号与会话隔离上下文，统一治理意图路由、权限策略、配额限流、全链路 Trace 审计与超时降级；内置**时序事实记忆**与**用户风格画像引擎**，结合对话与抖音/快手/B站短视频内容增量抽取偏好，越聊越懂用户。 |
| ⚙️ **LangGraph 多 Agent 编排** | 基于 `StateGraph` + **DAG + `Send`** 实现录音、图像、媒体、待办、旅行与隔离沙箱的串并行混排；每账号独立 `AsyncSqliteSaver` 持久化 Checkpoint，支持 **`interrupt` 敏感操作人工审批、执行中途追问、断点恢复** 与 **自主定时 Agent**。 |
| 🗺️ **百度地图 MCP 智慧旅行** | 内置 **54 城 122+ 热门景区库**（每景区专属实景地标封面与双层攻略）；以 **Streamable HTTP** 接入百度地图官方 MCP，支持 **跨城高铁/航班智能对比与免费托运行李政策标注**、**实时天气联动 AI 逐日行程与五维预算**，以及 **GCJ-02 ↔ BD-09 纠偏的实景漫画/卫星多模式路网导览**。 |
| 🐳 **桌宠陪看与本地 RVC 语音** | Android 原生跨应用悬浮桌宠（支持大肥鱼 / 喵伴自由切换、手势缩放与实时屏幕陪看）；Flash 非思考极速模式将交互延迟压至 **1s 级**，集成 **Kokoro-82M + 本地 RVC v1** 定制音色播报与后台快捷录音。 |

---

## 🏛️ 系统总架构

<div align="center">
<img src="docs/architecture/system-architecture.jpg" alt="MiaoCompanion System Architecture" width="100%" />
</div>

---

## ⚙️ LangGraph 多 Agent 编排（DAG + `Send` + 断点恢复）

基于 `StateGraph` 构建统一调度环：规划阶段通过 `depends_on` 与拓扑排序校验无环 DAG；执行阶段通过 `langgraph.types.Send` 动态扇出并行执行就绪子任务，所有账号状态由独立 `AsyncSqliteSaver` 持久化，敏感高成本操作触发 `interrupt` 人工审批与断点续跑。

<div align="center">
<img src="docs/architecture/langgraph-multi-agent.jpg" alt="LangGraph Multi-Agent DAG and Send Orchestration" width="100%" />
</div>

### 专职多 Agent 分工

| Agent | 核心职责 |
| :--- | :--- |
| **Travel** | 百度地图官方 MCP 跨城交通与托运标注、实时天气联动、GCJ-02/BD-09 真实路网与 AI 逐日行程 |
| **Recording** | 语音转写（Whisper）、结构化纪要报告生成 |
| **Task** | 从对话与录音报告中提取可执行待办（敏感写操作需确认） |
| **Media & Comic** | 照片元数据检查、并行动漫化编辑与九宫格拼图 |
| **Memory** | 带时间戳与来源的事实检索（本地向量检索 / 词法降级） |
| **Sandbox** | 隔离工作区代码与文件任务执行（支持双引擎适配） |
| **Scheduled** | 自主定时 Agent（每日/每周/单次计划触发与执行历史） |

---

## 🗺️ 智慧旅行 · 百度地图官方 MCP 架构

内置 54 城 122+ 热门景区库（每景区专属真实地标封面与双层深度攻略），通过官方 Python `mcp` SDK（Streamable HTTP）接入百度地图 MCP，配合 SQLite 短期缓存与离线降级兜底，实现跨城高铁/航班托运政策自动标注、实时天气联动穿衣建议，以及基于 `BD-09 → GCJ-02` 纠偏的实景漫画/卫星多模式路网导览。

<div align="center">
<img src="docs/architecture/smart-travel-mcp.jpg" alt="Smart Travel Platform Baidu Maps MCP Architecture" width="100%" />
</div>

---

## 🚀 快速启动

### 方式一：Docker 一键部署（推荐）

```powershell
cd backend
Copy-Item .env.example .env
# 在 .env 中填入 QNAI_API_KEY / BAIDU_MAPS_API_KEY 等服务端凭证
docker compose up -d --build
```

启动后访问 `http://127.0.0.1:8000/api/v1/health` 验证状态，API 文档位于 `http://127.0.0.1:8000/docs`。

### 方式二：本地 Python + Flutter 开发

**1. 启动后端（Python 3.12）**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python run_server.py
```

**2. 运行 Android 客户端（Flutter）**
```powershell
cd miaoban_app
flutter pub get
flutter run
```

> 同局域网 Wi-Fi / Windows 移动热点下，App 通过 UDP `18888` 自动发现本机后端，免 USB 接线即可直连；插线调试时使用 `adb reverse tcp:8000 tcp:8000`。

---

## 📂 目录结构

```text
├── backend/
│   ├── Dockerfile & docker-compose.yml   # 生产级容器编排（非 root、健康检查、日志轮转）
│   ├── miaoban/
│   │   ├── api/                          # FastAPI 路由（对话、旅行、定时任务、运维观测、沙箱）
│   │   ├── runtime/                      # MiaoHarness、LangGraph DAG/Send、Checkpoint、审批与定时
│   │   ├── agents/                       # 专职 Agent 与智慧旅行模块（122 景点库、双层攻略、MCP 缓存）
│   │   ├── context/                      # 时序事实记忆、用户风格画像与短视频伴看整理
│   │   ├── tools/                        # Native Skill 注册表、MCP 客户端与 ToolGateway
│   │   └── models/                       # Qwen 极速推理、Whisper、Kokoro + RVC 本地语音
│   └── scripts/check_architecture.py     # 架构分层守卫、策略覆盖率与密钥扫描
├── miaoban_app/
│   ├── lib/features/travel/              # 智慧旅行 4 Tab 闭环（发现/Top3榜单/AI规划/空间/实景导览）
│   ├── lib/features/assistant/           # 多模态对话、定时任务、运维观测与能力中心
│   ├── lib/features/more/                # 彩色卡片功能聚合中心
│   └── android/.../kotlin/               # 跨应用悬浮桌宠、屏幕陪看与后台快捷录音
└── docs/                                 # 架构设计、旅行验收、部署与历史架构图
```

---

## 🛡️ 安全与开源致谢

- **数据与隐私隔离**：账号按手机号单向哈希分目录存储，密码采用 `PBKDF2-HMAC-SHA256` 摘要；所有 API Key 仅保留在服务端 `.env`，绝不编入 APK 或 Git 仓库。
- **架构守卫**：内置 `backend/scripts/check_architecture.py` 自动校验模块分层边界、提示词完整性、权限策略与密钥防泄露。
- **上游致谢**：桌宠交互参考 [dsh-whale-pet](https://github.com/luweiyabo/dsh-whale-pet)，本地音色转换遵循 [dafeiyu-rvc](https://github.com/HermitST/dafeiyu-rvc)（CC BY-NC 4.0）与 [LiveTalking](https://github.com/lipku/LiveTalking) 上游协议。
