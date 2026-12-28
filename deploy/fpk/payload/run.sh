#!/bin/bash
# target/run.sh — 包内服务编排：旧知识中枢（旧 UI + 旧 API）+ 新智能体 + 混合网关。
#
# 为什么由一个启动器管理四个进程：完整产品不是单个旧 Flask 服务，也不是单个新智能体。
# 访问入口 8765 由混合网关提供；旧站内部 8770、旧 API 8766、新智能体 8771。
# 旧 IM 通道（Node 桥）已由新智能体的 LangBot 渠道接管，不再启动，避免两套渠道同时在线。
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
ACTIVE="${TRIM_APPDEST:-$(cd "$ROOT/.." && pwd)}"
VAR="${TRIM_PKGVAR:-$ACTIVE/var}"
ETC="${TRIM_PKGETC:-$ACTIVE/etc}"
ENVFILE="${KB_ENV_FILE:-$ETC/kb-agent.env}"
LOGDIR="$VAR/logs"
APPPID="$VAR/app.pid"
APIPID="$VAR/api.pid"
AGENTPID="$VAR/agent.pid"
GWPID="$VAR/gateway.pid"
SOCK="$ROOT/run/kb.sock"
mkdir -p "$LOGDIR" "$ROOT/run"

if [ -f "$ENVFILE" ]; then
    set -a
    # shellcheck disable=SC1090
    . "$ENVFILE"
    set +a
else
    echo "[run] 缺少配置文件 ${ENVFILE}" >&2
    exit 1
fi

HTTP_PORT="${KB_HTTP_PORT:-8765}"
OLD_PORT="${RAG_PORT:-8770}"
API_PORT="${RAG_API_PORT:-8766}"
AGENT_PORT="${KB_AGENT_PORT:-8771}"
PY_OLD="${KB_OLD_PY:-${VAR}/venv/bin/python}"
AGENT_PY="${KB_AGENT_PY:-${VAR}/agent-venv/bin/python}"
AGENT_ROOT="$ROOT/kb-next"
GATEWAY="$AGENT_ROOT/gateway/kb_gateway.py"
PREFIX="${KB_GATEWAY_PREFIX:-/app/kb-agent}"

# 旧站/新智能体必须共用同一个数据根和模型路径；旧配置的 RAG_* 作兜底。
export KB_ROOT="${KB_ROOT:-$ROOT}"
export KB_DATA_DIR="${KB_DATA_DIR:-${RAG_DATA_DIR:-$ROOT/data}}"
export KB_SOURCES_DIR="${KB_SOURCES_DIR:-${RAG_SOURCES_DIR:-$ROOT/sources}}"
mkdir -p "${RAG_SOURCES_DIR:-$KB_SOURCES_DIR}/workdocs" 2>/dev/null || true
export KB_LOG_DIR="${KB_LOG_DIR:-${RAG_LOG_DIR:-$ROOT/logs}}"
export KB_AGENT_HOME="${KB_AGENT_HOME:-$KB_DATA_DIR/agent}"
export LANGBOT_DATA_ROOT="${LANGBOT_DATA_ROOT:-$KB_DATA_DIR/product}"
export KB_AGENT_IM_INBOX="${KB_AGENT_IM_INBOX:-$KB_DATA_DIR/product/im_inbox}"
export KB_MODEL_PATH="${KB_MODEL_PATH:-${RAG_MODEL_PATH:-$ROOT/models/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master}}"
export KB_ONNX_MODEL="${KB_ONNX_MODEL:-${RAG_ONNX_MODEL:-$ROOT/models/onnx/bge-small-zh-v1.5.onnx}}"
export KB_PROFILE="${KB_PROFILE:-prod}"
export KB_API_URL="http://127.0.0.1:${API_PORT}"
export KB_GATEWAY_SOCKET="$SOCK"
export KB_GATEWAY_PREFIX="$PREFIX"
export KB_ROOT="$ROOT"
# 包用户的 /home/<user> 在部分 fnOS 安装方式下不存在，运行期缓存统一放数据目录
export HOME="${VAR}/home"
export XDG_CACHE_HOME="${VAR}/cache"
export PIP_CACHE_DIR="${VAR}/cache/pip"
export UV_CACHE_DIR="${VAR}/cache/uv"
mkdir -p "$HOME" "$XDG_CACHE_HOME" "$PIP_CACHE_DIR" "$UV_CACHE_DIR" 2>/dev/null || true
export HF_HUB_OFFLINE=1
export PYTHONUNBUFFERED=1
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy
export no_proxy='*' NO_PROXY='*'

healthy_url() {
    curl -fsS --max-time 3 --noproxy '*' "$1" 2>/dev/null | grep -q '"status"[[:space:]]*:[[:space:]]*"ok"'
}
old_healthy()   { healthy_url "http://127.0.0.1:${OLD_PORT}/health"; }
api_healthy()   { healthy_url "http://127.0.0.1:${API_PORT}/health"; }
agent_healthy() {
    curl -fsS --max-time 3 --noproxy '*' "http://127.0.0.1:${AGENT_PORT}/healthz" 2>/dev/null \
        | grep -q '"code"[[:space:]]*:[[:space:]]*0'
}
gateway_healthy() { healthy_url "http://127.0.0.1:${HTTP_PORT}/health"; }

