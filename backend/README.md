# 喵伴 V2 自研多 Agent 服务

后端由原生 Python、asyncio、FastAPI、SQLite、Pydantic、httpx 和 Pillow 组成；没有 LangChain、LangGraph、CrewAI、AutoGen 或其他 Agent 编排框架。`miaoban/agents.py` 包含七类专业 Agent，`engine.py` 实现计划、依赖调度、并发、取消、重试和持久化状态，`schemas.py` 定义步骤与消息协议，`evaluator.py` 用确定性规则核对真实产物。独立 System Prompt 在 `miaoban/prompts/`。

## 启动

在 PowerShell 中：

```powershell
Set-Location 'E:\毕设设计\backend'
python -m pip install -r requirements.txt
Copy-Item .env.example .env  # 首次配置才需要；本机已经创建 .env
# 在 .env 中分别设置 QNAI_API_KEY（Flash/Plus）和 DASHSCOPE_API_KEY（Qwen-Image-3.0）。
# 为 MIAOBAN_APP_TOKEN 使用独立随机值；仅首次创建主账号时输入此初始化口令。
.\run.ps1
```

`run.ps1` 默认监听 `0.0.0.0:8000`，用于本机开发。公网部署见 `..\docs\public-deployment.md`：Uvicorn 只监听服务器回环地址，由 Nginx 在 HTTPS `/api/v1/` 路径反向代理。APP 不提供地址输入框，发布者在构建时预置稳定入口。私人业务接口使用 `Authorization: Bearer`，会话有效期30天并在持续使用时滑动续期。兼容开发探针的 `X-Miaoban-Token` 只应在服务器本机使用，不能写入 APK。七牛云和阿里云模型密钥只存在服务器环境文件中。

手机号账号密码仅存 PBKDF2-HMAC-SHA256 加盐摘要，连续5次失败锁定5分钟。每个账号使用由手机号单向哈希得到的独立目录，任务、媒体、记忆、报告、用量和生成文件互不读取。APP 不保存明文后端密码；登录后保存可撤销会话。旧版本的本机账号会在用户下一次正常输入手机号和密码登录时自动迁移，不要求输入服务地址。

本机已创建 `.env` 并启动服务。用户在聊天中发送了模型密钥；它已经暴露于聊天记录。模型联调完成后应到七牛云后台轮换，并只更新本机 `.env`，无需重新构建 APP。

## 主要 API

| 接口 | 作用 |
|---|---|
| `GET /api/v1/health` | 服务状态和音频能力标志 |
| `POST /api/v1/media/photos`、`/media/videos`、`/recordings` | 主动上传，30 MB 上限、格式检查、随机文件名，文件在 `storage/uploads` |
| `POST /api/v1/auth/register`、`/auth/login`、`/auth/logout`、`GET /auth/me` | 手机号注册、密码验证、会话续期与撤销；`/auth/setup`仅为本机管理员兼容入口 |
| `POST /api/v1/comics/captions` | 对每张原始照片用本机 Chinese CLIP 建议短配文；不确定时建议中性短句，供用户手动修改 |
| `POST /api/v1/comics/generate` | 以 `{"media_ids":["不同照片ID"],"style":"治愈水彩","captions":["短配文"],"layout":"auto"}` 启动1–9张照片逐张动漫化、单场景构图及一张最终作品任务；`layout=custom` 时增加 `anchors:[[0.25,0.25],...]`，每张图一个归一化控制点；兼容旧版原始ID数组 |
| `PATCH /api/v1/comics/jobs/{id}/composition` | 对已完成作品修改每张配文、形状模板或自定义控制点，无需重新生图 |
| `POST /api/v1/reports/generate` | 用本机 faster-whisper-small 转写录音，Plus 整理报告，Flash 提取待确认任务 |
| `POST /api/v1/reports/from-text` | 用用户提供的真实原文经 Plus 生成报告，并由 Flash 提取待确认任务 |
| `GET/PATCH /api/v1/reports/{id}` | 查看并由用户修订摘要 |
| `POST /api/v1/tasks/extract`、`/tasks/{id}/confirm` | 从文字提取建议，显式确认后由手机创建本地待办 |
| `POST /api/v1/memories/search` | 后端实际来源筛选 + Flash 答案 |
| `GET /api/v1/companion/capabilities`、`/profiles` | 查询语音/动漫能力及账号内的陪伴人物 |
| `POST /api/v1/companion/calls`、`WS /calls/{id}/realtime`、`/calls/{id}/end` | 按人物隔离的实时语音陪伴；WebSocket接收16kHz PCM并自动转写、检索长期记忆、生成回答与TTS，旧`/turns`接口继续兼容 |
| `GET/DELETE /api/v1/companion/profiles/{id}/memories` | 查看和删除该人物可用于后续通话的长期记忆 |
| `GET /api/v1/agent/jobs`、`/{id}`、`/{id}/file`、`/{id}/cancel`、`/{id}/retry` | 任务中心、产物、取消与重试 |
| `GET /api/v1/usage` | 实际记录的成功调用次数、Token与估算人民币成本 |
| `GET /api/v1/expressions`、`POST /api/v1/expressions/play` | 原 IP 映射与确定性表情规则 |
| `DELETE /api/v1/data?confirm=DELETE_MY_DATA` | 用户明确确认后清理后端任务、媒体、报告和生成文件；手动备份保留 |

