#!/bin/bash
# target/run.sh — 包内的服务编排：Flask 主服务（8765）+ Node IM 通道（8767）
#
# 为什么不让应用中心直接起一个进程：办公智能体是"主服务 + 通道服务"两件套，
# 通道挂了主服务还能用，主服务挂了通道要能报错而不是静默。编排放这里，
# 应用中心（cmd/main）只管调 start/stop/status。
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
ACTIVE="${TRIM_APPDEST:-$(cd "$ROOT/.." && pwd)}"
VAR="${TRIM_PKGVAR:-$ACTIVE/var}"
ETC="${TRIM_PKGETC:-$ACTIVE/etc}"
ENVFILE="${KB_ENV_FILE:-$ETC/kb-agent.env}"
LOGDIR="$VAR/logs"
APPPID="$VAR/app.pid"
CHANNELPID="$VAR/channel.pid"
GWPID="$VAR/gateway.pid"
SOCK="$ROOT/run/kb.sock"
mkdir -p "$LOGDIR"

if [ -f "$ENVFILE" ]; then
    set -a
    # shellcheck disable=SC1090
    . "$ENVFILE"
    set +a
else
    echo "[run] 缺少配置文件 ${ENVFILE}" >&2
    exit 1
fi

PORT="${RAG_PORT:-8765}"
PY="${VAR}/venv/bin/python"
[ -x "$PY" ] || PY="python3"
# Node 运行时：优先包内 node，其次应用中心 nodejs_v22（飞牛自带/可装），最后 PATH。
# 发布包默认不内置 Node（Gitee 单文件 100MB 限制），有 nodejs_v22 的机器通道照常可用。
NODE_BIN=""
# /vol* 用通配：数据盘可能是 /vol1 也可能是 /vol2
for c in "${KB_NODE:-}" "$ROOT/node/node" \
         /vol*/@appcenter/nodejs_v22/bin/node \
         /usr/local/apps/@appcenter/nodejs_v22/bin/node; do
    if [ -n "$c" ] && [ -x "$c" ]; then NODE_BIN="$c"; break; fi
done
[ -n "$NODE_BIN" ] || NODE_BIN="$(command -v node 2>/dev/null || true)"
export KB_NODE="$NODE_BIN"
export KB_ROOT="$ROOT"
export HF_HUB_OFFLINE=1
export PYTHONUNBUFFERED=1
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy
export no_proxy='*' NO_PROXY='*'

healthy() {
    curl -fsS --max-time 3 --noproxy '*' "http://127.0.0.1:${PORT}/health" 2>/dev/null \
        | grep -q '"status"'
}

app_pid_alive() {
    local p; p="$(cat "$APPPID" 2>/dev/null || true)"
    [ -n "${p}" ] && ps -p "$p" >/dev/null 2>&1
}

start_app() {
    if healthy; then
        echo "[run] 主服务已在 :${PORT} 运行"
        return 0
    fi
    if app_pid_alive; then
        echo "[run] 检测到启动中的进程 pid=$(cat "$APPPID")，等待健康检查"
    else
        rm -f "$APPPID"
        cd "$ROOT" || exit 1
        nohup "$PY" app.py >> "$LOGDIR/app.log" 2>&1 < /dev/null &
        echo $! > "$APPPID"
        echo "[run] 已启动主服务 pid=$(cat "$APPPID")"
    fi
    local i
    for i in $(seq 1 90); do
        sleep 1
        if healthy; then
            echo "[run] 主服务就绪 http://0.0.0.0:${PORT}/agent"
            return 0
        fi
        if ! app_pid_alive; then
            echo "[run] 主服务启动后退出，末尾日志：" >&2
            tail -n 20 "$LOGDIR/app.log" >&2 2>/dev/null
            return 1
        fi
    done
    echo "[run] 主服务健康检查超时（90s），进程仍在，可稍后重试" >&2
    return 1
}

start_gateway() {
    # 飞牛应用入口 /app/kb-agent/ 由 trim_http_cgi 校验登录态后，按 entry.gateway_socket
    # 转发到这个 unix socket。以前这个桥只在手工部署时单独起，装成应用中心应用后
    # 没人拉起它，入口就一直 404（2026-12-13 真机确认）。主服务不受影响，但入口必须靠它。
    if [ -S "$SOCK" ] && [ -f "$GWPID" ] && kill -0 "$(cat "$GWPID" 2>/dev/null)" 2>/dev/null; then
        echo "[run] 网关桥已在运行"
        return 0
    fi
    mkdir -p "$ROOT/run"
    rm -f "$SOCK"
    nohup "$PY" "$ROOT/kb_gateway.py" "$SOCK" --prefix=/app/kb-agent \
        >> "$LOGDIR/gateway.log" 2>&1 < /dev/null &
    echo $! > "$GWPID"
    local i
    for i in $(seq 1 20); do
        sleep 0.5
        [ -S "$SOCK" ] && { echo "[run] 网关桥就绪 ${SOCK}"; return 0; }
    done
    echo "[run] 网关桥启动超时（应用内入口不可用，网页端口不受影响）" >&2
    return 0
}

stop_gateway() {
    local p; p="$(cat "$GWPID" 2>/dev/null || true)"
    [ -n "$p" ] && kill "$p" 2>/dev/null || true
    rm -f "$GWPID" "$SOCK"
}

start_channel() {
    if [ ! -x "$ROOT/channels/channel.sh" ]; then
        echo "[run] 未打包通道服务，跳过"
        return 0
    fi
    "$ROOT/channels/channel.sh" start >> "$LOGDIR/channel.out" 2>&1 || {
        echo "[run] 通道服务启动失败（主服务不受影响），日志：$LOGDIR/channel.out" >&2
        return 0
    }
    echo "[run] 通道服务已启动"
    return 0
}

stop_all() {
    stop_gateway
    if [ -x "$ROOT/channels/channel.sh" ]; then
        "$ROOT/channels/channel.sh" stop >/dev/null 2>&1 || true
    fi
    local p
    p="$(cat "$APPPID" 2>/dev/null || true)"
    if [ -n "${p}" ] && ps -p "$p" >/dev/null 2>&1; then
        kill "$p" 2>/dev/null || true
        local i
        for i in $(seq 1 15); do
            sleep 1
            ps -p "$p" >/dev/null 2>&1 || break
        done
        ps -p "$p" >/dev/null 2>&1 && kill -9 "$p" 2>/dev/null || true
        echo "[run] 已停止主服务 pid=${p}"
    fi
    rm -f "$APPPID"
}

status_all() {
    local rc=0
    if healthy; then
        echo "[run] 主服务 :${PORT} 正常"
    else
        echo "[run] 主服务 :${PORT} 未就绪"
        rc=1
    fi
    if [ -f "$ROOT/channels/channel.sh" ]; then
        local hp="${RAG_CHANNEL_HEALTH_PORT:-8767}"
        if curl -fsS --max-time 2 --noproxy '*' "http://127.0.0.1:${hp}/health" >/dev/null 2>&1; then
            echo "[run] 通道服务 :${hp} 正常"
        else
            echo "[run] 通道服务 :${hp} 未运行（不影响网页对话）"
        fi
    fi
    return $rc
}

case "${1:-}" in
  start)   start_app && start_gateway && start_channel ;;
  stop)    stop_all ;;
  restart) stop_all; sleep 1; start_app && start_gateway && start_channel ;;
  status)  status_all ;;
  logs)    tail -n "${2:-50}" "$LOGDIR/app.log" ;;
  *) echo "用法: $0 {start|stop|restart|status|logs [行数]}" >&2; exit 1 ;;
esac
