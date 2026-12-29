#!/bin/bash
# LLM Wiki 知识编译 - 窗口/批大小/开关全部跟随系统设置
#
# 2026-12-07 曾按用户要求改为全天候增量；2026-12-16 用户又要求白天不要跑文档编译：
#   夜间窗口内 —— 全速：允许 OCR，批大小跟设置；窗口快到点时这一批在窗口末尾收住；
#   夜间窗口外 —— 默认不编译，直接退出；新文档留到窗口内再编；
#   没有待编译的 —— 不退出，常驻，每 2 分钟看一眼，新文档进来两分钟内接上。
# cron 每 10 分钟兜底拉起一次；本脚本自带 flock，已在跑就 SKIP。
#
# 可用环境变量覆盖（一般不用动）：
#   KB_DAY_COMPILE=1        临时恢复旧的白天增量（默认 0 = 白天不编译）
#   KB_DAY_BATCH / KB_DAY_MINUTES / KB_DAY_COOL_TEMP   白天增量开启时的批大小/批时限/温度上限
#   KB_COMPILE_IDLE_SLEEP   空闲时多久看一次有没有新文档（秒）
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 1
export HF_HUB_OFFLINE=1

# 平台化：mac 安装版没有 ./venv，解释器在 runtime/venv；数据/日志在知识根，
# 不在程序目录。优先用环境变量（mac/env.mac.sh / env.sh），没有时问 config。
if [ -n "${KB_PY:-}" ] && [ -x "$KB_PY" ]; then
  PY="$KB_PY"
elif [ -n "${KB_VENV:-}" ] && [ -x "$KB_VENV" ]; then
  PY="$KB_VENV"
elif [ -x "$HERE/runtime/venv/bin/python" ]; then
  PY="$HERE/runtime/venv/bin/python"
elif [ -x "$HERE/venv/bin/python" ]; then
  PY="$HERE/venv/bin/python"
else
  PY="$(command -v python3 || true)"
fi
if [ -z "${RAG_DATA_DIR:-}" ] || [ -z "${RAG_LOG_DIR:-}" ]; then
  _dirs="$("$PY" - <<'PY' 2>/dev/null
import config, shlex
print('RAG_DATA_DIR=' + shlex.quote(config.DATA_DIR))
print('RAG_LOG_DIR=' + shlex.quote(config.LOG_DIR))
PY
)" || _dirs=""
  [ -n "$_dirs" ] && eval "$_dirs"
fi
DATA_DIR="${RAG_DATA_DIR:-${KB_DATA_DIR:-$HERE/data}}"
LOG_DIR="${RAG_LOG_DIR:-${KB_LOG_DIR:-$HERE/logs}}"
mkdir -p "$LOG_DIR"
NLOG="$LOG_DIR/night.log"
say(){ echo "$(date '+%F %T') $*" >> "$NLOG"; }

file_mtime(){ "$PY" - "$1" <<'PY' 2>/dev/null || echo 0
import os, sys
try:
    print(int(os.path.getmtime(sys.argv[1])))
except Exception:
    print(0)
PY
}

# 平台化互斥：macOS 没有 flock 命令；用 mkdir 原子锁 + pid 检查，进程退出清理。
LOCKDIR="$DATA_DIR/.night_run.lockdir"
_acquire_lock(){
  if mkdir "$LOCKDIR" 2>/dev/null; then
    echo $$ > "$LOCKDIR/pid" 2>/dev/null
    return 0
  fi
  old="$(cat "$LOCKDIR/pid" 2>/dev/null || true)"
  if [ -n "$old" ] && kill -0 "$old" 2>/dev/null; then
    return 1
  fi
  rm -rf "$LOCKDIR" 2>/dev/null
  if mkdir "$LOCKDIR" 2>/dev/null; then
    echo $$ > "$LOCKDIR/pid" 2>/dev/null
    return 0
  fi
  return 1
}
if ! _acquire_lock; then
  say "[SKIP] 已有编译任务在跑"
  exit 0
fi
_cleanup_lock(){ [ "$(cat "$LOCKDIR/pid" 2>/dev/null || true)" = "$$" ] && rm -rf "$LOCKDIR" 2>/dev/null; return 0; }
trap _cleanup_lock EXIT INT TERM HUP

# 从 $DATA_DIR/config/system.json 读取调度设置(每次启动都重新读取)
eval "$("$PY" - <<'PY'
import shlex
import config_manager as cm
def _int(v, lo, hi, d):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return d
vals = {
    'NIGHT_START': str(cm.get('schedule.night_start', '18:00')),
    'NIGHT_END': str(cm.get('schedule.night_end', '08:30')),
    'ENABLE_NIGHT': '1' if cm.get('schedule.enable_night', True) else '0',
    'ENABLE_KPAGE': '1' if cm.get('schedule.enable_kpage', True) else '0',
    'DOC_BATCH': _int(cm.get('schedule.doc_batch', 50), 1, 1000, 50),
    'KPAGE_BATCH': _int(cm.get('schedule.kpage_batch', 100), 1, 1000, 100),
}
for k, v in vals.items():
    print(f'{k}={shlex.quote(str(v))}')
