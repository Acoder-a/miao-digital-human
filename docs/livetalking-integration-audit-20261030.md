# LiveTalking 官方 Wav2Lip 接入审计与联调（2026-10-30）

## 当前项目的实际链路

- `miaoban_app/lib/features/gallery/companion_page.dart` 保存人物照片、视频及账户档案。
- `realtime_companion_call_page.dart` 负责现有喵伴实时通话，语音仍来自原 ASR/Agent/克隆 TTS，不能被数字人侧的 LLM/TTS 替换。
- `livetalking_client.dart` 负责向 LiveTalking 发送 WebRTC offer、接收数字人视频和向 `/humanaudio` 提交 **同一轮** 原 TTS WAV。
- `digital_human_call_view.dart` 在 WebRTC renderer 可用时显示连续画面；否则回退到旧的服务端 JPEG/Android 本地引擎/人物封面。

## 本分支修正的两处接线问题

1. **协议错配**：原客户端在 LiveTalking 8010 端口调用旧 MuseTalk 独立服务的 `/v1/avatars/{id}/status`、`/v1/avatars/{id}/prepare`。官方 LiveTalking 并无这些路由，上传人物应调用 `POST /api/avatar/task`（`model=wav2lip`、`avatar_id`、`video_file`），并轮询 `GET /api/avatar/task/{task_id}`。此分支已改成官方异步任务协议。
2. **渲染条件遗漏**：旧通话页面只在人物有 `has_photo` 时使用 `DigitalHumanCallView`，用户只上传视频则仍进入 Verdure 载体。现也识别 `has_source_video`。

LiveTalking 的异步任务列表仅在服务运行期间保存。为了避免服务重启后为已有档案重复生成，本分支采用“**先尝试从指定 Avatar 建立 WebRTC 会话；会话建立失败再上传源视频并创建生成任务；任务完成后重连**”策略。注意：当前首次建档仍在通话连接前等待；大型视频或首次加载模型可能使开始通话较慢。后续宜改为创建人物后提前异步预处理，不要在拨号时现场制包。

## 本机 3060 联调前提（仓库没有包含上游二进制权重）

- 当前工程的 `tools/start-livetalking.ps1` 启动 **WSL Ubuntu 内独立部署的官方 LiveTalking 服务**，不是在 `backend/avatar_runtime/` 的 MuseTalk FastAPI 边车上启动。二者 API、模型、端口不同，不能混用。
- 确认 WSL `~/miaoban-runtime/livetalking/` 下有代码、`.venv/bin/python`、`models/wav2lip.pth` 和可启动的默认 Avatar `data/avatars/miaoban_primary/{full_imgs,face_imgs,coords.pkl}`。项目本地原始模型 `models/LiveTalk/wav2lip256.pth` 并不等于 WSL 已复制到运行目录。
- 视频预处理需要 FFmpeg 和 S3FD 人脸检测权重；提供真人授权、面部清楚、正面、带自然轻微动作、口部相对闭合的短视频。
- Windows 上先用浏览器打开 `http://127.0.0.1:8010/index.html`，验证原生 LiveTalking 视频和音频可用，再从手机接入。
- USB 联调：保持 `adb reverse tcp:8010 tcp:8010` 生效（设备经自定义 ADB 端口运行时先保持与脚本一致）。关闭 USB 或跨 Wi-Fi 时不能继续假设手机的 `127.0.0.1` 是电脑。
- App「设备与设置」里的 LiveTalking 地址优先于构建常量；用 Android 真机发起 **新建的、仅上传视频的人物** 通话。预期先等待生成，再看到真正的 WebRTC 人物视频，下一轮 TTS 驱动实时口型；不能用一张会动的 GIF 或原视频循环冒充嘴型推理。
- 检查 `LiveTalking` 日志中的 GPU 是否成功加载、Avatar 生成任务是否 `completed`、WebRTC 连接是否进入 connected、`inferfps` / `finalfps` 是否均达到至少 25（官方实时判定）。验证打断、短音频与挂断后音视频队列清除。

## 已知后续工作（本分支尚未解决）

1. `liveTalkingEndpoints` 总包含 `http://127.0.0.1:8010`，因此 `liveTalkingEndpoints.isEmpty` 分支恒假；旧 `LocalAvatarRuntime` 备用路径不会被这段条件启用。应将两个引擎的选择改为**显式配置 + 连通性回退**，而不是判断 endpoint 集合是否为空。
2. 首次拨号会同步等待视频上传和 GPU 预处理；应移到人物创建之后的后台任务，由 UI 显示进度，不阻塞已有的语音通话。
3. `queueAudioAndWait` 通过轮询 `/is_speaking` 判定播报完成。短音频可能错过 speaking 状态而等待超时，应结合 `/sse`、轮次 ID 和启动/结束确认改进。
4. 音视频共享时钟、WebRTC 真机音轨、断线重连、跨公网 ICE/TURN、帧率及显存都尚未经本分支实测；**静态图片消失 ≠ 自然数字人达到验收**。
5. 官方 LiveTalking 服务接口缺少喵伴账号鉴权，不应将原生 `8010` 及视频上传接口直接开放公网。后续通过经过认证的 API 网关限制用户权限、大小与任务并发。
6. 本分支没有在本会话中的 RTX 3060、WSL、Flutter SDK 或安卓真机上运行测试；合并前请在本地执行 `flutter analyze`、`flutter test`，并用上述步骤验收。

## 参考

- 上游源码：https://github.com/lipku/LiveTalking
- Avatar API：https://github.com/lipku/LiveTalking/blob/main/docs/avatar_api.md
- WebRTC/音频 API：https://github.com/lipku/LiveTalking/blob/main/docs/api.md
