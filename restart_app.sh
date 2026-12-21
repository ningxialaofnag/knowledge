#!/bin/bash
# 强制重启主服务: 用于内存回收与索引刷新。
# 冷启动已改为读 BM25 磁盘缓存(约 10s), 重启成本很低, 可放心日常执行。
set -u
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1
. ./env.sh 2>/dev/null || true
LOG=logs/restart.log
MAINT="${KB_DATA_DIR:-data}/stability/maintenance.jsonl"
mkdir -p logs "${KB_DATA_DIR:-data}/stability"
ts(){ date '+%Y-%m-%d %H:%M:%S'; }
START=$(date +%s)
REASON="${1:-manual}"

# 与健康守护互斥, 避免同时重启
exec 8>logs/.restart.lock
if ! flock -n 8; then
  echo "$(ts) [SKIP] 另一重启在进行" >> "$LOG"
  exit 0
fi

# ── 重启前自动存档（2026-12-08 版本管理）──────────────────────────────
# 改完代码要生效必然得重启，这里顺带把改动记进 git 历史，等于用业务流程保证「改了就留痕」。
# 三重兜底，绝不影响重启：脚本任何异常都以 0 退出、|| true、提交用 nice/ionice 低优先级。
scripts/kb_snapshot.sh --reason "重启前快照：${REASON}" || true

# ── 重启前静态检查（2026-12-08 事故）──────────────────────────────────
# 现象：pipeline.py 用了 re.sub 却没 import re，语法合法、测试没覆盖，重启后线上
# 用户点「提问」等 24 秒只拿到 "name 're' is not defined"，六步流水线白跑。
# 规矩：代码有问题就**不重启**，让线上继续跑上一版好代码；守护进程触发的重启
# （reason 以 guard 开头）不拦，否则内存回收会被一行拼写错误卡死。
if ./venv/bin/python tools/pycheck.py >> "$LOG" 2>&1; then
  echo "$(ts) [CHECK] 静态检查通过" >> "$LOG"
else
  echo "$(ts) [CHECK] 静态检查未通过，拒绝重启（线上保持旧版本）" >> "$LOG"
  case "$REASON" in
    guard*) echo "$(ts) [CHECK] 守护触发，忽略检查结果继续重启" >> "$LOG" ;;
    *) echo "静态检查未通过，已拒绝重启。详情见 $LOG（末尾 [pycheck] 段）" >&2; exit 1 ;;
  esac
fi
echo "$(ts) [GIT] 重启前快照已尝试（原因=${REASON}）" >> "$LOG"

# 维护窗口：写进 data/stability/maintenance.jsonl，供 stability.py 归因。
# 没有这条记录，14 天台账只能看到「进程号变了」，分不清是升级还是崩溃
# （2026-12-05 的 7 次开发期重启只有 restart.log，新报表靠它才没被标成「无记录」）。
record_window() {   # $1=1 成功 / 0 失败
  ./venv/bin/python - "$1" "$REASON" "$START" "$(date +%s)" "${P:-}" >> "$MAINT" 8>&- <<'PYEOF' || true
import json
import sys
ok, reason, start, end, pid = sys.argv[1:6]
print(json.dumps({'start': int(start), 'end': int(end), 'reason': reason,
                  'ok': ok == '1',
                  'pid': int(pid) if pid.isdigit() else None},
                 ensure_ascii=False))
PYEOF
}

# ── systemd 托管优先 ────────────────────────────────────────────────
# 2026-12-07 06:00 的 daily-cron 重启走了下面的 run_app.sh（nohup 起孤儿进程），
# systemd 那边主进程被杀后每 5 秒重拉一次、全部报 "Address already in use"，
# NRestarts 累计到 615；真正占着 8765 的是一个 ppid=1、不受管理的孤儿。
# 只要 unit 存在，就必须交回 systemctl，否则每次定时重启都会复现。
# 当前生产：旧站由 kb-app-legacy 托管（端口 8770），新智能体由 kb-next 托管（8765）。
# 旧脚本只认 kb-app，会回退到「杀 8765 + run_app.sh」——那会误杀新智能体核心。
# 优先重启 kb-app-legacy；没有该单元的老安装才回退 kb-app。
SVC=""
HEALTH_URL=""
if systemctl list-unit-files kb-app-legacy.service 2>/dev/null | grep -q '^kb-app-legacy\.service'; then
  SVC="kb-app-legacy"
  HEALTH_URL="${KB_LEGACY_HEALTH_URL:-http://127.0.0.1:${RAG_LEGACY_PORT:-8770}/health}"
