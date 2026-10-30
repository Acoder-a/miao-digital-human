# MiaoHarness 改造与验证说明

## 2026-10-21 验证补记

本轮已运行后端全套测试（44 项通过），MiaoHarness 定向测试在补入 Windows MCP UTF-8 用例后 13 项通过；Flutter 静态分析无问题、客户端测试 15 项通过。使用无私人内容的短指令实际调用 TypeSafe Jev 网关，曾收到一次 HTTP 503，后续调用成功返回 `bocha-jev-v1`、`reminder`、置信度并被当前适配器解析。演示 MCP 的 stdio 工具发现与中文搜索已验证。公网 `https://47.93.229.148` 的新 Harness 能力接口目前返回 404，说明公网后端尚未部署本版；本轮没有部署服务器。App 已加入后端版本检测与提示。以下“尚未验证”描述指首次代码交付时的状态；公网端到端与实体手机安装仍未验证。

APK 已打包为 `dist/miaoban-0.9.31-miaoharness-debug-arm64.apk`，版本 `0.9.31 (62)`，`arm64-v8a`，ZIP 内容校验通过；SHA-256 为 `248a24dcbb8111d52e5b552f1287d22d3c157546a15c288490bf28ba901c03c2`。这是调试签名安装包，实体设备当时未连接，未完成安装验证。Gradle 目前限定 `arm64-v8a`，未生成多 ABI 通用包。

## 1. 当前工程

工程保留现有 Flutter Android 客户端、FastAPI 后端与 Verdure 3D 实验室。后端原有 TaskPlanner / TaskScheduler、素材、漫画、录音报告、待办、记忆、表情 Agent、SQLite 分账户存储、Qwen 对话与云端语音服务。本轮没有迁移数据库、改写通话 WebSocket、删除旧 API，也没有制作新 APK。视频 1080p/30FPS、数字人实时口型等并非本轮 Harness 实现范围。

## 2. 新架构

`Flutter → /api/v1/harness/events → AgentRuntime → DecisionProviderManager (Jev → rules) → AgentOrchestrator → ToolGateway → Native Skill / MCP`。聊天分支回用 CompanionChat + Qwen；耗时业务分支提交现有持久化 TaskScheduler，结果仍从任务中心的 `/api/v1/agent/jobs/{id}` 取得。EventBus、StateManager、SessionManager、PolicyEngine、ErrorRecovery 在 `miaoharness/core.py`。每次请求有超时；已有业务计划校验最多 32 步且接受配置更低上限。任务执行仍可通过原任务接口取消，运行时事件另有取消入口。异常不自动重放收费调用。

## 3. 文件改动

- 新增 `backend/miaoban/miaoharness/` 下的 `core.py`、`decision.py`、`skills.py`、`mcp.py`、`gateway.py`、`persona.py`、`memory.py`、`demo_mcp.py`。
- 修改 `backend/miaoban/config.py`、`jev.py`、`api.py`、`backend/.env.example`、`backend/tests/test_harness.py` 和 Flutter `lib/services/backend_service.dart`。
- 旧文档 `docs/0.9.30-agent-harness-jev.md` 已标注为历史说明。

## 4. Jev 网关

唯一配置入口是 `Settings.from_env()`。服务端环境变量为 `JEV_ENABLED`、`JEV_API_URL`、`JEV_MODEL`、`JEV_GATEWAY_API_KEY`、`JEV_TIMEOUT_SECONDS`、`JEV_MAX_RETRIES`、`JEV_CONFIDENCE_THRESHOLD`。示例文件只含占位符，密钥不能进入 Flutter、Git 或日志。即使 `.env.example` 示例启用，实际环境默认关闭；需要管理员显式设置密钥和启用。当前代码只发最长 240 字的脱敏短指令，不发送任务 payload、录音、照片、转写或记忆原文。超过长度直接走规则回退。Jev 的 Choice、Score、Noul 分开解析；Noul 概率不作为授权。HTTP、超时、模型不一致、格式异常和低置信度均回退。本轮没有调用真实网关，TypeSafe 中转实际字段仍需用非敏感样例校准 `parse_jev_response()`。`JEV_MAX_RETRIES` 保留配置，但当前实现零自动重试以避免扣费重复。

## 5. Native Skill 和 MCP 注册

