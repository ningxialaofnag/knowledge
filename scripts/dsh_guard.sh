#!/bin/bash
# dsh_guard.sh — 宿主级探活：哈尼斯(DSH Web 18790) / 沃克巴(WorkBuddy 28471) / 知识中枢(8765)
#
# 为什么有它：2026-12-10 上午用户给同事演示时，DSH 网页和 WorkBuddy 同时"起不来"，
# 但那一轮日志里 **什么都没有** —— 进程没死、没 OOM、没内核卡死、没磁盘报错，
# systemd 也没重启过它们。也就是说"卡住"这个事实本身没有任何记录，事后无从定位。
# 这个脚本做两件事：
#   1) 每轮把「探得到/探不到」写下来（有现场时同时抓 load/内存/进程/端口/日志尾巴）；
#   2) 连续失败达到阈值后，对 DSH Web 执行 systemctl restart（它 Restart=always，
#      但"进程活着但事件循环卡住"这种情况 systemd 永远不会管）。
# WorkBuddy 是 fnOS 应用（/vol2/@appcenter/workbuddy），重启要走应用中心，这里只取证不重启。
#
# 退出码永远是 0（cron 里不该因为探活失败而刷错误邮件）。
#
# 测试用法（不碰真服务）：
#   DSH_GUARD_NO_RESTART=1 DSH_PROBE_URL=http://127.0.0.1:39999/ WB_PROBE_URL=http://127.0.0.1:39998/ \
#     KB_PROBE_URL=http://127.0.0.1:39997/ ./scripts/dsh_guard.sh

set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE" || exit 0

LOG="${DSH_GUARD_LOG:-$HERE/logs/dsh_guard.log}"
EV="${DSH_GUARD_EV:-$HERE/logs/hang-evidence.log}"       # 可重定向：测试时不污染真实现场
STATE="${DSH_GUARD_STATE:-$HERE/logs/.dsh_guard_state}"
mkdir -p "$HERE/logs" 2>/dev/null

# 默认探本机：guard 和 DSH 装在同一台 NAS 上；要探别处的 DSH 用 DSH_PROBE_URL 覆盖。
# 2026-12-13 修：DSH 只绑 LAN IP（run-web.sh 的 --host <LAN_IP>），127.0.0.1:18790
# 根本没人监听 → 探活每轮失败，满 3 轮就 TERM 主进程，页面每 2 分钟被踢一次
# （16:xx 起 web.log 27 次启动、.dsh_guard_state 连败 24 轮）。默认改为探 LAN IP。
_dsh_host=$(ip -4 route get 1.1.1.1 2>/dev/null | grep -oP 'src \K[0-9.]+' | head -1)
DSH_PROBE_URL="${DSH_PROBE_URL:-http://${_dsh_host:-127.0.0.1}:18790/}"
WB_PROBE_URL="${WB_PROBE_URL:-http://127.0.0.1:28471/}"
KB_PROBE_URL="${KB_PROBE_URL:-http://127.0.0.1:8765/health}"
TIMEOUT="${DSH_GUARD_TIMEOUT:-8}"
FAIL_THRESHOLD="${DSH_GUARD_FAILS:-3}"      # 2 分钟一轮 → 连挂 3 轮 = 6 分钟才动手
NO_RESTART="${DSH_GUARD_NO_RESTART:-0}"

ts() { date '+%Y-%m-%d %H:%M:%S'; }

# 单实例
exec 9>"$HERE/logs/.dsh_guard.lock" 2>/dev/null || exit 0
flock -n 9 || exit 0

# 日志轮转（>4MB 截一半）
if [ -f "$LOG" ] && [ "$(wc -c <"$LOG" 2>/dev/null || echo 0)" -gt 4194304 ]; then
  tail -c 2097152 "$LOG" >"$LOG.tmp" 2>/dev/null && mv "$LOG.tmp" "$LOG"
fi
if [ -f "$EV" ] && [ "$(wc -c <"$EV" 2>/dev/null || echo 0)" -gt 8388608 ]; then
  tail -c 4194304 "$EV" >"$EV.tmp" 2>/dev/null && mv "$EV.tmp" "$EV"
fi

say() { echo "$(ts) $*" >>"$LOG"; }

# 探活：任何 <500 的 HTTP 状态算活着（401/303 都正常）；超时/连不上/5xx 算失败
probe() { # $1=url
  local code
  code=$(curl -s -o /dev/null -m "$TIMEOUT" -w '%{http_code}' "$1" 2>/dev/null)
  case "$code" in
    2??|3??|4??) return 0 ;;
    *) return 1 ;;
  esac
}

get_fails() { # $1=name  → 当前连续失败次数
  awk -v n="$1" '$1==n{print $2}' "$STATE" 2>/dev/null | tail -1 | grep -E '^[0-9]+$' || echo 0
}

set_fails() { # $1=name $2=count
  local f="$STATE.tmp.$$"
  { [ -f "$STATE" ] && awk -v n="$1" '$1!=n' "$STATE"; echo "$1 $2"; } >"$f" 2>/dev/null && mv "$f" "$STATE"
}

