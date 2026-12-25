# 喵伴多模态智能助理后端（标准生产 CPU 镜像）
# 构建：docker compose build
# 启动：docker compose up -d
FROM python:3.12-slim

# 构建参数：默认使用清华源加速国内构建，可通过 --build-arg 覆盖
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_INDEX_URL=${PIP_INDEX_URL} \
    MIAOBAN_BIND_PORT=8000

# 1. 系统层依赖（变动频率最低，放在最前面最大化利用 Docker 层缓存）
#    ffmpeg / libsndfile1 供音频编解码与 faster-whisper 使用
RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg libsndfile1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 2. 依赖层（仅当 requirements-server.txt 改动时才重新安装，平时秒命中缓存）
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

COPY requirements-server.txt /app/requirements-server.txt
RUN pip install --no-cache-dir -r /app/requirements-server.txt

# 3. 业务代码层（变动最频繁，放最后；敏感文件与大模型已由 .dockerignore 排除）
COPY . /app

# 4. 安全最佳实践：创建非 root 运行用户，并授权数据持久化目录
RUN useradd --create-home --shell /bin/bash miaoban \
    && mkdir -p /app/storage \
    && chown -R miaoban:miaoban /app

USER miaoban

# HTTP API (8000/tcp) + 局域网自动发现应答 (18888/udp)
EXPOSE 8000/tcp 18888/udp

CMD ["python", "run.py"]