pid_alive() {
    local p="${1:-}"
    [ -n "$p" ] && kill -0 "$p" 2>/dev/null
}
read_pid() { [ -f "${1:-}" ] && head -1 "$1" 2>/dev/null | tr -d '[:space:]'; }
stop_pidfile() {
    local file="$1" name="$2" p i
    p="$(read_pid "$file")"
    if pid_alive "$p"; then
        echo "[run] 停止 ${name} pid=${p}"
        kill "$p" 2>/dev/null || true
        for i in $(seq 1 15); do
            pid_alive "$p" || break
            sleep 1
        done
        if pid_alive "$p"; then
            kill -9 "$p" 2>/dev/null || true
        fi
    fi
    rm -f "$file"
}

start_api() {
    if api_healthy; then
        echo "[run] 旧 API 已在 :${API_PORT} 运行"
        return 0
    fi
    if ! [ -x "$PY_OLD" ]; then
        echo "[run] 缺少旧站运行环境 ${PY_OLD}" >&2
        return 1
    fi
    stop_pidfile "$APIPID" "旧 API"
    (
        cd "$ROOT" || exit 1
        export RAG_HOST=127.0.0.1 RAG_PORT="$OLD_PORT" RAG_API_PORT="$API_PORT"
        nohup "$PY_OLD" api_server.py >> "$LOGDIR/api.log" 2>&1 < /dev/null &
        echo $! > "$APIPID"
    )
    local i
    for i in $(seq 1 180); do
        sleep 1
        api_healthy && { echo "[run] 旧 API 就绪 :${API_PORT}"; return 0; }
        pid_alive "$(read_pid "$APIPID")" || break
    done
    echo "[run] 旧 API 启动失败，末尾日志：" >&2
    tail -n 30 "$LOGDIR/api.log" >&2 2>/dev/null || true
    return 1
}

start_app() {
    if old_healthy; then
        echo "[run] 旧知识中枢已在 :${OLD_PORT} 运行"
        return 0
    fi
    if ! [ -x "$PY_OLD" ]; then
        echo "[run] 缺少旧站运行环境 ${PY_OLD}" >&2
        return 1
    fi
    stop_pidfile "$APPPID" "旧知识中枢"
    (
        cd "$ROOT" || exit 1
        export RAG_HOST=127.0.0.1 RAG_PORT="$OLD_PORT" RAG_API_PORT="$API_PORT"
        export KB_API_URL="http://127.0.0.1:${API_PORT}"
        nohup "$PY_OLD" app.py >> "$LOGDIR/app.log" 2>&1 < /dev/null &
        echo $! > "$APPPID"
    )
    local i
    for i in $(seq 1 240); do
        sleep 1
        old_healthy && { echo "[run] 旧知识中枢就绪 :${OLD_PORT}"; return 0; }
        pid_alive "$(read_pid "$APPPID")" || break
    done
    echo "[run] 旧知识中枢启动失败，末尾日志：" >&2
    tail -n 30 "$LOGDIR/app.log" >&2 2>/dev/null || true
    return 1
}

start_agent() {
    if agent_healthy; then
        echo "[run] 新智能体已在 :${AGENT_PORT} 运行"
        return 0
    fi
    if ! [ -x "$AGENT_PY" ]; then
        echo "[run] 缺少新智能体运行环境 ${AGENT_PY}" >&2
        echo "[run] 请重新安装完整包，或检查安装日志中“新智能体依赖”一步" >&2
        return 1
    fi
    if [ ! -f "$GATEWAY" ]; then
        echo "[run] 缺少新智能体代码 ${GATEWAY}" >&2
        return 1
    fi
    stop_pidfile "$AGENTPID" "新智能体"
    (
        cd "$AGENT_ROOT" || exit 1
        export PYTHONPATH="$AGENT_ROOT/src:$AGENT_ROOT/sdk/src:$ROOT${PYTHONPATH:+:$PYTHONPATH}"
        export PRODUCT_HOST=127.0.0.1 PRODUCT_PORT="$AGENT_PORT"
        export KB_PROFILE=prod
        export PLUGIN__ENABLE="${PLUGIN__ENABLE:-true}"
        export SYSTEM__ENABLE_ACCESS_CONTROL="${SYSTEM__ENABLE_ACCESS_CONTROL:-false}"
        export BOX__ENABLED="${BOX__ENABLED:-false}"
        nohup "$AGENT_PY" main.py --host 127.0.0.1 --port "$AGENT_PORT" --profile prod \
            >> "$LOGDIR/agent.log" 2>&1 < /dev/null &
        echo $! > "$AGENTPID"
    )
    local i
    for i in $(seq 1 240); do
        sleep 1
        agent_healthy && { echo "[run] 新智能体就绪 :${AGENT_PORT}"; return 0; }
        pid_alive "$(read_pid "$AGENTPID")" || break
    done
    echo "[run] 新智能体启动失败，末尾日志：" >&2
    tail -n 40 "$LOGDIR/agent.log" >&2 2>/dev/null || true
    return 1
}

