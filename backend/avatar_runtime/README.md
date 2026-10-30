# 视频数字人 GPU 服务

本服务只运行 MuseTalk 口型推理。喵伴主 API 继续负责用户认证、对话 Agent、情绪判断和声音克隆；主 API 把已经合成的同一段 WAV 与用户授权视频交给本服务，再将返回的视频帧通过通话 WebSocket 发给手机。推理失败时，语音通话仍可继续，画面回退到档案封面。

## 接受的视频

- MP4 或 MOV，5 至 30 秒，单人正面脸部清楚可见，建议稳定光线、无遮挡、头部自然活动。
- 分辨率至少 256 像素，文件不超过 80 MB；不符合条件或检测不到脸时，档案状态会显示处理失败。
- 这表示“支持范围内的视频”，不承诺任意内容都能成功。多人、动画、侧脸、极暗视频和剧烈运动需要先换成合适片段。

## 模型与授权

推理参考 OpenAvatarChat 的 MuseTalk 处理器，代码保留在 `third_party/openavatarchat-extract`，MuseTalk 子模块来源保留在 `third_party/musetalk-extract`。使用前需阅读随仓库保留的上游 LICENSE 与依赖许可证。模型权重没有放进代码库或 APK；部署者需从 MuseTalk 官方仓库及其 README 列出的组件来源下载，并逐项核对模型和人脸组件的使用条款。

权重目录（`MIAOBAN_MUSETALK_MODEL_DIR`）至少需要以下结构：

```text
models/
├── musetalk/
│   ├── musetalkV15/unet.pth
│   ├── musetalkV15/musetalk.json
│   ├── whisper/
│   │   ├── config.json
│   │   ├── preprocessor_config.json
│   │   └── pytorch_model.bin
│   └── dwpose/dw-ll_ucoco_384.onnx
├── sd-vae/config.json
├── sd-vae/diffusion_pytorch_model.bin   # 或 .safetensors
└── face-parse-bisent/
    ├── 79999_iter.pth
    └── resnet18-5c106cde.pth

```

目录布局与 OpenAvatarChat 的 `scripts/download_models.py --handler musetalk` 保持一致。使用该脚本下载权重后，将其生成的 `models/` 内容复制到 `MIAOBAN_MUSETALK_MODEL_DIR`；S3FD 权重需保留在 `models/musetalk/s3fd-619a316812/` 子目录中。容器启动时会把只读权重挂载点映射到运行数据目录的 `models/`，让上游预处理器使用同一套模型文件，并自动把 S3FD 权重链接到其检测器要求的位置。

部署环境需 Linux、Python 3.10 或 3.11、NVIDIA CUDA GPU、ffmpeg。建议至少 8 GB 显存；6 GB 显存机器需要低显存量化/批次设置和实测，不能仅凭显卡型号承诺实时帧率。手机只接收缩小后的 JPEG 帧，不在手机本机跑扩散模型。

对于 6 GB 显存的桌面卡，运行时默认把 MuseTalk 批次降到 1，以降低峰值显存占用；帧生成速度也会更慢。可通过 `MIAOBAN_MUSETALK_BATCH_SIZE=1` 明确指定。若仍出现 CUDA out-of-memory，需要更大的显存或其他经验证的低显存推理后端。

## 安装和启动

在项目根目录创建独立环境，避免改变现有 Agent API 的 PyTorch / Transformers 依赖：

```bash
python3.10 -m venv .venv-avatar
. .venv-avatar/bin/activate
python -m pip install --upgrade pip
python -m pip install -r tools/requirements-musetalk-runtime.txt
```

准备模型目录和随机生成的共享令牌后启动：

```bash
export MIAOBAN_AVATAR_RUNTIME_TOKEN='与主 API 完全相同的随机长令牌'
export MIAOBAN_AVATAR_DATA='/srv/miaoban/avatar-runtime'
export MIAOBAN_MUSETALK_MODEL_DIR='/srv/miaoban/models'
export MIAOBAN_OPENAVATARCHAT_SRC='/srv/miaoban/OpenAvatarChat/src'
uvicorn backend.avatar_runtime.main:app --host 127.0.0.1 --port 18080 --workers 1
```

也可以从项目根目录用 NVIDIA Container Toolkit 部署容器（先将权重放入 `/srv/miaoban/musetalk-models`）：

```bash
export MIAOBAN_AVATAR_RUNTIME_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
export MIAOBAN_MUSETALK_MODEL_DIR_HOST=/srv/miaoban/musetalk-models
export MIAOBAN_AVATAR_DATA_HOST=/srv/miaoban/avatar-runtime
docker compose -f backend/avatar_runtime/compose.yaml up -d --build
```

将相同的令牌配置到主 API 服务；若 GPU 边车与主 API 在同一台主机，主 API 的运行时地址使用 `http://127.0.0.1:18080`。如分开主机，应通过受保护的 HTTPS 内网地址连接，不能直接暴露推理端口。

模型权重和身份预处理数据仅保存在服务端。API 进程配置：

```text
MIAOBAN_AVATAR_RUNTIME_URL=https://数字人服务内网域名
MIAOBAN_AVATAR_RUNTIME_TOKEN=同一随机长令牌
```

运行时在 `/healthz` 需要共享令牌，只有 CUDA 和所有必要权重齐备才返回 `ready: true`。公网部署应由 TLS 反向代理保护，只允许喵伴 API 服务器访问本运行时；不要公开转发权重目录或本服务端口。模型处理和视频均留在服务器，不写入客户端日志。

## 接口

- `GET /healthz`：报告运行设备和权重状态。
- `POST /v1/avatars/{profile_id}/prepare`：预处理视频、提取面部区域并缓存身份特征。
- `GET /v1/avatars/{profile_id}/status`：返回 `processing`、`ready` 或 `failed`。
- `POST /v1/avatars/{profile_id}/animate`：上传档案视频与同一轮合成 WAV，返回按时间顺序排列的 NDJSON JPEG 帧。主 API 封装为 `MAV1 + uint64 帧序号 + JPEG` 通话 WebSocket 消息。

上传视频和克隆声音前，手机端会要求用户确认已取得人物授权。用户删除档案时，主 API 会删除其视频、封面和克隆音色；部署时也需定期清理运行时 `/sources` 和 `/prepared` 中对应的缓存数据。

## 当前验收顺序

1. 装齐权重后确认 `/healthz` 为 `ready: true`。
2. 上传一个通过上述条件的正面视频，等档案状态变成“视频数字人已就绪”。
3. 用克隆音色或预设音色通话，确认语音播放期间连续帧中的嘴部跟随语音变化。
4. 打断、挂断、再次通话，确认旧帧不会继续播放；Android 设备测试 Redmi K60，并补测较弱 GPU 网络/设备组合。
5. 最后再构建 APK。APK 本身不包含模型权重，也不需要用户手机安装 CUDA。
