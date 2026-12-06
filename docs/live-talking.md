# 喵伴数字人：LiveTalking / Wav2Lip256

## 运行架构

```text
Flutter 通话界面
  ├─ 喵伴后端：ASR → Agent / 记忆 → 克隆 TTS（生成单份 WAV）
  └─ LiveTalking：WebRTC 视频/音频接收 + `/humanaudio` WAV 驱动 Wav2Lip256
```

App 通过 LiveTalking `/api/avatar/task` 上传授权视频并轮询异步任务；完成后以 profile ID 生成隔离的 `miaoban_<profile>` Avatar 缓存。通话时 App 使用 `/offer` 建立 WebRTC 会话，并把喵伴生成的同一段 WAV 交给 `/humanaudio`。音频由 WebRTC 音轨统一播放，不能再用本地 TTS 播放同一段声音。打断调用 `/interrupt_talk` 并使过期的 Agent/TTS 轮次失效；挂断关闭 peer connection。

## 输入视频

- MP4 或 MOV，可解码，5–30 秒，宽高各 256–1920 像素。
- 上传时须确认已获得人物本人授权。视频按已登录账号保存，使用带鉴权的后端接口下载。
- 选择正面、单人、嘴部清晰且光照稳定的视频。视频中原有的眨眼和轻微动作会作为待机画面循环；避免首尾姿态差异大的素材。
- 这项校验不会自动识别授权关系或验证单人/正脸；上传确认和素材筛选仍由用户完成。

## 本机启动与测试

- 默认服务参数：Wav2Lip、口型输入 256、batch size 4，默认 Avatar `miaoban_primary`。
- 运行 `scripts/livetalking/start-livetalking.ps1` 会先检查 WSL Python 环境、CUDA、FFmpeg、Wav2Lip 权重和 Avatar 缓存，再启动服务。
- `一键启动数字人并连接手机.bat` 会准备 APK、启动 GPU 服务、建立 USB `adb reverse` 并安装应用。电脑浏览器也可直接打开 LiveTalking 页面检查 WebRTC。
- 查看 WSL 服务日志：`wsl -d Ubuntu -- journalctl -u miaoban-livetalking -f`。

## 网络安全边界

当前 LiveTalking 上游的 `/offer`、Avatar 任务与音频接口没有喵伴账号鉴权。默认只用于本机/可信局域网实验，禁止直接对公网开放端口或使用无鉴权公网隧道。公网使用尚需鉴权反向代理、TLS、WebRTC ICE/TURN、来源限制与会话隔离。

## 性能验证记录格式

每次验证记录 GPU 型号/显存、Avatar 输入尺寸、batch size、预热状态、时长，以及推理 FPS、最终 WebRTC FPS、CPU 编码耗时、发送队列高水位、丢帧、首音/首帧时间和端到端延迟。基准目标是单路持续 25 FPS；推理 FPS 高于 25 并不代表输出没有积压。当前工程日志能记录推理和最终帧率及发送队列长度，但 CPU 编码耗时、WebRTC 丢帧与端到端延迟尚未形成完整观测链路，RTX 3060 实时回归仍须在可用 WSL GPU 与 Android 真机上执行。