所有失败任务保留错误原因；服务重启时将未终结任务标成中断失败，不会自动重放收费调用。重试需要用户主动触发；同一照片、画风和当前单场景提示词已成功生成的单图有内容哈希缓存。旧提示词生成的多格缓存不会复用。最终作品只有一张图、画面数等于输入照片数；每张照片只提供一个独立画面，不把一张图拆成九格。多张图的拼片用相邻多边形填满画布，图像统一等比缩放后用形状蒙版裁切，人物、物体与透视不会被异形边界拉伸；边缘可能裁去少量图像。圆形分镜将最后一张图作为圆形叠层。配文直接叠在图内，单张图无分割线。用户可以选择模板或拖动控制点自定形状。自动配文若无法可靠识别则使用不同的中性短句，不会把“吃火锅啦~”套用到无关画面。`AgentMessage`、步骤、工具调用、模型用量和结果均写入 SQLite。录音在本机使用 faster-whisper-small CPU/int8 转写，首次运行会下载模型；没有识别出清晰语音则拒绝生成报告。用量金额依据七牛云公开标准价格做近似估计，最终以服务商账单为准。

配文识别使用本机 `OFA-Sys/chinese-clip-vit-base-patch16`。首次部署时需预先在 Python 环境中下载该模型的 safetensors 权重及处理器文件；服务运行时只读本机缓存，若模型尚未准备好则返回留空配文，允许用户手动填写，不会伪造识别结果。可运行：

```powershell
python -c "from transformers import ChineseCLIPModel, ChineseCLIPProcessor; n='OFA-Sys/chinese-clip-vit-base-patch16'; ChineseCLIPModel.from_pretrained(n, use_safetensors=True); ChineseCLIPProcessor.from_pretrained(n, use_fast=False)"
```

## 运行验证

```powershell
python -m pytest -q
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/health'
```

模型独立探针 `probe_models.py`、`probe_audio.py`、`probe_image_aliyun.py` 和完整文字链路 `probe_workflow.py` 均从环境或本机已忽略的 `.env` 读取密钥，源码不含密钥。V3结果见 `..\docs\archive\v3-verification.md`。完整请求需带登录会话，OpenAPI定义可通过服务运行后的 `/openapi.json` 查看。

资料备份：在backend目录运行 `python scripts/ops/backup.py`，会生成包含 `auth.db`、所有账号独立SQLite、已上传及已生成媒体的完整ZIP到数据目录的 `backups/`。迁移时使用 `python scripts/ops/restore_backup.py <ZIP> --target <新空目录>`，恢复脚本拒绝覆盖非空目录。备份含私人录音和报告但不含模型密钥，需由用户妥善保管；公网与本机不是自动实时数据同步。APP设备设置页可清除本机搜索历史，或经再次输入确认词清理后端私人数据；清理后端不会碰本机媒体/待办或手动备份。公网到电脑的完整迁移步骤见 `..\docs\hybrid-connectivity.md`。

## 当前边界

0.8.0 语音陪伴、可授权上传的动漫人物/音色及跨次长期记忆的部署条件与当前状态，见 [0.8.0 语音陪伴说明](../docs/archive/0.8.0-companion.md)。用户要求暂不启动服务器，不能把本机测试当作公网通话验收。

Flash和Plus文本调用保持原配置不变。Qwen-Image-3.0已在先前后端联调中完成图像编辑及合成图下载。本次单场景提示词与选图限制改动按用户要求未再进行功能测试，需用户自行验收。2026-10-12 此前实测 Flash 和 Plus 均返回 `HTTP 403 account_billing_suspended`，在服务商恢复计费前，文字报告、待办和记忆问答的真实模型步骤无法完成；不要把任务提交成功误当作 AI 结果成功。本地中文合成录音的转写已验证，真实用户录音尚需验收。真人医学录音的识别与摘要必须由用户核对。
