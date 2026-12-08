#!/bin/bash
# 服务启动/自愈入口: API(RAG_API_PORT, 默认8766) + 主站(RAG_PORT, 默认8765)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 1
# 端口/路径一律从 env.sh 取（它会读入 .env）。以前这里写死 8765/8766，
# install.sh --port 换端口后重启就再也起不来了，见 env.sh 顶部说明。
. "$HERE/env.sh" 2>/dev/null || true
export HF_HUB_OFFLINE=1
export OMP_NUM_THREADS=8
export PYTHONUNBUFFERED=1
mkdir -p logs

# 避免定时任务并发执行
exec 6>logs/.start.lock
if ! flock -n 6; then
  exit 0
fi

# 先轮转日志, 避免单文件无限增长
./venv/bin/python log_rotate.py >/dev/null 2>&1 || true

# API服务 - 模型常驻
if ! curl -fsS --max-time 5 "${KB_API_URL}/health" >/dev/null 2>&1; then
  kb_kill_local api_server.py >/dev/null 2>&1 || true
  sleep 2
  setsid bash -c 'exec 6>&-; exec ./venv/bin/python api_server.py' >> logs/api.log 2>&1 < /dev/null &
  # 以前死等 12 秒：比本机慢的机器上 API 还在加载就被判「起不来」，
  # 日志里留下一句误导人的 failed（2026-12-05 预演实测）。改成轮询，最多 90 秒。
  for _ in $(seq 1 45); do
    sleep 2
    curl -fsS --max-time 5 "${KB_API_URL}/health" >/dev/null 2>&1 && break
  done
  if curl -fsS --max-time 5 "${KB_API_URL}/health" >/dev/null 2>&1; then
    echo "API service started on :${RAG_API_PORT}"
  else
    echo "API service failed to start" >&2
  fi
fi

# Web面板 - 统一由 run_app.sh 启动 app.py(九页面)
if ! curl -fsS --max-time 5 "${KB_WEB_URL}" >/dev/null 2>&1; then
  ./run_app.sh 6>&-
fi

# 飞牛应用入口 /app/trim.knowledgehub 的 unix socket 桥
"$HERE/kb_gateway_start.sh" 6>&- || true