start_gateway() {
    if gateway_healthy && [ -S "$SOCK" ]; then
        echo "[run] 混合网关已在 :${HTTP_PORT} 运行"
        return 0
    fi
    if ! [ -x "$AGENT_PY" ] || [ ! -f "$GATEWAY" ]; then
        echo "[run] 缺少混合网关运行环境或代码" >&2
        return 1
    fi
    # 0.0.110 及更早版本的 kb_gateway 只代理旧 Flask，不是这里的混合网关；不能误认成已启动。
    local oldpid; oldpid="$(read_pid "$GWPID")"
    if pid_alive "$oldpid" && ! tr '\0' ' ' < "/proc/${oldpid}/cmdline" 2>/dev/null | grep -q 'kb-next/gateway/kb_gateway.py'; then
        stop_pidfile "$GWPID" "旧网关"
    fi
    stop_pidfile "$GWPID" "混合网关"
    rm -f "$SOCK"
    (
        cd "$AGENT_ROOT" || exit 1
        export PRODUCT_PORT="$AGENT_PORT" KB_LEGACY_PORT="$OLD_PORT"
        export KB_GATEWAY_SOCKET="$SOCK" KB_GATEWAY_PREFIX="$PREFIX"
        export KB_GATEWAY_TCP_HOST="${KB_GATEWAY_TCP_HOST:-0.0.0.0}"
        export KB_GATEWAY_TCP_PORT="$HTTP_PORT"
        nohup "$AGENT_PY" "$GATEWAY" "$SOCK" --prefix="$PREFIX" \
            >> "$LOGDIR/gateway.log" 2>&1 < /dev/null &
        echo $! > "$GWPID"
    )
    local i
    for i in $(seq 1 60); do
        sleep 1
        if [ -S "$SOCK" ] && gateway_healthy; then
            echo "[run] 混合网关就绪 :${HTTP_PORT}（socket:${SOCK}）"
            return 0
        fi
        pid_alive "$(read_pid "$GWPID")" || break
    done
    echo "[run] 混合网关启动失败，末尾日志：" >&2
    tail -n 40 "$LOGDIR/gateway.log" >&2 2>/dev/null || true
    return 1
}

stop_all() {
    # 先停网关，再停新智能体、旧应用、旧 API。
    stop_pidfile "$GWPID" "混合网关"
    stop_pidfile "$AGENTPID" "新智能体"
    stop_pidfile "$APPPID" "旧知识中枢"
    stop_pidfile "$APIPID" "旧 API"
    rm -f "$SOCK"
}

status_all() {
    local rc=0
    if old_healthy; then echo "[run] 旧知识中枢 :${OLD_PORT} 正常"; else echo "[run] 旧知识中枢 :${OLD_PORT} 未就绪"; rc=1; fi
    if api_healthy; then echo "[run] 旧 API :${API_PORT} 正常"; else echo "[run] 旧 API :${API_PORT} 未就绪"; rc=1; fi
    if agent_healthy; then echo "[run] 新智能体 :${AGENT_PORT} 正常"; else echo "[run] 新智能体 :${AGENT_PORT} 未就绪"; rc=1; fi
    if gateway_healthy && [ -S "$SOCK" ]; then
        echo "[run] 混合网关 :${HTTP_PORT} 正常"
    else
        echo "[run] 混合网关 :${HTTP_PORT} 未就绪"
        rc=1
    fi
    return $rc
}

case "${1:-}" in
  start)
    start_api && start_app && start_agent && start_gateway
    exit $?
    ;;
  stop)
    stop_all
    ;;
  restart)
    stop_all
    sleep 1
    start_api && start_app && start_agent && start_gateway
    exit $?
    ;;
  status)
    status_all
    ;;
  logs)
    case "${2:-app}" in
      agent) tail -n "${3:-80}" "$LOGDIR/agent.log" ;;
      gateway) tail -n "${3:-80}" "$LOGDIR/gateway.log" ;;
      api) tail -n "${3:-80}" "$LOGDIR/api.log" ;;
      app) tail -n "${3:-80}" "$LOGDIR/app.log" ;;
      *)
        if [ -n "${2:-}" ] && [ "${2:-}" -eq "${2:-}" ] 2>/dev/null; then
          tail -n "$2" "$LOGDIR/app.log"
        else
          echo "用法: $0 logs [app|api|agent|gateway] [行数]" >&2
          exit 1
        fi
        ;;
    esac
    ;;
  *)
    echo "用法: $0 {start|stop|restart|status|logs [app|api|agent|gateway] [行数]}" >&2
    exit 1
    ;;
esac
