# 知识中枢（rag-stack）镜像
# 只装运行时代码与依赖；data / sources / models 通过 volume 挂载。
FROM python:3.11-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_OFFLINE=1 \
    TOKENIZERS_PARALLELISM=false \
    OMP_NUM_THREADS=4

# libgomp1: onnxruntime / torch 需要；curl: healthcheck
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY deploy/requirements-server.txt /app/requirements-server.txt
# CPU 版 torch 体积比默认 CUDA 版小约 4 倍；若 CPU 源还没有对应版本，
# 构建时用 --build-arg TORCH_INDEX=https://pypi.org/simple 回退。
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
RUN pip install --index-url "$TORCH_INDEX" "torch==2.15.0" \
    && pip install -r /app/requirements-server.txt

COPY . /app
RUN mkdir -p /app/data /app/logs /app/inbox

EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=240s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8765/health | grep -q '"status":"ok"' || exit 1

CMD ["gunicorn", "--bind", "0.0.0.0:8765", "--workers", "1", "--threads", "8", \
     "--timeout", "600", "--graceful-timeout", "30", "--preload", "wsgi:app"]