`build_native_skills()` 包装现有业务为 reminder、memory_search、meeting_summary、anime_image、photo_search、emotion_expression。`SkillRegistry.register()` 传入稳定 ID、版本、Pydantic 输入输出模型、权限和 async execute；`set_enabled()` 可停用。提醒 Skill **仅生成建议**，实际确认仍走现有 `/api/v1/tasks/{id}/confirm`，没有由 Jev 自动创建提醒。照片搜索只返回当前账户元数据。

MCP 用服务端 `MCPServerConfig` 白名单注册，工具 ID 形如 `mcp:knowledge_demo:search_knowledge`；原生 Skill ID 形如 `native:photo_search`。当前默认仅注册 `knowledge_demo`，只提供公开帮助的只读搜索，不读取个人记忆。客户端支持 stdio JSON-RPC 和 Streamable HTTP 的 JSON/SSE 响应、`initialize`、`tools/list`、`tools/call`、参数基础类型校验、超时和按次重连。远程配置仅允许 HTTPS。复杂 JSON Schema（如 oneOf、嵌套约束）、SSE 会话恢复和更多协议版本尚未验证；接入具体第三方 MCP Server 前需按其实际协议补足。MCP 工具也必须经 `ToolGateway` 的白名单与权限判定。写工具即使在白名单内，也需要客户端单独发送确认标志；模型路由不能设置该标志。

## 6. Flutter 通信

现有 `BackendService` 增加 `harnessCapabilities()`、`sendHarnessEvent()`、`executeHarnessTool()`。所有请求仍使用现有用户 Bearer / 应用 token。事件响应包含 `state/route/message/result/expression/provider`；`result.job_id` 存在时继续轮询既有任务接口。`expression.play` 是可序列化的展示事件，播放与高频动画留在客户端。当前尚未把新接口挂进具体 Flutter 页面，现有页面继续使用原服务接口，避免回归。新通话语音链路也没有切到 Jev。

## 7. 状态与缺口

已写入：结构化决策和规则回退、现有业务 Skill 包装、统一工具入口、按账户运行时、只读 MCP 示例、Persona 包及 FlutterAdapter 协议、SessionMemory 与现有 SQLite 检索适配。

尚未完成：新 Harness 专属前端页面与确认 UI、Jev 网关真实返回字段校准、通用 Qwen 决策回退、可配置外部 MCP 服务管理界面、MCP 完整协议兼容、长期记忆跨会话的自动摘要、桌宠/数字人实体适配器。现有陪伴通话和原业务 API 保持原流程。功能均未在本轮运行验证。

## 8. Windows PowerShell 手动验证（由用户自行执行）

```powershell
cd E:\毕设设计\backend
Copy-Item .env.example .env
# 编辑 .env，并仅在本机填入自己的 JEV_GATEWAY_API_KEY 与应用 token。
python -m pytest tests/test_harness.py -q
python -m uvicorn miaoban.api:app --host 127.0.0.1 --port 8000
```

如果本机通过 `main:app` 启动，请沿用现有项目脚本；上面的启动模块需以实际入口为准。带认证调用 `GET /api/v1/harness/capabilities`，然后 `POST /api/v1/harness/events`，JSON 示例：`{"session_id":"manual-1","text":"你好","payload":{}}`。会议任务应提供当前账户已上传的 `recording_id`。通过 `POST /api/v1/harness/mcp/knowledge_demo/discover` 发现演示工具，再调用 `/api/v1/harness/tools/execute`，参数 `{"session_id":"manual-1","tool_id":"mcp:knowledge_demo:search_knowledge","arguments":{"query":"报告"}}`。不要把密钥放到请求体或聊天消息里。

## 9. 离线 Mock

`backend/tests/test_harness.py` 中的 httpx.MockTransport 和 MockDecisionProvider 可覆盖网关请求、低置信度、服务故障、错误模型、Noul 分离与权限边界，不连接或消费真实 Jev。先用 Mock 跑通，之后由管理员自行决定是否用测试密钥调用真实服务。当前未执行这些测试。

## 10. 扩展顺序

先依据真实但去敏的网关样例校准解析器；再让 Flutter 任务中心使用新事件入口并增加明确的写操作确认；然后补 MCP 协议一致性、持久化 Session/Episodic 记忆与更多 Persona；最后将桌宠和数字人载体实现为相同 EmbodimentAdapter。低延迟通话与动画继续走现有直接通道，不应被 Jev 请求阻塞。