PY
)"

# 2026-12-11（用户要求「传完就该入库」）：设置页把夜间编译关掉后，上传的文件会一直躺着。
# upload_handler 一入库就写 data/.compile_kick 并拉起本脚本 —— 有信号就只跑这一批，
# 处理完把信号清掉就退出，不变成常驻；开关的语义（关 = 平时不跑）仍然尊重。
KICK_MODE=0
if [ "${ENABLE_NIGHT:-1}" != "1" ]; then
  if [ -f "$DATA_DIR/.compile_kick" ]; then
    KICK_MODE=1
    say "[KICK] 夜间编译开关关闭，但有新文件待编译（$(head -c 60 "$DATA_DIR/.compile_kick" 2>/dev/null)）→ 只跑这一批"
  else
    say "[SKIP] 知识编译已在设置页关闭"
    exit 0
  fi
else
  # 常驻模式不需要信号：它自己每 ${KB_COMPILE_IDLE_SLEEP:-120} 秒看一次新文件，留着只会过期累积
  rm -f "$DATA_DIR/.compile_kick"
fi

to_min() {
  local t="$1"
  echo $((10#${t%%:*} * 60 + 10#${t##*:}))
}
START=$(to_min "${NIGHT_START:-18:00}")
END=$(to_min "${NIGHT_END:-08:30}")
# 此刻是否在夜间窗口内
in_window() {
  local n=$((10#$(date +%H) * 60 + 10#$(date +%M)))
  if [ "$START" -le "$END" ]; then
    [ "$n" -ge "$START" ] && [ "$n" -le "$END" ]
  else
    [ "$n" -ge "$START" ] || [ "$n" -le "$END" ]
  fi
}
mode_now(){ if in_window; then echo night; else echo day; fi; }

DAY_COMPILE="${KB_DAY_COMPILE:-0}"
DAY_BATCH="${KB_DAY_BATCH:-12}"
DAY_MIN="${KB_DAY_MINUTES:-6}"
DAY_COOL="${KB_DAY_COOL_TEMP:-75}"
IDLE_SLEEP="${KB_COMPILE_IDLE_SLEEP:-120}"

# 2026-12-16 用户要求：白天不跑文档编译。窗口外且未显式打开白天增量时，连
# compact_db 也不做，直接退出，等下一次夜间 cron/上传拉起。
if [ "$(mode_now)" = day ] && [ "${DAY_COMPILE}" != 1 ]; then
  say "[PAUSE] 不在夜间窗口(${NIGHT_START}-${NIGHT_END})，白天不编译；积压文档留到窗口内"
  exit 0
fi

say "[START] 知识编译循环启动 窗口=${NIGHT_START}-${NIGHT_END} 夜间批=${DOC_BATCH} 白天增量=${DAY_COMPILE} 白天批=${DAY_BATCH}"

# 2026-12-07：碎片合并挂到编译上。以前靠人手动跑，从来没人跑，
# 270 个碎片 / 597MB 就这么堆着，每次检索都要扫一堆小文件。
"$PY" tools/compact_db.py --if-needed >> "$LOG_DIR/compact.log" 2>&1 || true

# 常驻进程跨到窗口外时，同样遵守「白天不编译」；白天增量显式打开则继续旧行为。
empty_seen=0
while true; do
  MODE=$(mode_now)
  if [ "$MODE" = day ] && [ "$DAY_COMPILE" != 1 ]; then
    say "[PAUSE] 超出夜间窗口(${NIGHT_START}-${NIGHT_END})，白天不编译"
    exit 0
  fi
  # 维护/暂停窗口：备份、去重、恢复这类操作期间不动图和台账
  if [ -f "$DATA_DIR/.maintenance" ]; then sleep 300; continue; fi
  if [ "$MODE" = day ]; then
    # 白天机器还有别的活要干：温度偏高就先让路
    TEMP=0
    if [ -r /sys/class/thermal/thermal_zone1/temp ]; then
      TEMP=$(awk '{printf "%d", $1/1000}' /sys/class/thermal/thermal_zone1/temp 2>/dev/null || echo 0)
    fi
    case "$TEMP" in (''|*[!0-9]*) TEMP=0;; esac
    if [ "$TEMP" -ge "$DAY_COOL" ]; then sleep 300; continue; fi
  fi

  GMT_BEFORE=$(file_mtime "$DATA_DIR/graph.json")
  _T0=$(date +%s)
  RC=0
  if [ "$KICK_MODE" = 1 ]; then
    # 设置页关着编译时被上传叫醒的：只补刚上传那几份，轻量小批、不跑 OCR（没文字层的留给夜里）
    RAG_DISABLE_OCR=1 RAG_COMPILE_MODE=day nice -n 10 \
      "$PY" night_worker.py "$DAY_BATCH" "$DAY_MIN" >> "$NLOG" 2>&1 || RC=$?
  elif [ "$MODE" = night ]; then
    # 这一批最长跑 60 分钟，但不越过窗口末尾：worker 只认「还剩几分钟」，不知道什么叫办公时段。
    # （2026-12-07 用户决定：办公时段的判断不写死在代码里，全速/轻量只看设置页的夜间窗口。）
    _LEFT=$((END - (10#$(date +%H) * 60 + 10#$(date +%M))))
    [ "$_LEFT" -lt 0 ] && _LEFT=$((_LEFT + 1440))          # 窗口跨过午夜
    NMIN=$(( _LEFT < 60 ? (_LEFT < 1 ? 1 : _LEFT) : 60 ))
    "$PY" night_worker.py "${DOC_BATCH:-50}" "$NMIN" >> "$NLOG" 2>&1 || RC=$?
  else
    RAG_DISABLE_OCR=1 RAG_COMPILE_MODE=day nice -n 10 \
      "$PY" night_worker.py "$DAY_BATCH" "$DAY_MIN" >> "$NLOG" 2>&1 || RC=$?
  fi
  # 独立版全图页面（graph_server.py 用的 wiki_graph.html）只在夜间、且图确实变了时重生成：
  # 7MB 一个文件，白天每几分钟写一次没有意义。
  if [ "$MODE" = night ]; then
    GMT_AFTER=$(file_mtime "$DATA_DIR/graph.json")
    if [ "$GMT_AFTER" != "$GMT_BEFORE" ]; then
      "$PY" graph_view.py >> "$NLOG" 2>&1 || true
    fi
  fi

  # rc=3：白天这一批全是「等 OCR」的扫描件，十分钟后再看（夜里窗口一开就会去跑它们）
  if [ "$RC" -eq 3 ]; then sleep 600; continue; fi
  # 如果这一轮几秒就退（内部分片锁被占用 / 状态异常），别让 while 空转刷日志。
  if [ $(( $(date +%s) - _T0 )) -lt 15 ]; then
    say "[IDLE] 本轮 $(( $(date +%s) - _T0 )) 秒内退出（锁被占或没活），等 60 秒"
    sleep 60
  fi

  REMAIN=$("$PY" - <<'PY' 2>/dev/null || echo 0
import json, os, sys
sys.path.insert(0, os.getcwd())
import config
s = {}
try:
    s = json.load(open(os.path.join(config.DATA_DIR, 'night_state.json')))
except Exception:
    pass
if s.get('backlog') is not None:
    print(int(s['backlog']))
    raise SystemExit
done = set(s.get('compiled', []))
attempts = s.get('failed_attempts', {}) or {}
total = 0
skipped = 0
for dp, dns, fns in os.walk(config.WORKDOCS_DIR):
    dns[:] = [d for d in dns if not d.startswith('_')]
    for fn in fns:
        if fn.lower().endswith(('.docx', '.doc', '.pdf', '.xlsx', '.pptx', '.wps')) and not fn.startswith('~$'):
            p = os.path.join(dp, fn)
            try:
                if os.path.getsize(p) == 0:
                    continue
            except OSError:
                continue
            total += 1
            if attempts.get(p, 0) >= 3:
                skipped += 1
print(max(0, total - len(done) - skipped))
PY
  )

  if [ "${REMAIN:-0}" -le 0 ] 2>/dev/null; then
    if [ "$KICK_MODE" = 1 ]; then
      rm -f "$DATA_DIR/.compile_kick"
      say "[KICK] 这一批处理完，信号已清，退出（设置页的开关仍是关闭状态）"
      exit 0
    fi
    if [ "$empty_seen" -eq 0 ]; then
      empty_seen=1
      if [ "$MODE" = night ] && [ "${ENABLE_KPAGE:-1}" = "1" ]; then
        say "[KPAGE] 文档已编译完，生成知识页 batch=${KPAGE_BATCH}"
        "$PY" knot.py "${KPAGE_BATCH:-100}" >> "$NLOG" 2>&1 || true
      fi
      say "[DONE] 待编译的文档已全部处理完，转入常驻：每 ${IDLE_SLEEP} 秒看一次有没有新文档"
    fi
    sleep "$IDLE_SLEEP"
    continue
  fi
  empty_seen=0
  "$PY" log_rotate.py >/dev/null 2>&1 || true
done