elif systemctl is-enabled kb-app.service >/dev/null 2>&1; then
  SVC="kb-app"
  HEALTH_URL="${KB_WEB_URL:-http://127.0.0.1:${RAG_PORT:-8765}/health}"
fi
if [ -n "$SVC" ]; then
  echo "$(ts) [STOP] systemd 托管，走 systemctl restart ${SVC}；原因=${REASON}" >> "$LOG"
  # 非 root 调 systemctl 要 polkit 交互授权，无人值守下必然失败；
  # 本机 kevin 有免密 sudo，先试 sudo -n（-n = 拿不到密码就直接失败，绝不卡住）。
  if sudo -n systemctl restart "$SVC" >> "$LOG" 2>&1 \
     || systemctl restart "$SVC" >> "$LOG" 2>&1; then
    for _ in $(seq 1 120); do
      if curl -fsS --max-time 5 "$HEALTH_URL" 2>/dev/null \
           | grep -q '"status": *"ok"'; then
        NP=$(systemctl show -p MainPID --value "$SVC" 2>/dev/null || true)
        echo "$(ts) [OK] 重启完成(systemd ${SVC}) pid=${NP:-未知}" >> "$LOG"
        record_window 1
        exit 0
      fi
      sleep 1
    done
    # 命令成功但没起来：unit 自己 Restart=always 会继续拉，不要再 fork 第二个
    echo "$(ts) [ERROR] systemctl 重启 ${SVC} 后健康检查失败" >> "$LOG"
    record_window 0
    exit 1
  fi
  # 命令本身都执行不了（无 polkit 授权且无免密 sudo）：绝不回退 run_app.sh。
  # 2026-12-07 06:00 的桌面图标消失就是这里的孤儿占住 8765，把 systemd 拖进
  # 109 次重启循环、应用中心状态被改成 start。宁可这次不重启（内存晚一点回收），
  # 也不能再造一个不受管理的第二实例。
  echo "$(ts) [ERROR] systemd 重启通道不可用（sudo -n / systemctl 均失败），本次跳过重启；请检查 /etc/sudoers.d 与 polkit" >> "$LOG"
  record_window 0
  exit 1
fi

P=$(cat logs/app.pid 2>/dev/null || true)
if [ -z "${P:-}" ] || ! ps -p "$P" >/dev/null 2>&1; then
  # pid 文件丢了（或写着已死的 pid）也必须能真重启：按端口反查监听进程。
  # 2026-12-06 实测：pid 文件缺失时，脚本只打一行「already healthy」就报
  # 「重启完成」，旧进程一直跑旧代码——这比不能重启更糟，改完的代码等于没上线。
  P=$(ss -lntpH "( sport = :${PORT:-8765} )" 2>/dev/null \
      | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2)
fi
if [ -n "${P:-}" ] && ps -p "$P" >/dev/null 2>&1; then
  RSS=$(awk '/VmRSS/{print int($2/1024)}' "/proc/$P/status" 2>/dev/null || echo '?')
  echo "$(ts) [STOP] pid=$P rss=${RSS}MB 原因=${REASON}" >> "$LOG"
  kill -TERM "$P" 2>/dev/null || true
  for _ in $(seq 1 30); do
    ps -p "$P" >/dev/null 2>&1 || break
    sleep 1
  done
  if ps -p "$P" >/dev/null 2>&1; then
    kill -9 "$P" 2>/dev/null || true
    sleep 2
  fi
fi
rm -f logs/app.pid

# run_app.sh 内部会等待锁并完成健康检查
./run_app.sh 8>&- >> "$LOG" 2>&1
if curl -fsS --max-time 5 "${KB_WEB_URL:-http://127.0.0.1:${RAG_PORT:-8765}/health}" 2>/dev/null | grep -q '"status": *"ok"'; then
  NP=$(cat logs/app.pid 2>/dev/null || true)
  [ -n "${NP:-}" ] || echo "$(ts) [WARN] 健康检查通过但 logs/app.pid 为空，下次重启会找不到进程" >> "$LOG"
  echo "$(ts) [OK] 重启完成 pid=${NP:-未知}" >> "$LOG"
  record_window 1
else
  echo "$(ts) [ERROR] 重启后健康检查失败" >> "$LOG"
      record_window 0
  exit 1
fi
