# 喵伴主后端（云端 CPU 版）
# 仅承载对话 / ASR / TTS / 声音克隆，不含 GPU 数字人推理（18080 单独部署）。
# 数字人边车未配置时，后端照常提供对话能力，只是不出数字人画面。
FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# 系统依赖：ffmpeg 供 faster-whisper / PyAV 解码音频；libsndfile1 供音频 IO。
RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg libsndfile1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先装 CPU 版 torch：避免默认 pip 在 Linux 拉取带 CUDA 的超大 wheel。
# faster-whisper 的本地 ASR 只需 CPU 推理，无需显卡。
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

# 再装服务端依赖（requirements 中的 torch 约束已被上方满足，pip 会跳过重复安装）
COPY requirements-server.txt /app/requirements-server.txt
RUN pip install --no-cache-dir -r /app/requirements-server.txt

# 拷贝后端代码。.dockerignore 已排除 .env / storage / 大模型 / GPU 侧 third_party，镜像保持精简。
COPY . /app

EXPOSE 8000

# run_server.py 会自行加载同目录 .env（若由 compose env_file 注入环境变量则不依赖文件），
# 并以 host=0.0.0.0、port=8000 启动 uvicorn。
CMD ["python", "run_server.py"]
