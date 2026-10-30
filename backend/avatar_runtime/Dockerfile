FROM nvidia/cuda:12.1.1-cudnn8-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
      python3.10 python3.10-venv python3-pip ffmpeg libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY tools/requirements-musetalk-runtime.txt /app/requirements-musetalk-runtime.txt
RUN python3.10 -m pip install --upgrade pip \
    && python3.10 -m pip install -r /app/requirements-musetalk-runtime.txt

COPY backend/avatar_runtime /app/backend/avatar_runtime
COPY third_party/openavatarchat-extract/OpenAvatarChat-main/src /app/openavatarchat/src

ENV MIAOBAN_OPENAVATARCHAT_SRC=/app/openavatarchat/src \
    MIAOBAN_AVATAR_DATA=/data \
    MIAOBAN_MUSETALK_MODEL_DIR=/models

EXPOSE 18080
CMD ["python3.10", "-m", "uvicorn", "backend.avatar_runtime.main:app", "--host", "0.0.0.0", "--port", "18080", "--workers", "1"]
