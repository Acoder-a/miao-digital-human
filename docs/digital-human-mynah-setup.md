# 喵伴数字人（Mynah）服务端部署与联调指南

> 数字人已从**端侧 NanoAvatar** 改为**服务端 Mynah**（WebRTC 实时推流）。
> App 作为 WebRTC 客户端连接 Mynah 服务端 `cored`（默认 `http://192.168.135.245:8050`）。
> 服务端负责 ASR→LLM→TTS 语音闭环 + 口型同步视频渲染；App 只负责采集麦克风、播放音视频、呈现字幕与状态。

---

## 0. 现状与边界

- **已交付**：App 侧已全部切到 Mynah（见 `lib/services/mynah_service.dart`、`lib/services/mynah_config.dart`、`lib/features/gallery/mynah_call_page.dart`）。
- **未含（需本机 GPU）**：Mynah 服务端。它是一套带 NVIDIA GPU 推理的实时系统，**APK 本身不会渲染数字人**，必须有一台同局域网、跑着 `cored` 的机器。
- 本地开发机有一张 **RTX 3060（6GB）**，选 **wav2lipLS** 引擎（轻量、低显存、高帧率）；FlashHead 需要 4090 级显卡，本机跑不动。
- 触发路径：陪伴页「我的陪伴人物」里**任意非 `miaoban` 人物** → `拨打电话` → `MynahCallPage`（WebRTC 视频通话）。默认的 `miaoban` 仍走原实时陪伴链路（保留，未删）。

---

## 1. 前置条件（Windows + RTX 3060）

1. **Docker Desktop**（启用 WSL2 后端）。
2. **NVIDIA Container Toolkit** + CDI：`nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml` 后重启 docker。
3. 已克隆的 Mynah 源码：`E:\毕设设计\mynah`（与本项目同目录）。
4. 一个**真实存在的模型目录**（如 `E:\mynah_models`），wav2lipLS 权重会落地到这里。

> 若本机没有 Docker / 显卡，可把 `E:\毕设设计\mynah` 整个拷到一台带 NVIDIA 显卡的 Linux 机器上，按同一套命令部署，只要把 App 的 `defaultEndpoint` 改成那台机器的局域网 IP 即可。

---

## 2. 准备 wav2lipLS 权重（一次性）

在 **WSL / Git Bash** 里执行（路径用 WSL 形式，例如 `/mnt/e/mynah_models`）：

```bash
cd /mnt/e/毕设设计/mynah
export PL_MODELS_DIR=/mnt/e/mynah_models      # 必须先在 .env 里写成 WSL 可见的同款路径
export FACE_SIZE=256
export AVATAR_PORT=9420
export AVATAR_GPU=0                            # 本机只有 1 张卡，容器里映射为 cuda:0
bash deploy/setup/wav2lipls.sh
```

该脚本会下载三样东西（国内走 HF 镜像，断点续传）：

1. wav2lipLS checkpoint —— `256` 版权重公开在 GitHub Release；`384` 版在社区群 / 邮件 `mynah@au56.com` 索取。
2. 默认 baked avatar（`full_imgs/ face_imgs/ coords.pkl`）。
3. HuBERT 特征模型（`facebook/hubert-large-ls960-ft`）。

> 若下载慢/失败，也可手动把 `.pth` 与解包好的 avatar、hubert 目录放到 `PL_MODELS_DIR` 下对应子目录，再跳过下载直接起容器。

---

## 3. 配置 `.env` 并启动

```bash
cd /mnt/e/毕设设计/mynah/deploy/compose
cp .env.example .env
```

编辑 `.env`（关键项）：

