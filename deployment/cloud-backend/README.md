# 喵伴主后端 · 云端部署手册（CPU 版）

> 范围：**只部署主后端 8000**（对话 / ASR / TTS / 声音克隆）。
> 数字人 GPU 推理（18080，MuseTalk）**本次不上云**——详见文末「数字人画面怎么办」。
> 形态：Docker Compose，CPU 云服务器即可，无需显卡。

---

## 1. 服务器前提

- 操作系统：Ubuntu 22.04+（其他 Linux 亦可，命令略不同）
- 已安装 **Docker 24+** 与 **docker compose** 插件
- 一个域名 + 已签发的 **HTTPS 证书**（声音复刻必须公网 https）
- 安全组 / 防火墙开放：**443**（对外）、**80**（跳转，可选）、**8000**（若不走 nginx 直连调试）
- 本机出站能访问你配置的模型网关（QNAI / 百炼等）

## 2. 目录布局

部署包分散在两处，保持如下相对结构后拷贝到服务器：

```
backend/                         ← 整目录拷到服务器 /opt/miaoban/backend
├── Dockerfile                   （已生成，CPU 版）
├── .dockerignore                （已生成）
├── docker-compose.yml           （已生成）
├── deploy.sh                    （已生成）
├── requirements-server.txt
├── miaoban/  run_server.py  ...
└── .env                         ← 由你从模板复制后填写

deployment/cloud-backend/        ← 辅助说明与配置模板
├── .env.cloud.example           ← 复制为 backend/.env 并填值
├── nginx-miaoban.conf           ← 反代配置示例
└── README.md                    ← 本文
```

## 3. 部署步骤

```bash
# 1) 上传 backend/ 到服务器
scp -r backend/ user@<服务器IP>:/opt/miaoban/backend

# 2) 准备 .env（在服务器上）
cd /opt/miaoban/backend
cp ../deployment/cloud-backend/.env.cloud.example .env
vim .env          # 填写 MIAOBAN_APP_TOKEN、MIAOBAN_PUBLIC_API_ORIGIN 及各家 API KEY

# 3) 一键构建并启动
bash deploy.sh
# 等价手动命令： docker compose up -d --build

# 4) 健康检查
curl -fsS http://127.0.0.1:8000/api/v1/health
# 期望返回 {"status":"ok", ...}
```

> ⚠️ 首次构建会联网拉取 `python:3.11-slim` 与 pip 依赖（含 CPU 版 torch，约数百 MB），
> 需要服务器能访问 Docker Hub 与 PyPI；构建耗时数分钟属正常。

## 4. 通过 nginx 暴露到公网（推荐）

把 `nginx-miaoban.conf` 拷到服务器，改 `server_name` 与证书路径后启用：

```bash
sudo cp deployment/cloud-backend/nginx-miaoban.conf /etc/nginx/conf.d/miaoban.conf
sudo nginx -t && sudo systemctl reload nginx
```

之后手机访问 `https://你的域名/api/v1/...`。

## 5. 手机 App 怎么连云端

当前手机 APK 里烧录的是**本地局域网地址**（如 `192.168.153.245:8000`）。
上云后需重新打包，把公网地址烧进去：

- `MIAOBAN_API_URL=https://你的域名`（公网 HTTPS 根地址，不含 /api/v1）
- `MIAOBAN_LOCAL_FALLBACK_URL` 可留空或指向本地（用于同局域网走内网加速）

重新构建 APK 用 `miaoban_app/tool/dev.ps1 -Action build -AvatarConfigPath ...`，
并通过 `--dart-define=MIAOBAN_API_URL=https://...` 传入。具体见 `miaoban_app` 工程说明。

> 调试期也可暂时让手机直接连 `http://<公网IP>:8000`（需开放 8000 且无证书），
> 但声音复刻等依赖 `MIAOBAN_PUBLIC_API_ORIGIN` 的功能会不可用。

## 6. 数字人画面怎么办（本次不上云）

主后端只负责对话，数字人口型由独立 GPU 服务（18080）生成。本次选择不上云，因此：

- **手机在外网对话**：正常可用（ASR→LLM→TTS），但没有数字人画面（卡片不会显示「就绪」）。
- **想保留数字人画面**：有两种后续路线——
  1. **本地电脑继续跑 18080**：把本地电脑的 18080 经内网穿透（frp / ngrok / cloudflared）
     暴露到公网，再把公网地址填入云端 `MIAOBAN_AVATAR_RUNTIME_URL` + `MIAOBAN_AVATAR_RUNTIME_TOKEN`。
     主后端（云端）会回连该地址拉口型帧。
  2. **云端单独部署 GPU 数字人**：另购带显卡的云服务器，用
     `backend/avatar_runtime/Dockerfile`（已存在的 nvidia/cuda 镜像）部署 18080，
     再在云端主后端 `.env` 填入该 GPU 服务的地址与令牌。

两种路线都**不需要改主后端代码**，只需配 `.env`。

## 7. 数据与账号

云端是全新环境，`storage/` 初始为空，需重新在 App 里建立陪伴人物（上传视频 / 声音样本）。
旧手机上的本地缓存人物不会自动同步到云端。

## 8. 常用运维

```bash
docker compose ps                 # 状态
docker compose logs -f miaoban    # 日志
docker compose restart miaoban    # 重启
docker compose down               # 停止（数据卷保留）
```

## 9. 故障排查

| 现象 | 可能原因 | 处理 |
|------|----------|------|
| 构建卡在拉 torch / 镜像巨大 | 装成 CUDA 版 torch | 确认 Dockerfile 先装 `--index-url https://download.pytorch.org/whl/cpu` |
| 启动后 `/health` 返回 500 | `.env` 中模型网关 KEY 无效 | 检查 QNAI_API_KEY / DASHSCOPE_API_KEY |
| 手机连不上 | 防火墙未开 8000/443 | 安全组放行；nginx 配置后走 443 |
| 声音复刻失败 | `MIAOBAN_PUBLIC_API_ORIGIN` 未填或不是 https | 填公网 https 根地址 |
| 能对话但无数字人 | 本次未上云 18080（预期行为） | 见第 6 节 |
