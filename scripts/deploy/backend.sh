#!/usr/bin/env bash
# 喵伴主后端（云端 CPU 版）一键部署脚本
# 在 backend/ 目录执行： bash ../scripts/deploy/backend.sh
set -euo pipefail
cd "$(dirname "$0")/../../backend"

if [ ! -f .env ]; then
  echo "错误：未找到 backend/.env。"
  echo "请先执行： cp ../deploy/cloud-backend/.env.cloud.example .env  并填写必填项（MIAOBAN_APP_TOKEN、MIAOBAN_PUBLIC_API_ORIGIN 及各家 API KEY）。"
  exit 1
fi

echo "==> 构建并后台启动喵伴主后端"
docker compose up -d --build

echo "==> 等待容器就绪（约 5s）"
sleep 5

echo "==> 容器状态："
docker compose ps

echo "==> 健康检查（本地回环）："
if curl -fsS http://127.0.0.1:8000/api/v1/health; then
  echo ""
  echo "OK：后端已就绪。开放服务器 8000（或经 nginx 443 反代）后即可从手机访问。"
else
  echo "警告：本地 curl 不可达，请改用服务器公网 IP 检查，或查看 'docker compose logs miaoban'。"
fi
