#!/bin/bash
# 多分片入库守护：把语料按确定性映射切成 N 份并行跑，每份独立绑核、独立限速。
#
#   ./run_shards.sh 3                      # 3 分片，跑完为止
#   ./run_shards.sh 3 --minutes 10         # 3 分片，只跑 10 分钟（验证用）
#   ./run_shards.sh 3 --doc-sleep 0.5 --sample-every 30
#
# 安全设计：
#   * 每分片独立单实例锁，互不抢锁；分片映射冻结，文件不会重复处理。
#   * 每分片独立温度监控 + 全局过热标志；任一进程触发保护，全体退出。
#   * 每 150 分钟或 RSS 超 5.5GB 主动重启该分片（断点续传靠向量库去重）。
#   * 分片间重启/冷却错峰，避免同时预热造成温度尖峰。
set -u
cd "$(dirname "$0")" || exit 1
mkdir -p logs data

N=${1:-3}
shift || true
EXTRA=("$@")
if ! [[ "$N" =~ ^[1-4]$ ]]; then
  echo "用法: $0 <1|2|3|4> [bulk_ingest.py 额外参数...]" >&2
  exit 2
fi

# 防止重复启动守护（两个守护会互相拉起同一分片）
exec 9>logs/.shards_supervisor.lock
if ! flock -n 9; then
  echo "已有分片守护在运行，本进程退出" >&2
  exit 0
fi

case "$N" in
  1) CPUS=("2,3") ;;
  2) CPUS=("2,3" "4,5") ;;
  3) CPUS=("2,3" "4,5" "6,7") ;;
  4) CPUS=("0,1" "2,3" "4,5" "6,7") ;;
esac

OVERHEAT=data/.bulk_ingest.overheat
SUP_PID=logs/shards_supervisor.pid
echo $$ > "$SUP_PID"

# 只在整批启动时清除旧的过热标志；重启分片时保留，避免掩盖真实过热
rm -f "$OVERHEAT"

ts() { date '+%Y-%m-%d %H:%M:%S'; }
echo "$(ts) [start] 分片数=$N cpus=${CPUS[*]} pid=$$" | tee -a logs/shards_supervisor.log

stop_all() {
  echo "$(ts) [stop] 收到信号，停止所有分片" | tee -a logs/shards_supervisor.log
  trap - INT TERM
  kill 0 2>/dev/null
  exit 130
}
trap stop_all INT TERM

shard_loop() {
  local k=$1
  local cpus=${CPUS[$k]}
  local state="data/bulk_ingest_state.shard${k}.json"
  local cycle=0
  while true; do
    cycle=$((cycle + 1))
    if [ -f "$OVERHEAT" ]; then
      echo "$(ts) [shard $k] 检测到全局过热标志，停止" >> "logs/bulk_ingest.shard${k}.log"
      break
    fi
    echo "$(ts) [shard $k] 第 $cycle 轮启动 cpus=$cpus" >> "logs/bulk_ingest.shard${k}.log"
    ./venv/bin/python bulk_ingest.py \
      --shards "$N" --shard $((k + 1)) \
      --cpus "$cpus" --threads 2 \
      --doc-sleep 0.5 --sample-every 60 \
      --minutes 150 --max-rss-mb 5500 --no-ocr \
      ${EXTRA[@]+"${EXTRA[@]}"} 9>&- >> "logs/bulk_ingest.shard${k}.log" 2>&1
    rc=$?
    echo "$(ts) [shard $k] 退出 rc=$rc" >> "logs/bulk_ingest.shard${k}.log"
    if [ "$rc" -eq 2 ] || [ -f "$OVERHEAT" ]; then
      echo "$(ts) [shard $k] 温度保护/过热，不再重启" >> "logs/bulk_ingest.shard${k}.log"
      break
    fi
    if grep -q '"status": "finished"' "$state" 2>/dev/null; then
      echo "$(ts) [shard $k] 分片任务完成" >> "logs/bulk_ingest.shard${k}.log"
      break
    fi
    # 错峰重启，顺带让内核/内存回收
    sleep $((15 + k * 7))
  done
}

for ((k = 0; k < N; k++)); do
  shard_loop "$k" &
done
wait
rm -f "$SUP_PID"
echo "$(ts) [done] 所有分片结束" | tee -a logs/shards_supervisor.log