| 变量 | 取值 | 说明 |
|---|---|---|
| `AVATAR_GPU` | `0` | 本机单卡，容器里映射 cuda:0 |
| `CORED_HTTP_PORT` | `8050` | App 连接端口 |
| `AVATAR_ADDR` | `127.0.0.1:9420` | **改用 wav2lipLS**（默认是 FlashHead :9421） |
| `PL_MODELS_DIR` | `/mnt/e/mynah_models` | 与第 2 步一致（WSL 路径） |
| `FACE_SIZE` | `256` | 配合 6GB 显存 |
| `TTS_URL` | `http://127.0.0.1:8091` | 默认 EdgeTTS（免费，需联网） |
| `LLM_URL` | `http://127.0.0.1:11434` | 本地 ollama；或填云端 OpenAI 兼容地址 + `LLM_KEY` |
| `VOICE` | `zh-CN-XiaoxiaoNeural` | 中文语音 |

启动（wav2lipLS 配置，**不要**带 FlashHead）：

```bash
AVATAR_ADDR=127.0.0.1:9420 docker compose --profile wav2lipls up -d cored avatar turn
```

- `cored`：信令 + WebRTC 推流（:8050）。
- `avatar`：wav2lipLS 推理（:9420）。
- `turn`：端点检测（:9416）。
- `tts-edge`：默认也会起，提供 EdgeTTS 免费语音。

验证：

```bash
curl http://127.0.0.1:8050/health
# 或浏览器打开 web/user 页面，能说话 + 出画面即成功
```

---

## 4. 防火墙（手机连不上的头号原因）

手机走局域网连 `8050`，需在 Windows 防火墙放行入站 TCP 8050（与之前后端 8000 被拦是同一类问题）：

```powershell
netsh advfirewall firewall add rule name "Mynah Core 8050" dir=in action=allow protocol=TCP localport=8050
```

确认：手机与电脑在**同一 Wi-Fi**；App 里 `defaultEndpoint` 指向电脑局域网 IP（`192.168.135.245:8050`）。

---

## 5. App 侧配置

- 连接地址集中在 `lib/services/mynah_config.dart`：
  - `defaultEndpoint = 'http://192.168.135.245:8050'`
  - `defaultSlug = ''` / `defaultToken = ''` / `defaultMic = true`
- 换机器 / 换端口：改这里（编译期常量）；后续若要做「设备与设置」里的可填入口，用 SharedPreferences 键 `mynah_endpoint` 覆盖。
- 想要**「上传自己的视频 → 自己的口型/动作/表情」**：在 Mynah 服务端的控制面配置一个**带驱动视频的 avatar worker / channel**，并把该 channel 的 `slug` + `token` 填进 `MynahConfig.defaultSlug/defaultToken`（或在未来 UI 入口里填）。App 连接时会自动走 `/channel/offer` 拉取该专属形象。

---

## 6. 排错速查

| 现象 | 原因 / 处理 |
|---|---|
| App 显示「连接失败」 | 服务端没起在 8050 / 防火墙没放行 / 手机与电脑不同 Wi-Fi / `endpoint` IP 错 |
| 有声音没画面 | `avatar` worker 没就绪（看 `docker compose logs avatar`）；或 `AVATAR_ADDR` 仍指向默认 FlashHead |
| RTX 3060 显存爆 | 务必用 wav2lipLS + `FACE_SIZE=256`，不要起 FlashHead |
| 说话没反应 | `ASR` / `LLM` 未就绪；或 `turn` 端点检测把话头掐断（可调 `--turn-grace-ms`） |
| 画面卡顿 | 降 `FACE_SIZE` 到 256、确认走 h264、检查本地网络 |

---

## 7. 一键清单（复述）

1. 装 Docker Desktop + NVIDIA Container Toolkit（CDI）。
2. `wav2lipls.sh` 下权重（设 `PL_MODELS_DIR` / `FACE_SIZE=256` / `AVATAR_GPU=0`）。
3. `cp .env.example .env`，改 `AVATAR_ADDR=127.0.0.1:9420` 等。
4. `AVATAR_ADDR=127.0.0.1:9420 docker compose --profile wav2lipls up -d cored avatar turn`。
5. 防火墙放行 8050；手机同 Wi-Fi；App 拨「我的陪伴人物」里任一人物。
