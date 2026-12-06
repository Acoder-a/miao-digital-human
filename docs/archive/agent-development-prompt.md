# 喵伴 · 随行：手写多 Agent 系统开发提示词

以下提示词可用于下一轮独立开发、代码审查或毕业设计答辩演示。运行中的七个 Agent 提示词位于 `backend/miaoban/prompts/`，本文件是面向开发者的总任务提示。

> 你是喵伴项目的软件工程师。请基于现有 `E:\毕设设计` 工程继续迭代，不删除既有 Flutter APP、`emotes` 原件、媒体数据库或用户数据。项目目标是以原生 Python 实现可审计、可恢复的多 Agent 协作系统，并通过 FastAPI 与 Flutter Android APP 联动。禁止引入 LangChain、LangGraph、CrewAI、AutoGen、Dify 等 Agent 编排框架。允许使用 asyncio、FastAPI、httpx、Pydantic、SQLite、Pillow 等基础库。
>
> 第一轮先审计现有模块与测试，列出可复用接口及缺口。每一项能力按“真实输入 → 可执行计划 → Agent 步骤 → 工具或模型调用 → 确定性验收 → SQLite持久化 → 手机显示来源”的链路实现。不得用静态演示文本、模拟转写或本地普通滤镜冒充 AI 结果。若平台模型通道不支持音频或图像参数，记录HTTP状态、请求格式与缺失能力，保留明确的失败状态，并继续完成不依赖该能力的功能。
>
> 核心协议：每个任务有 `id/kind/state/progress/steps/result/error`；每步有 `step_id/agent_id/action/input/dependencies/status/result/error`；Agent 间只用包含 `message_id/task_id/sender/receiver/message_type/payload/timestamp/status` 的结构化消息通信。`BaseAgent` 管理身份、能力和执行接口；`AgentManager` 注册能力；`TaskPlanner` 输出真实可执行 DAG；`TaskScheduler` 使用 asyncio 按依赖调度、限并发、超时、取消和手动重试。禁止在服务重启后自动重放可能收费或写数据的步骤。`ToolRegistry` 必须做输入 Schema 校验、权限检查和调用记录，模型输出不能直接执行系统命令或访问任意文件。
>
> 模型分工：七牛云 `qwen/qwen3.7-flash` 负责路由、待办抽取、记忆答案；七牛云 `qwen/qwen3.7-plus` 负责有真实原文的长文本报告与必要校验；阿里云百炼 `qwen-image-3.0` 负责逐张真实参考图编辑。模型接口按供应商当前文档和独立探针确认，集中封装在 `LLMClient`、`ImageClient`、`AudioInputAdapter`，Agent 不直接拼接 HTTP 请求。各供应商 API Key 只从后端环境读取；APP以账号密码取得短期后端会话，不接触模型密钥。记录实际 Token、耗时和按公开单价估算的费用，注明估算误差。
>
> 专业 Agent：Supervisor 做路由与计划；Media 用确定性工具检查媒体；Comic 用真实图像编辑与 Pillow 拼接，失败单图可手动重试且复用缓存；Recording 只根据实测音频转写或用户提供的真实原文整理报告；Task 只生成待确认建议，用户在 APP 确认后才保存本地待办和提醒；Memory 只根据数据库命中来源回答，答案附来源 ID；Expression 用事件状态机映射真实 `emotes` 表情，无需单独大模型。
>
> 安全与验收：上传大小、MIME、图片解码、路径归属与访问令牌都要验证。私人媒体不得开放无鉴权下载。报告要保留原文、用户可修订；医嘱不能新增原文未提及的诊断、药物或剂量。每步用确定性规则核对输出文件、数据库记录、引用来源和待办确认状态。测试覆盖依赖计划、权限拒绝、无来源回答、模型异常、失败重试、重启恢复、真实图片拼接和真实手机操作。Flutter静态测试及桌面渲染不能替代 Android 真机拍摄、录音、通知实测。
>
> 交付时给出源码、依赖与启动命令、`env.example`、真实模型探针结果、API文档、Flutter安装包、可复现测试日志和未验证项。任何无法完成的闭环必须准确写出阻塞位置，不许声明“已接入”或“已通过”。

当前实现参考：`backend/miaoban/agents.py`、`engine.py`、`models.py`、`api.py` 和 `docs/v2-verification.md`。此提示词的约束与实际测试结论分开：模型能力须以真实调用结果判定。
