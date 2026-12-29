#!/bin/bash
# 知识页(kpage)自动生成守护: 持续把"已入库但还没知识页"的文档补成知识页,
# 每轮限量, 避免一次性烧掉大量 LLM 调用。
# 2026-12-08 审计: 原来写死「08:30–18:00 白天不做」。按用户决定办公时段去掉, 只看设置页的
# 夜间窗口（tools/kb_window.py）: 窗口内单轮 15 页; 窗口外轻量, 单轮 5 页 ——
# 新传进来的文档白天也能及时有类别和标签（图谱按它分级）。
#
# 2026-12-07 11:10 修四处：
#   1) 防重复启动判定失效：原写法匹配 $1=="./venv/bin/python" && $2=="knot.py"，
#      而实际命令行是 `timeout 1500 ./venv/bin/python knot.py 15`（$1 是 timeout），
#      永远匹配不到 0 个 → 形同虚设。改成按 knot.py 整体匹配。
#   2) 漏了维护窗口检查：ingest / reingest 都看 data/.maintenance，这个不看。
#   3) 温度阈值硬编码 78，改读 env.sh 的 KB_COOL_TEMP（唯一配置源）。
#   4) 加自锁防重叠。
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1   # 被 source 或软链调用时 $0 不可靠
source ./env.sh >/dev/null 2>&1 || exit 1
LOG="$KB_LOG_DIR/kpage_daemon.log"
mkdir -p "$KB_LOG_DIR"
exec >>"$LOG" 2>&1
ts(){ date '+%Y-%m-%d %H:%M:%S'; }

[ -f "$KB_DATA_DIR/.maintenance" ] && { echo "$(ts) [SKIP] 维护窗口"; exit 0; }

exec 7>>"$KB_LOG_DIR/.kpage.lock"
if ! flock -n 7; then
  echo "$(ts) [SKIP] 上一轮知识页任务还在跑（锁 held）"
  exit 0
fi

running() {
  ps -eo args= 2>/dev/null | grep -c '[k]not\.py' || true
}
N=$(running); case "$N" in (''|*[!0-9]*) N=0;; esac
# 入库占满 CPU 时让路: 同一时间只允许一个重任务
if ps -eo args= | grep -q "[b]ulk_ingest.py"; then
  echo "$(ts) [SKIP] 入库进行中, 知识页让路"
  exit 0
fi


TEMP=$(cat /sys/class/thermal/thermal_zone1/temp 2>/dev/null | awk '{printf "%d", $1/1000}')
TEMP=${TEMP:-0}; case "$TEMP" in (''|*[!0-9]*) TEMP=0;; esac

# 全速 / 轻量只看设置页的夜间窗口（tools/kb_window.py）；读不到口径按轻量处理
MODE=day
read -r MODE _W1 _W2 _LEFT < <("$KB_VENV" tools/kb_window.py 2>/dev/null) || true
case "$MODE" in night|day) ;; *) MODE=day ;; esac
if [ "$MODE" = night ]; then BATCH=15; else BATCH=5; fi

if [ "$N" -gt 0 ]; then
  echo "$(ts) [SKIP] 知识页任务已在跑(${N})"
  exit 0
fi

COOL=${KB_COOL_TEMP:-75}
if [ "$TEMP" -ge "$COOL" ]; then
  echo "$(ts) [SKIP] 温度${TEMP}°C 偏高(阈${COOL})"
  exit 0
fi

# 窗口内单轮 15 页、窗口外单轮 5 页, 最长 25 分钟, 到点自然结束, 下一轮由 cron 接上
setsid nohup nice -n 12 taskset -c 6,7 timeout 1500 \
  "$KB_VENV" knot.py "$BATCH" >> "$KB_LOG_DIR/kpage.log" 2>&1 < /dev/null &
echo "$(ts) [START] 知识页生成已拉起 (温度${TEMP}°C, ${MODE}, 单轮${BATCH}页)"
