#!/bin/bash
# kb_ingest_daemon.sh — 入库分片守护（cron 每 15 分钟兜一次，缺哪个补哪个）
# 参数全部来自 env.sh（唯一配置源），本脚本不再硬编码任何数值。
#
#   - 时段: 周六/周日全天; 工作日只避开 08:30-12:00 / 14:30-18:00
#   - 并发: KB_SHARDS 个分片进程(各 OCR_THREADS 线程、绑核)
#   - 到点/超温自己退出，由 cron 接力；断点续跑不丢进度
cd "$(dirname "$0")" || exit 1
source ./env.sh || exit 1

LOG="$KB_LOG_DIR/ingest_daemon.log"
mkdir -p "$KB_LOG_DIR"
exec >>"$LOG" 2>&1
ts(){ date '+%Y-%m-%d %H:%M:%S'; }

[ -f data/.maintenance ] && { echo "$(ts) [SKIP] 维护/暂停窗口(data/.maintenance)"; exit 0; }

# 2026-12-07 11:10 加：防 cron 15 分钟一轮与上一轮重叠。
# 分片本身有 running_shard 去重，但末尾的 compact_db --if-needed 是前台跑的，
# 碰上大库可能超过 15 分钟，下一轮 cron 会再起一个守护跟它抢同一个向量库。
exec 6>>"$KB_LOG_DIR/.ingest_daemon.lock"
if ! flock -n 6; then
  echo "$(ts) [SKIP] 上一轮守护还在跑（锁 held），本轮不叠加"
  exit 0
fi

H=$(date +%H); M=$(date +%M); NOW=$((10#$H*60 + 10#$M)); DOW=$(date +%u)
if [ "$DOW" -le 5 ]; then
  if { [ "$NOW" -ge 510 ] && [ "$NOW" -lt 720 ]; } || { [ "$NOW" -ge 870 ] && [ "$NOW" -lt 1080 ]; }; then
    echo "$(ts) [SKIP] 工作日办公时段(08:30-12:00 / 14:30-18:00), 暂停入库"; exit 0
  fi
fi

# 单次运行时长不得超过"下一个必须停"的时间点, 避免长窗口横穿办公时段
if [ "$DOW" -le 5 ]; then
  if [ "$NOW" -lt 510 ]; then END=510
  elif [ "$NOW" -ge 720 ] && [ "$NOW" -lt 870 ]; then END=870
  elif [ "$NOW" -ge 1080 ]; then END=1440
  else END=$NOW; fi
else
  END=1440
fi
RUN_MIN=$(( END - NOW ))
[ "$RUN_MIN" -gt "$KB_RUN_MINUTES" ] && RUN_MIN=$KB_RUN_MINUTES
if [ "$RUN_MIN" -lt 10 ]; then
  echo "$(ts) [SKIP] 距停靠点只剩${RUN_MIN}分钟, 本次不启动"
  exit 0
fi

TEMP=$(cat /sys/class/thermal/thermal_zone1/temp 2>/dev/null | awk '{printf "%d", $1/1000}')
TEMP=${TEMP:-0}; case "$TEMP" in (''|*[!0-9]*) TEMP=0;; esac
if [ "$TEMP" -ge "$KB_COOL_TEMP" ]; then
  echo "$(ts) [SKIP] 温度${TEMP}°C 偏高, 本次不启动(阈${KB_COOL_TEMP})"; exit 0
fi

running_shard(){ ps -eo args= 2>/dev/null | awk -v n="$1" '
  /bulk_ingest\.py/ {
    for(i=1;i<=NF;i++) if($i=="--shard" && $(i+1)==n) c++
  } END{print c+0}'; }

# 每分片绑 3 核（第 0/1 核留给系统和应用）
# 默认单分片绑 4 核（2,3,4,5）：0/1 留给系统与主服务，6/7 留给 DSH 与网页请求。
# 绑定核数必须 >= OCR_THREADS+1，否则线程在核间反复迁移，只会更慢更热。
CPUS_1="${KB_CPUS_1:-2,3,4,5}"
CPUS_2="${KB_CPUS_2:-5,6,7}"
CPUS_3="${KB_CPUS_3:-2,3,4}"

start_shard(){
  local n=$1 cpus=$2 cur
  cur=$(running_shard "$n"); case "$cur" in (''|*[!0-9]*) cur=0;; esac
  if [ "$cur" -gt 0 ]; then echo "$(ts) [SKIP] 分片${n} 已在跑"; return 0; fi
  setsid nohup nice -n 15 taskset -c "$cpus" ./venv/bin/python bulk_ingest.py \
    --limit 0 --minutes "$RUN_MIN" --threads "$OCR_THREADS" --cpus "$cpus" \
    --shards "$KB_SHARDS" --shard "$n" \
    --cpu-watermark "${KB_CPU_WATERMARK:-65}" \
    --cool-temp "$KB_COOL_TEMP" --resume-temp "$KB_RESUME_TEMP" \
    --temp-limit "$KB_TEMP_LIMIT" --temp-raw-abort "$KB_TEMP_RAW_ABORT" \
    >> "logs/bulk_ingest.s${n}.log" 2>&1 < /dev/null &
  echo "$(ts) [START] 分片${n} 已拉起 (核${cpus}, ${OCR_THREADS}线程, CPU水位${KB_CPU_WATERMARK:-65}%, 限时${RUN_MIN}min, 温度${TEMP}°C)"
}

[ "$KB_SHARDS" -ge 1 ] && start_shard 1 "$CPUS_1"
[ "$KB_SHARDS" -ge 2 ] && start_shard 2 "$CPUS_2"
[ "$KB_SHARDS" -ge 3 ] && start_shard 3 "$CPUS_3"

# 向量库碎片合并（Q-56）：每写一份资料就多一个 fragment，大批量入库期间碎片
# 一天能涨几千个，检索计划要挨个扫小碎片。这里挂着 --if-needed：内部有 3 小时
# 闸门 + 阈值判断（自上次合并后写了 400 份才动手），平时一行字跳过。
./venv/bin/python tools/compact_db.py --if-needed >> "$KB_LOG_DIR/optimize.log" 2>&1 || true
exit 0
