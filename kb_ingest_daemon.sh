#!/bin/bash
# kb_ingest_daemon.sh — 入库分片守护（cron 每 15 分钟兜一次，缺哪个补哪个）
# 参数全部来自 env.sh（唯一配置源），本脚本不再硬编码任何数值。
#
#   - 时段: 只看设置页的夜间窗口（tools/kb_window.py）—— 窗口内全速, 窗口外轻量(1 个分片、单线程)
#     （2026-12-08 审计：原来写死的「工作日办公时段暂停」按用户决定去掉）
#   - 并发: KB_SHARDS 个分片进程(各 OCR_THREADS 线程、绑核)
#   - 到点/超温自己退出，由 cron 接力；断点续跑不丢进度
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1   # 被 source 或软链调用时 $0 不可靠
source ./env.sh || exit 1

LOG="$KB_LOG_DIR/ingest_daemon.log"
mkdir -p "$KB_LOG_DIR"
exec >>"$LOG" 2>&1
ts(){ date '+%Y-%m-%d %H:%M:%S'; }

[ -f "$KB_DATA_DIR/.maintenance" ] && { echo "$(ts) [SKIP] 维护/暂停窗口($KB_DATA_DIR/.maintenance)"; exit 0; }

# 2026-12-07 11:10 加：防 cron 15 分钟一轮与上一轮重叠。
# 分片本身有 running_shard 去重，但末尾的 compact_db --if-needed 是前台跑的，
# 碰上大库可能超过 15 分钟，下一轮 cron 会再起一个守护跟它抢同一个向量库。
exec 6>>"$KB_LOG_DIR/.ingest_daemon.lock"
if ! flock -n 6; then
  echo "$(ts) [SKIP] 上一轮守护还在跑（锁 held），本轮不叠加"
  exit 0
fi

# 2026-12-08 审计：办公时段不再写死在这里（用户决定：没必要，去掉）。全速 / 轻量只看设置页的夜间窗口
# （tools/kb_window.py → schedule.night_start/end，默认 18:00–08:30）：
#   窗口内 —— 全速：KB_SHARDS 个分片、OCR_THREADS 线程；
#   窗口外 —— 轻量：只拉 1 个分片、单线程。
# 「不占满机器」靠的是 bulk_ingest 自己的 CPU 水位让路 + nice + 绑核，跟几点没关系；温度保护不变。
# 这一轮最长跑到窗口切换为止，到点自己退，下一轮 cron 按新的模式重新拉起。
MODE=day; WSTART=18:00; WEND=08:30; LEFT=0
read -r MODE WSTART WEND LEFT < <("$KB_VENV" tools/kb_window.py 2>/dev/null) || true
case "$MODE" in night|day) ;; *) MODE=day; LEFT=0 ;; esac      # 读不到口径：按轻量处理
case "$LEFT" in ''|*[!0-9]*) LEFT=0 ;; esac
if [ "$MODE" = night ]; then THREADS_NOW="$OCR_THREADS"; SHARDS_NOW="$KB_SHARDS"
else THREADS_NOW=1; SHARDS_NOW=1; fi
RUN_MIN=$KB_RUN_MINUTES
[ "$LEFT" -gt 0 ] && [ "$LEFT" -lt "$RUN_MIN" ] && RUN_MIN=$LEFT
if [ "$RUN_MIN" -lt 10 ]; then
  echo "$(ts) [SKIP] 距窗口切换只剩${RUN_MIN}分钟, 本次不启动"
  exit 0
fi
echo "$(ts) [PLAN] 夜间窗口 ${WSTART}-${WEND}, 此刻=${MODE}, 分片 ${SHARDS_NOW}/${KB_SHARDS}, 线程 ${THREADS_NOW}, 本轮限时 ${RUN_MIN}min"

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
  setsid nohup nice -n 15 taskset -c "$cpus" "$KB_VENV" bulk_ingest.py \
    --limit 0 --minutes "$RUN_MIN" --threads "$THREADS_NOW" --cpus "$cpus" \
    --shards "$KB_SHARDS" --shard "$n" \
    --cpu-watermark "${KB_CPU_WATERMARK:-65}" \
    --cool-temp "$KB_COOL_TEMP" --resume-temp "$KB_RESUME_TEMP" \
    --temp-limit "$KB_TEMP_LIMIT" --temp-raw-abort "$KB_TEMP_RAW_ABORT" \
    >> "$KB_LOG_DIR/bulk_ingest.s${n}.log" 2>&1 < /dev/null &
  echo "$(ts) [START] 分片${n} 已拉起 (核${cpus}, ${THREADS_NOW}线程, CPU水位${KB_CPU_WATERMARK:-65}%, 限时${RUN_MIN}min, 温度${TEMP}°C)"
}

[ "$SHARDS_NOW" -ge 1 ] && start_shard 1 "$CPUS_1"
[ "$SHARDS_NOW" -ge 2 ] && start_shard 2 "$CPUS_2"
[ "$SHARDS_NOW" -ge 3 ] && start_shard 3 "$CPUS_3"

# 向量库碎片合并（Q-56）：每写一份资料就多一个 fragment，大批量入库期间碎片
# 一天能涨几千个，检索计划要挨个扫小碎片。这里挂着 --if-needed：内部有 3 小时
# 闸门 + 阈值判断（自上次合并后写了 400 份才动手），平时一行字跳过。
"$KB_VENV" tools/compact_db.py --if-needed >> "$KB_LOG_DIR/optimize.log" 2>&1 || true
exit 0
