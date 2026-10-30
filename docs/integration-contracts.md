# 喵伴第一阶段接口契约

本文件描述手机应用已经预留的边界。服务端及真实项链通信尚未实现；以下协议是后续双方联调的约定，不代表已有服务可调用。

## 设备抽象

入口：`miaoban_app/lib/services/device_adapter.dart`。

`DeviceAdapter` 统一提供 connect、disconnect、capturePhoto、startVideo、stopVideo、startAudio、stopAudio、playExpression、getStatus。

- 当前 `PhoneDeviceAdapter` 调用手机 `CameraService` 和 `AudioService`，返回采集缓存文件路径；`AppController.saveCapture` 将文件复制至应用私有目录，并在 SQLite 建立索引后清理缓存。
- 页面中只有相机预览需要访问相机控制器。业务中的采集命令经设备适配器执行。接入项链时仍需为远程视频预览实现独立视图，不应直接复用手机 CameraPreview。
- `NecklaceDeviceAdapter` 是显式不可用的占位实现。`getStatus` 返回未连接，电量和固件为 null；采集调用抛出 UnsupportedError。
- `DeviceStatus` 包含设备模式、连接状态、相机是否初始化、音频/视频录制状态及可空的电量/固件字段。

建议未来设备命令信封：

```json
{
  "protocol_version": 1,
  "request_id": "unique-request-id",
  "command": "expression.set",
  "parameters": {"expression_id": "ponder"}
}
```

应答携带相同 request_id、success、result 或 error；重复 request_id 不应重复启动录制。需要单独定义设备能力发现、文件校验、分块传输、断点续传和错误码，不能把手机缓存路径当成设备路径。

## 表情协议

目录 `assets/emotes/catalog.json` 保存 expression_id、显示名称、原文件名、缩略图及帧数、尺寸、时长、SHA-256；`ExpressionService` 保存状态与表情的映射。

| 状态 | 默认 expression_id | 依据 |
|---|---|---|
| idle | smile | 现有微笑动画 |
| video | investigate | 现有观察表情，作为专注反馈 |
| listening | leisure | 现有平静表情，作为倾听反馈 |
| photo | laugh | 大笑动画 |
| saved | confident | 自信动画，作为完成反馈 |
| thinking | ponder | 思考动画 |
| error | question | 疑惑动画 |

临时反馈 4 秒后回到 idle。用户可以重设每个状态。自定义素材使用 `custom_<timestamp>` ID，仅在本机有效；向项链发送前必须协商素材是否存在并完成格式转换/下发。Flutter 播放 GIF 不等价于 MCU 支持 GIF。

## FastAPI HTTP 边界

客户端封装：`lib/services/backend_service.dart`（Dio）。设置页当前仅主动调用 GET /health；不自动上传任何媒体。HTTP 明文仅在 Debug Manifest 开启，以支持本地网络调试；发布版应使用 HTTPS。

| 方法与路径 | 请求 | 预期响应 |
|---|---|---|
| GET /health | 无 | `{"status":"ok"}` |
| POST /v1/recordings | multipart: audio 文件、mode | task_id、state |
| POST /v1/comics | multipart: images 文件列表、style | task_id、state |
| GET /v1/tasks/{id} | 路径中的任务 ID | 状态、进度、结果/错误 |
| POST /v1/tasks/{id}/cancel | 任务 ID | 取消结果 |

统一任务响应建议：

```json
{
  "task_id": "task-id",
  "state": "running",
  "progress": 0.4,
  "stage": "transcribing",
  "result": null,
  "error": null
}
```

`state`: unavailable / queued / running / succeeded / failed / cancelled。progress 不可用时为 null，不伪造百分比。`result` 应返回受授权的服务端资源 ID/URL，不能返回服务器本地路径。后续增加鉴权、幂等键、任务轮询退避、取消确认与下载校验。当前接口预留不会因为地址健康检查通过便启用尚未实现的 AI 业务。

## 报告模型及溯源

`AiReport` 字段：id、kind、title、audioPath、createdAt、content、state。SQLite reports 表按 ID 保存 JSON。当前历史列表真实为空，不预置假报告。

后端 content 建议包含 summary、segments、actions、uncertainties。每个引用包含 source_recording_id、start_ms、end_ms 和原始转写文本。就诊摘要保留同样的溯源结构。自动提取待办仅形成候选，用户明确确认后才能调用本地 saveTodo；后端不得直接替用户创建提醒。

## 本地存储

- SQLite schema v1：media、todos、reports。
- media 索引包括类型、标题、本地路径、创建时间、字节数、时长、宽高、可空帧率、收藏标记及录音模式。
- todos 包括标题、备注、创建时间、截止时间、完成与提醒开关。
- 文件在 getApplicationDocumentsDirectory()/media，SQLite 在 getDatabasesPath()。
- custom_ip 保存用户导入的 IP，SharedPreferences 保存主题、后端地址、表情映射。
- 搜索使用参数化 SQL LIKE，转义 `%`、`_` 和反斜杠，针对标题、类别及任务备注；尚不检索音频语义或图像内容。
- 删除媒体先在私有目录重命名暂存，再删除数据库记录；数据库失败时恢复文件。文件信息读取失败会撤销导入副本，保留原始输入。
- 系统相册导出使用 Android MediaStore，应用卸载不会删除已导出的图片；未导出的私有媒体与数据库会随卸载清除。

## 时间和通知

本地时间输入转换为 DateTime/epoch 存储；通知从 Android 时区初始化 timezone，使用 inexactAllowWhileIdle，未申请精确闹钟特权。拒绝通知权限时仍保存任务，关闭其 reminder 标记并提示。任务完成/删除会取消通知，修改时间会重新排程。系统时区变更后的已有提醒语义、设备重启及各厂商省电策略需要真机长周期验收。
