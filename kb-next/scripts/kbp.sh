#!/usr/bin/env bash
# 产品开发核心启停：只允许 dev profile；生产切换在第 19/20 步另行施工。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UV="${UV:-$(command -v uv || true)}"
if [ -z "${UV}" ] && [ -x /vol2/@appdata/trim.knowledgehub/tools/uv-venv/bin/uv ]; then
  UV=/vol2/@appdata/trim.knowledgehub/tools/uv-venv/bin/uv
fi
[ -n "${UV}" ] || { echo "找不到 uv" >&2; exit 1; }

PROFILE="${KB_PROFILE:-dev}"
PORT="${PRODUCT_PORT:-}"
HOST="${PRODUCT_HOST:-127.0.0.1}"
while [ "$#" -gt 0 ]; do
  case "$1" in
    up|down|status) ACTION="$1"; shift ;;
    --port) PORT="$2"; shift 2 ;;
    --host) HOST="$2"; shift 2 ;;
    --profile) PROFILE="$2"; shift 2 ;;
    -h|--help) echo "用法: $0 {up|down|status} [--port N] [--host H] [--profile dev]"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
done
ACTION="${ACTION:-status}"

if [ "${PROFILE}" != "dev" ]; then
  echo "kbp.sh 当前只开放 dev profile；prod 在第 19/20 步才允许，拒绝 profile=${PROFILE}" >&2
  exit 2
fi
[ -n "${PORT}" ] || PORT=18765

DEV_BASE="${KB_DEV_ROOT:-$(cd "${ROOT}/.." && pwd)/kb-next-dev}"
export KB_PROFILE=dev
export PRODUCT_HOST="${HOST}"
export PRODUCT_PORT="${PORT}"
export KB_ROOT="${KB_ROOT:-${DEV_BASE}/kb-root}"
export KB_DATA_DIR="${KB_DATA_DIR:-${KB_ROOT}/data}"
export KB_SOURCES_DIR="${KB_SOURCES_DIR:-${KB_ROOT}/sources}"
export KB_OUTPUT_DIR="${KB_OUTPUT_DIR:-${DEV_BASE}/outputs}"
export LANGBOT_DATA_ROOT="${LANGBOT_DATA_ROOT:-${DEV_BASE}/langbot-data}"
# 开发检索默认复用旧仓库只读向量模型；生产由部署配置明确指定，不在脚本里猜。
OLD_MODELS="${KB_OLD_MODELS:-/vol2/@appdata/trim.knowledgehub/rag-stack/models}"
export KB_MODEL_PATH="${KB_MODEL_PATH:-${OLD_MODELS}/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master}"
export KB_ONNX_MODEL="${KB_ONNX_MODEL:-${OLD_MODELS}/onnx/bge-small-zh-v1.5.onnx}"

PID_FILE="${ROOT}/run/kbp-${PROFILE}.pid"
LOG_FILE="${ROOT}/logs/kbp-${PROFILE}.log"
HEALTH_URL="http://${HOST}:${PORT}/healthz"

healthy() {
  curl -fsS --max-time 2 "${HEALTH_URL}" >/dev/null 2>&1
}

if [ "${ACTION}" = "up" ]; then
  mkdir -p "${ROOT}/run" "${ROOT}/logs"
  if [ -f "${PID_FILE}" ] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
    echo "already running pid=$(cat "${PID_FILE}") ${HEALTH_URL}"
    exit 0
  fi
  rm -f "${PID_FILE}"
  if [ ! -x "${ROOT}/.venv/bin/python" ]; then
    "${UV}" sync --frozen --directory "${ROOT}"
  fi
  nohup "${ROOT}/.venv/bin/python" "${ROOT}/main.py" --host "${HOST}" --port "${PORT}" --profile dev \
    >>"${LOG_FILE}" 2>&1 &
  echo "$!" > "${PID_FILE}"
  # 第 16 步起 main.py 走完整 boot（冷启动可达 15~20s）；等待上限调到 60s。
  for _ in $(seq 1 240); do
    if healthy; then
      echo "up pid=$(cat "${PID_FILE}") ${HEALTH_URL}"
      exit 0
    fi
    sleep 0.25
  done
  echo "启动失败：${HEALTH_URL} 无响应" >&2
  tail -30 "${LOG_FILE}" >&2 || true
  kill "$(cat "${PID_FILE}")" 2>/dev/null || true
  rm -f "${PID_FILE}"
  exit 1
fi

if [ "${ACTION}" = "down" ]; then
  if [ ! -f "${PID_FILE}" ]; then
    echo "not running (no pid file)"
    exit 0
  fi
  PID="$(cat "${PID_FILE}")"
  kill "${PID}" 2>/dev/null || true
  for _ in $(seq 1 40); do
    kill -0 "${PID}" 2>/dev/null || break
    sleep 0.25
  done
  if kill -0 "${PID}" 2>/dev/null; then
    kill -9 "${PID}" 2>/dev/null || true
  fi
  rm -f "${PID_FILE}"
  echo "down pid=${PID}"
  exit 0
fi

if [ "${ACTION}" = "status" ]; then
  if [ ! -f "${PID_FILE}" ] || ! kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
    echo "not running (${HEALTH_URL})"
    exit 1
  fi
  if healthy; then
    echo "running pid=$(cat "${PID_FILE}") ${HEALTH_URL}"
    exit 0
  fi
  echo "process alive but health failed: pid=$(cat "${PID_FILE}") ${HEALTH_URL}" >&2
  exit 1
fi

echo "未知动作: ${ACTION}" >&2
exit 2

