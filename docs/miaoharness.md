# MiaoHarness 与 LangGraph

MiaoHarness 负责账号上下文、决策路由、工具授权、执行校验和对外事件。LangGraph 在治理层内运行耗时业务，提供依赖调度、检查点、并发扇出和人工确认。现有模型和媒体客户端继续负责实际调用及用量统计。

Flutter 文字对话支持显式 `mode: "chat"`，直接复用陪伴对话。实时陪伴继续使用独立的 WebSocket，LiveTalking 继续使用 WebRTC，两者不等待任务图。录音报告、漫画、待办、记忆和旅行规划走后台任务入口。

## 源码边界与运行时约束

HTTP 路由在 `miaoban/api/` 内注册。模型客户端位于 models，提示词位于 prompts。context 依据当前账号检索带来源的事实，并在字符预算内装配最近的完整问答。tools 提供原生 Skill 与 MCP 网关，agents 实现业务角色与旅行子图。runtime 管理状态、调度、审批、检查点与账本。realtime 独立处理实时陪伴，infra 提供配置、身份与存储。

`HARNESS_MAX_EXTERNAL_CALLS` 设置单次任务外部调用上限，默认 96。`HARNESS_MAX_COST_CNY` 可选。设置后，费用未知或预留后超过上限的调用会在发送前被拒绝。SQLite 写事务同时预留额度和登记在途调用。供应商已受理但响应丢失时保留在途记录，恢复任务不会自动重发同一笔请求。已有产物优先从业务存储复用。显式重新提交产生新的任务 ID。

`GET /api/v1/audit/events` 需要现有账号认证，支持 limit 和 after。客户端把响应里的 next_cursor 原样传入 after。游标绑定账号，错误或跨账号游标返回 400。审计只追加受控事件、摘要引用与计数，原文留在业务存储。旧任务 SSE 的数字游标协议继续使用。

## 从请求到业务图

1. `DecisionProviderManager` 为显式服务入口和短寒暄提供本地路径。其余短指令交给现有 `LLMClient.json()` 的 `settings.flash` 模型，仅传经过常见敏感片段过滤的当前指令。配置为空、本地文本模式、超时、结果无效或置信度不足时使用确定性规则。
2. 结构化输出通过 Pydantic 严格校验。允许单一业务路由，也允许最多三个注册能力组成复合任务，子任务依赖使用从零开始的索引。模型可以要求补充关键信息，执行授权仍由应用和网关确定。
3. `AgentOrchestrator` 通过 `ToolGateway` 分发原生 Skill。`PolicyEngine` 核对当前账号及写操作的明确确认。远程 MCP 必须在服务端注册，地图能力通过百度白名单调用。待办抽取只生成候选内容，用户确认后才保存实际待办。
4. `TaskPlanner` 根据白名单构造步骤，`validate_plan()` 检查动作、依赖及环路。`StateGraph` 以 `Send` 派发依赖满足的步骤，调用已有 Agent。`ExecutionEvaluator` 核对实际产物和来源；可修复的结构问题走限次修复，错误反馈只保留受控摘要。

## 任务保存、恢复与审批

- 每个登录账号在独立数据目录使用 `langgraph_checkpoints.db`。`AsyncSqliteSaver` 在任务执行期间打开，以任务 UUID 作为 `thread_id`，结束后关闭连接。图状态仅保留任务和产物引用、计数及安全状态，原文和实际业务产物留在账号原有存储。
- 步骤结果继续投影到原 `jobs` 表，旧任务详情、轮询及取消接口可继续使用。服务重启时仍在运行的任务标为中断，等待用户操作。
- 配置了图像付费通道或漫画任务至少有四次图像编辑时，以 `interrupt()` 暂停并展示图片数量。费用无法确认时以空值表示。任务状态为 `waiting_confirmation`，需要用户明确批准才能继续。组合旅行和云端录音转写也在相应供应商已配置时请求确认。
- 显式 `resume` 从检查点续跑并复用已完成的工作。旧 `retry` 保留重新提交的语义。若供应商已经处理请求但连接中断，系统无法保证供应商端的调用恰好一次。

