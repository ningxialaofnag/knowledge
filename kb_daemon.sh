#!/bin/bash
# 知识库编译守护: 维持 0..MAXW-1 个 worker 分片齐全, 温度超 80°C 自动降速
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 1
LOG=logs/daemon.log
mkdir -p logs
# 统一把 stdout/stderr 落日志, 避免 cron 里静默失败(以前 stderr 只进邮件/黑洞)
exec >>"$LOG" 2>&1
ts(){ date '+%Y-%m-%d %H:%M:%S'; }

# 非夜间窗口(08:30-18:00)退出, 省API费
H=$(date +%H); M=$(date +%M); NOW=$((10#$H*60 + 10#$M))
if [ "$NOW" -gt 510 ] && [ "$NOW" -lt 1080 ]; then
  echo "$(ts) [SKIP] 白天窗口, 暂停"
  exit 0
fi

# 温度保护
TEMP=$(cat /sys/class/thermal/thermal_zone1/temp 2>/dev/null | awk '{printf "%d", $1/1000}')
TEMP=${TEMP:-0}
case "$TEMP" in (''|*[!0-9]*) TEMP=0;; esac

# 只统计真正的编译进程: 命令行必须形如
#   ./venv/bin/python night_worker.py <max> <deadline> <worker_id> <n_workers>
# 用 awk 精确比对前两个字段, 避免把 shell / grep / 本脚本自己误算成 worker
# (旧写法 pgrep -cf 在 0 匹配时返回码为 1, 拼上 "|| echo 0" 会得到 "0\n0",
#  导致 [ "$N" -lt "$MAXW" ] 报 integer expression expected, 冷启动永远起不来)
running_ids() {
  ps -eo args= 2>/dev/null | awk '$1=="./venv/bin/python" && $2=="night_worker.py" && $(NF-1) ~ /^[0-9]+$/ {print $(NF-1)}'
}
N=$(running_ids | wc -l)
case "$N" in (''|*[!0-9]*) N=0;; esac

# 并发数跟随设置页 schedule.parallel_workers（默认1）。
# 注意: night_worker 是「读整个 graph.json -> 改 -> 写回」，
# 多进程会各自持有旧副本互相覆盖（save_graph 的锁只保证写不撕裂，不保证合并），
# 之前硬编码 3 个 worker 会造成图谱/状态互相覆盖丢更新，所以这里必须尊重配置。
CONF_W=$(./venv/bin/python -c "import config_manager as cm; print(cm.get('schedule.parallel_workers', 1))" 2>/dev/null)
case "$CONF_W" in (''|*[!0-9]*) CONF_W=1;; esac
[ "$CONF_W" -lt 1 ] && CONF_W=1
[ "$CONF_W" -gt 3 ] && CONF_W=3
MAXW=$CONF_W
[ "$TEMP" -gt 80 ] && MAXW=1

# 按 id 补齐缺失分片: 缺哪个补哪个, 不是简单地"数量不够就加一个"
# 每次被调用都留一行心跳, 便于确认 cron 真的在调度(以前失败是静默的)
echo "$(ts) [TICK] worker=${N} 温度=${TEMP}°C 上限=${MAXW}"
# 没有编译进程时, 先花几秒把图谱里缺失的文档来源节点补齐(不调 LLM),
# 让"图谱覆盖所有文档"不必等 LLM 抽取慢慢追。
if [ "$N" -eq 0 ]; then
  ./venv/bin/python graph_backfill.py >> logs/graph_backfill.log 2>&1 || true
fi

for i in $(seq 0 $((MAXW-1))); do
  if ! running_ids | grep -qx "$i"; then
    # 绑核+限线程: 不限制时 OCR 会吃满 6 核(实测 CPU 587%), 温度冲到 73°C,
    # 把入库进程一直卡在降温循环里。编译侧让出 4 个核给向量入库。
    setsid nohup env OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OCR_THREADS=1 \
      nice -n 10 taskset -c 4,5 ./venv/bin/python night_worker.py 30 240 "$i" "$MAXW" \
      >> logs/night_par.log 2>&1 < /dev/null &
    echo "$(ts) [START] worker$i 分片缺失, 已拉起 (温度${TEMP}°C, 现有${N})"
    sleep 2
  fi
done

# 温度过高时减少
if [ "$TEMP" -gt 82 ] && [ "$N" -gt 1 ]; then
  P=$(pgrep -f '^\./venv/bin/python night_worker\.py' | tail -1)
  kill -9 "$P" 2>/dev/null
  echo "$(ts) [THROTTLE] 温度${TEMP}°C, 减1个worker"
fi
