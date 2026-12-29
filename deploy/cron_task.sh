#!/usr/bin/env bash
# deploy/cron_task.sh — 定时任务统一入口（裸机版 / 应用中心版共用）
#
#   ./deploy/cron_task.sh <task>
#
# 应用中心版把代码放 @appcenter、venv/数据/日志放 @appdata、配置放 @appconf，
# cron 不会像 run.sh 那样替我们加载环境文件。所以这里显式读 KB_ENV_FILE
# （由 deploy/cron.sh --env-file 写进 cron 行），再 source ./env.sh 统一派生
# KB_VENV / KB_DATA_DIR / KB_LOG_DIR，避免每个守护脚本各自猜路径。
set -u
TASK="${1:-}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE" || exit 1

if [ -n "${KB_ENV_FILE:-}" ] && [ -f "${KB_ENV_FILE}" ]; then
  set -a
  # shellcheck disable=SC1090
  . "${KB_ENV_FILE}" 2>/dev/null || true
  set +a
fi
source ./env.sh >/dev/null 2>&1 || exit 1

LOG_DIR="${KB_LOG_DIR:-$HERE/logs}"
mkdir -p "$LOG_DIR" 2>/dev/null || true
LOG="$LOG_DIR/cron_${TASK:-unknown}.log"
exec >>"$LOG" 2>&1
ts(){ date '+%F %T'; }
echo "$(ts) [TICK] task=${TASK} py=${KB_VENV:-?} data=${KB_DATA_DIR:-?}"

case "$TASK" in
  ingest)   bash kb_ingest_daemon.sh ;;
  compile)  bash night_run.sh ;;
  kpage)    bash kb_kpage_daemon.sh ;;
  reingest) bash kb_reingest_daemon.sh ;;
  dirsync)  "$KB_VENV" dirsync.py --if-due ;;
  collect)  "$KB_VENV" kb_collect.py ;;
  extlib)   "$KB_VENV" -m extlib.collector --if-due --trigger cron ;;
  wbfiles)  "$KB_VENV" wb_files_sync.py ;;
  compact)  "$KB_VENV" tools/compact_db.py --if-needed ;;
  *) echo "$(ts) [ERROR] 未知任务: ${TASK}"; exit 2 ;;
esac
