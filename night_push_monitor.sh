#!/bin/bash
# 夜间入库推进监控：每 5 分钟记一行进度；入库进程消失且条件允许时立即补起。
# 队列清空后自动恢复编译类 cron（kb_daemon.sh / kb_kpage_daemon.sh）并退出。
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 1
LOG=logs/night_push.log
mkdir -p logs
exec 9>logs/.night_push.lock
flock -n 9 || exit 0
ts(){ date '+%Y-%m-%d %H:%M:%S'; }
temp(){ awk '{printf "%d",$1/1000}' /sys/class/thermal/thermal_zone1/temp 2>/dev/null; }
running(){ ps -eo args= | awk '$1=="./venv/bin/python" && $2=="bulk_ingest.py"' | wc -l; }
in_day_window(){ H=$(date +%H); M=$(date +%M); N=$((10#$H*60 + 10#$M)); [ "$N" -gt 510 ] && [ "$N" -lt 1080 ]; }

while true; do
  T=$(temp); [ -z "$T" ] && T=0
  N=$(running)
  ST=$(timeout 40 ./venv/bin/python monitor_state.py 2>/dev/null | head -1)
  echo "$(ts) [MON] temp=${T}C ingest=${N} ${ST}" >> "$LOG"

  case "$ST" in
    *" pending=0 "*)
      echo "$(ts) [DONE] 待处理队列已清空，恢复编译 cron" >> "$LOG"
      [ -f data/crontab.original.txt ] && crontab data/crontab.original.txt \
        && echo "$(ts) [DONE] crontab 已恢复（kb_daemon / kb_kpage_daemon 重新启用）" >> "$LOG"
      exit 0 ;;
  esac

  if [ "$N" -eq 0 ] && [ "$T" -lt 74 ] && ! in_day_window; then
    setsid nohup nice -n 15 taskset -c 2,3 ./venv/bin/python bulk_ingest.py \
      --limit 0 --minutes 45 --threads 2 --cpus 2,3 \
      --cool-temp 70 --resume-temp 68 --temp-limit 76 --temp-raw-abort 85 \
      >> logs/bulk_ingest.log 2>&1 < /dev/null &
    echo "$(ts) [MON] 入库进程缺失，已补起 (温度${T}°C)" >> "$LOG"
  fi
  sleep 300
done
