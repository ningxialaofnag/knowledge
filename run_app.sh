#!/bin/bash
# 启动/重启主服务(app.py, 默认8765), 带健康检查与端口占用处理
set -u
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1
export HF_HUB_OFFLINE=1
# 双栈监听: '::' 在 bindv6only=0 的 Linux 上同时接受 IPv4 与 IPv6。
# 本机有公网 IPv6 且防火墙关闭, 这样远程可直接 IPv6 访问, 不需要端口映射。
export RAG_HOST="${RAG_HOST:-::}"
export OMP_NUM_THREADS=8
export PYTHONUNBUFFERED=1
# 服务进程必须直连外网/本机: 若从带 HTTP_PROXY 的 shell 启动,
# LLM 与本地端口都会走代理隧道, 表现为"模型返回空""本机 502"。
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy
export no_proxy='*' NO_PROXY='*'


# 端口从 env.sh 取（它读入 .env）；子进程的 config.py 也只认导出的环境变量，
# 所以这里必须 source 而不是只赋值，否则 app.py 仍会起在 8765。
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/env.sh" 2>/dev/null || true
export RAG_PORT="${RAG_PORT:-8765}"
PORT="${RAG_PORT}"
PIDFILE="logs/app.pid"
mkdir -p logs

# 同一时间只允许一个启动流程
exec 5>logs/.run_app.lock
if ! flock -w 60 5; then
  echo "[run_app] another start is in progress"
  exit 0
fi

healthy() {
  curl -fsS --max-time 5 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q '"status"[[:space:]]*:[[:space:]]*"ok"'
}

if healthy; then
  echo "[run_app] already healthy on :${PORT}"
  exit 0
fi

# 冷启动可能持续 1-3 分钟(BM25 5 万块预热 + lancedb 打开), 期间进程活着但还没监听。
# 旧逻辑把它当"挂了"直接 kill 重启, 与每 2 分钟一次的 health_guard 叠加后
# 形成"永远起不来"的崩溃循环。这里给启动中的实例一个宽限期。
if [ -f "$PIDFILE" ]; then
  OLD=$(cat "$PIDFILE" 2>/dev/null || true)
  if [ -n "${OLD:-}" ] && ps -p "$OLD" >/dev/null 2>&1; then
    AGE=$(( $(date +%s) - $(stat -c %Y "$PIDFILE" 2>/dev/null || echo 0) ))
    if [ "$AGE" -lt 600 ]; then
      echo "[run_app] pid=${OLD} 正在启动中(已 ${AGE}s), 等待而不是重启"
      for _ in $(seq 1 240); do
        sleep 1
        if healthy; then
          echo "[run_app] 启动完成 pid=${OLD}"
          exit 0
        fi
        ps -p "$OLD" >/dev/null 2>&1 || break
      done
      echo "[run_app] pid=${OLD} 启动超时或已退出, 转入重启流程"
    fi
  fi
fi

# 停止旧的 app.py
if [ -f "$PIDFILE" ]; then
  OLD=$(cat "$PIDFILE" 2>/dev/null || true)
  if [ -n "${OLD:-}" ] && ps -p "$OLD" >/dev/null 2>&1; then
    kill "$OLD" 2>/dev/null || true
    sleep 2
    ps -p "$OLD" >/dev/null 2>&1 && kill -9 "$OLD" 2>/dev/null || true
  fi
  rm -f "$PIDFILE"
fi
kb_kill_local app.py >/dev/null 2>&1 || true   # 只杀本目录那份，别误伤同机的另一份
sleep 1

# 处理端口占用: 只清理本项目遗留的服务进程
if command -v fuser >/dev/null 2>&1; then
  for p in $(fuser "${PORT}/tcp" 2>/dev/null); do
    args=$(ps -p "$p" -o args= 2>/dev/null || true)
    case "$args" in
      *app.py*|*web_panel.py*|*unified_server.py*)
        echo "[run_app] kill legacy :${PORT} pid=${p} (${args})"
        kill "$p" 2>/dev/null || true
        sleep 1
        ps -p "$p" >/dev/null 2>&1 && kill -9 "$p" 2>/dev/null || true
        ;;
      *)
        echo "[run_app] ERROR: port ${PORT} occupied by unrelated process: ${args}" >&2
        exit 1
        ;;
    esac
  done
fi

# 等待端口真正释放
for _ in $(seq 1 20); do
  if ! ss -ltn 2>/dev/null | grep -q ":${PORT} "; then break; fi
  sleep 1
done
if ss -ltn 2>/dev/null | grep -q ":${PORT} "; then
  echo "[run_app] ERROR: port ${PORT} still in use after cleanup" >&2
  exit 1
fi

if [ -f "logs/app.log" ] && [ "$(stat -c%s logs/app.log 2>/dev/null || echo 0)" -gt 10485760 ]; then
  ./venv/bin/python log_rotate.py >/dev/null 2>&1 || true
fi

# 使用 nohup + bash -c: 关闭继承的启动锁 FD5 后 exec, 避免子进程长期持有 flock
nohup bash -c 'exec 5>&-; exec ./venv/bin/python app.py' >> logs/app.log 2>&1 < /dev/null &
NEWPID=$!
echo "$NEWPID" > "$PIDFILE"

for _ in $(seq 1 180); do
  sleep 1
  if healthy; then
    echo "[run_app] started pid=${NEWPID} on :${PORT}"
    exit 0
  fi
  if ! ps -p "$NEWPID" >/dev/null 2>&1; then
    echo "[run_app] process exited unexpectedly" >&2
    tail -n 30 logs/app.log >&2
    exit 1
  fi
done

echo "[run_app] health check timeout" >&2
tail -n 30 logs/app.log >&2
exit 1