## 端点与事件

以下路径以 `/api/v1` 为前缀，均沿用现有鉴权。

| 端点 | 行为 |
| --- | --- |
| `POST /harness/events` | 提交意图或文字对话，`mode` 支持 `auto`、`chat`，默认自动。聊天可提供最近完整问答，最多 12 条。 |
| `GET /harness/capabilities` | 查询原生技能、允许的 MCP 服务和人物配置。 |
| `POST /harness/tools/execute` | 通过工具网关调用已注册且已授权的能力。 |
| `GET /agent/jobs/{job_id}` | 查询原任务状态、步骤和产物。 |
| `POST /agent/jobs/{job_id}/resume` | 阐明用户是否批准等待中的任务，例如 `{"approved":true}`。已失败或重启中断的任务可显式继续。 |
| `GET /agent/jobs/{job_id}/events` | 通过 SSE 订阅当前账号的任务事件。支持 `Last-Event-ID` 和 `after` 游标续读。 |
| `POST /travel/plans/{id}/resume` | 继续已中断的旅行规划，复用已保存的地点及交通结果。 |
| `GET /companion/proactive-check` | 读取当前账号由真实来源触发的关怀提示。 |
| `POST /chronicles/generate` | 按当前账号的媒体、报告、记忆或旅行来源 ID 生成生活手账。 |
| `GET /chronicles/{job_id}` | 读取手账状态及来源引用。 |
| `GET /chronicles/{job_id}/file` | 下载已验证的 Word 手账。 |

任务事件包含 `run_started`、`route_decided`、`step_started`、`step_verified`、`step_retrying`、`interrupt_required`、`state_delta`、`expression_event`、`run_completed`、`run_failed` 等。返回的是面向状态展示的摘要。客户端漫画页和任务中心使用现有轮询及新版审批接口，等待审批或结束时，SSE 消费者可按游标重连。

桌宠在用户授权的视觉轮次中，根据用户明确说出的请求显示旅行、待办或记忆检索建议。到达客户端的建议不触发任务，旅行草稿还需确认生成。

## 账号会话、记忆和关怀

普通会话在当前账号数据库持久化最近若干轮，客户端显式历史仍按既有约定只参与当次对话。录音报告和通话结束时从可核对资料抽取有限类型的时序事实。事实保留来源和起止有效期，同一实体属性变化后可区分当前与历史值。

检索优先使用 SQLite FTS5 trigram，并覆盖短词查找。配置兼容的本地嵌入模型及可加载的 `sqlite-vec` 时可以结合向量排序。缺少模型或扩展时使用词法检索，不自动下载模型。主动关怀只从当前账号已存在的旅行、待办或带日期的复诊记录，以及近期会话情绪中选取触发源。它给出轻关怀和来源跳转，不自动发送消息或变更计划。

## 配置与验证

服务端从 `Settings.from_env()` 读取配置。路由复用现有 `QNAI_API_KEY` 和 `MODEL_FLASH`，`MIAOBAN_ROUTER_TIMEOUT_SECONDS` 默认 8 秒，`MIAOBAN_ROUTER_CONFIDENCE_THRESHOLD` 默认 0.75。`HARNESS_MAX_STEPS`、`HARNESS_TIMEOUT_SECONDS` 保留。`MIAOBAN_MEMORY_EMBEDDING_MODEL` 可指向已准备的本地模型目录。地图密钥通过服务端 `BAIDU_MAPS_API_KEY` 配置。`backend/.env.example` 只含示例和占位项。

在仓库根目录安装后端依赖后运行：

```powershell
python -m pip install -r backend/requirements.txt
python -m pytest backend/tests
python backend/evals/run_eval.py --offline
python scripts/verify/check_harness_contract.py
```

离线验收覆盖路由和权限、审批、断点恢复、旅行重规划、记忆更新以及 API 隔离。真实模型、地图、公网部署及数字人真机效果需在相应环境单独验证。历史版本见 [原路由方案归档](archive/0.9.30-agent-harness-jev.md)。