pid_of_port() { # $1=port
  ss -ltnp 2>/dev/null | awk -v p=":$1" '$4 ~ p"$" {print}' | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2
}

dump_evidence() { # $1=name $2=url
  local name="$1" url="$2" port pid
  port=$(echo "$url" | sed -n 's|.*://[^/:]*:\([0-9]*\).*|\1|p')
  pid=$(pid_of_port "$port")
  {
    echo "==================== $(ts) [$name] 连续探活失败 ===================="
    echo "url=$url port=${port:-?} pid=${pid:-?}"
    echo "--- uptime / load"; uptime
    echo "--- memory"; free -m | head -3
    echo "--- swap"; cat /proc/swaps 2>/dev/null | tail -n +2
    echo "--- listening on ${port:-?}"; ss -ltnp 2>/dev/null | grep -E ":${port:-0}\b" || echo '(端口没监听)'
    if [ -n "$pid" ]; then
      echo "--- 进程状态 pid=$pid"; ps -o pid,ppid,nlwp,pcpu,pmem,rss,stat,etime,args -p "$pid" 2>/dev/null | cut -c1-220
      echo "--- 线程状态（前 12）"; ps -L -o tid,pcpu,stat,wchan:24,comm -p "$pid" 2>/dev/null | head -14
      echo "--- 栈（最多 6 层）"; cat /proc/"$pid"/stack 2>/dev/null | head -6
      echo "--- 打开的 fd 数"; ls /proc/"$pid"/fd 2>/dev/null | wc -l
    fi
    echo "--- dmesg 尾部"; dmesg -T 2>/dev/null | tail -8
    echo "--- DSH web.log 尾部"; tail -12 /vol2/@appdata/trim.dsh/app/web.log 2>/dev/null | cut -c1-200
  } >>"$EV" 2>/dev/null
}

check() { # $1=name $2=url $3=restart-unit(可空)
  local name="$1" url="$2" unit="${3:-}" fails
  fails=$(get_fails "$name")
  if probe "$url"; then
    [ "$fails" != "0" ] && say "[RECOVER] $name 恢复（此前连续失败 $fails 轮）"
    set_fails "$name" 0
    return 0
  fi
  fails=$((fails + 1))
  set_fails "$name" "$fails"
  say "[FAIL] $name 探活失败（第 $fails 轮）：$url"
  if [ "$fails" -ge "$FAIL_THRESHOLD" ]; then
    dump_evidence "$name" "$url"
    say "[EVIDENCE] 现场已写入 logs/hang-evidence.log"
    if [ -n "$unit" ] && [ "$NO_RESTART" != "1" ]; then
      # 2026-12-18 修：cron 的 kevin 有免密 sudo（goal-watch 12:57 实证系统级 restart 成功）。
      # 原路径用无权限的 systemctl restart 必然失败，再退回 kill -TERM；而卡死的
      # dsh-web 不响应 TERM，systemd 又不会自动重建（Restart=always 要等主进程退出），
      # 结果从 21:44 卡到次日 12:56 都没自愈（458 轮探活失败）。
      # 这里改成 sudo 直接重启；只有 sudo 也失败时才退回 TERM，并补 KILL 兜底。
      say "[RESTART] sudo -n systemctl restart $unit"
      if sudo -n systemctl restart "$unit" >>"$LOG" 2>&1; then
        :
      else
        _mp=$(systemctl show -p MainPID --value "$unit" 2>/dev/null)
        if [ -n "$_mp" ] && [ "$_mp" != "0" ] && kill -TERM "$_mp" 2>/dev/null; then
          say "[RESTART] sudo 失败，改发 TERM 给主进程 pid=$_mp"
          sleep 10
          if kill -0 "$_mp" 2>/dev/null; then
            kill -KILL "$_mp" 2>/dev/null && say "[RESTART] TERM 无效，改发 KILL pid=$_mp"
          fi
        else
          say "[ERROR] 重启 $unit 失败：sudo 和 TERM pid=${_mp:-?} 都不行"
        fi
      fi
      sleep 8
      if probe "$url"; then say "[RESTART] $unit 重启后探活通过"; set_fails "$name" 0
      else say "[ALERT] $unit 重启后仍探不通，需要人工介入"; fi
    fi
  fi
  return 1
}

date '+%Y-%m-%d %H:%M:%S' >"$HERE/logs/.dsh_guard.heartbeat" 2>/dev/null

BAD=0
check dsh-web "$DSH_PROBE_URL" dsh-web || BAD=1
check workbuddy "$WB_PROBE_URL" "" || BAD=1
check kb-app "$KB_PROBE_URL" "" || BAD=1   # 真正重启由 health_guard.sh 负责，这里只记事实

# 无事发生时也写一行心跳（便于确认调度还活着，又不至于每分钟刷一屏）
if [ "$BAD" = "0" ]; then
  if [ ! -f "$HERE/logs/.dsh_guard_quiet" ] || [ -n "$(find "$HERE/logs/.dsh_guard_quiet" -mmin +180 2>/dev/null)" ]; then
    say "[OK] 探活通过：dsh 18790 / workbuddy 28471 / kb 8765"
    touch "$HERE/logs/.dsh_guard_quiet"
  fi
fi

exit 0
