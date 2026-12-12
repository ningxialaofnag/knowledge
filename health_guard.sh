#!/bin/bash
# memory-wiki 健康守护 - 自愈 + 日志轮转 + 磁盘告警
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 1
# 端口/数据目录一律从 env.sh 取（它读入 .env）。以前这里写死 8765/8766，
# 换端口安装后守护会一直探一个不存在的服务，把好好的进程反复重启。
. "$HERE/env.sh" 2>/dev/null || true
LOG="${RAG_GUARD_LOG:-logs/guard.log}"
mkdir -p logs
ts() { date '+%Y-%m-%d %H:%M:%S'; }
# systemd 接管后（kb-app/kb-api/kb-gw 各一个 unit），本守护只负责「发现 + 告警 + 采样」，
# 不再自行拉起进程 —— 否则会和 systemd 抢着起同一个服务，又长出孤儿进程。
# 需要恢复旧行为（cron 独管）时：RAG_GUARD_NO_RESTART=0
NO_RESTART="${RAG_GUARD_NO_RESTART:-0}"
# 心跳: 每轮都写(即使无事发生)。doctor.py 靠它判断调度是否还活着
date '+%Y-%m-%d %H:%M:%S' > logs/.health_guard.heartbeat 2>/dev/null

# 维护窗口: 存在 data/.maintenance 时暂停自愈。
# 人工重启/重建索引期间若被守护强行拉起, 会和操作抢内存并互相打断。
if [ -f "${KB_DATA_DIR:-data}/.maintenance" ]; then
  echo "$(ts) [SKIP] 维护窗口(${KB_DATA_DIR:-data}/.maintenance), 本轮自愈暂停" >> "$LOG"
  exit 0
fi

# 防止多个守护进程并发重启
# 注意：这个锁曾经被「顺手启动的守护进程」永久占住 —— kb_gateway_start.sh 里
# `nohup python3 kb_gateway.py &` 继承了 fd 9，网关不死，锁就不放，之后每一轮
# 守护都在这里静默 exit 0，自愈等于关掉了。修法三条：
#   1) 给所有会起子进程的调用显式关掉 9（tests/test_health_fast.py 有静态检查盯着）
#   2) 锁被占时把「谁占着」写进日志（10 分钟内只写一次，避免刷屏）
#   3) 等 3 秒而不是立刻放弃 —— 上一轮守护收尾、子进程刚退出这类几十毫秒的空档
#      （2026-12-05 18:03 实测撞到过一次）不该白丢一整轮 2 分钟
GUARD_LOCK="${RAG_GUARD_LOCK:-logs/.guard.lock}"
exec 9>"$GUARD_LOCK"
if ! flock -w 3 9; then
  MARK="${GUARD_LOCK}.warn"
  NOW=$(date +%s)
  LAST=$(stat -c %Y "$MARK" 2>/dev/null || echo 0)
  if [ $((NOW - LAST)) -gt 600 ]; then
    HOLDER=$(./venv/bin/python guard_lock_info.py "$GUARD_LOCK" 9>&- 2>/dev/null || true)
    case "${HOLDER:-}" in
      *health_guard*) echo "$(ts) [SKIP] 上一轮守护还在跑，本轮跳过" >> "$LOG" ;;
      '')             echo "$(ts) [ALERT] 守护锁被占且查不到持有者，本轮跳过（自愈可能已失效）" >> "$LOG" ;;
      *)              echo "$(ts) [ALERT] 守护锁被非守护进程占住：${HOLDER}（自愈已被跳过，检查 fd 继承）" >> "$LOG" ;;
    esac
    touch "$MARK"
  fi
  exit 0
fi

# 1. 主站(8765 app.py)守护
# 两道防线，避免「慢一次就当挂了」：
#   a) 探活超时放宽到 12s（冷启动/索引重载时 /health 曾要 2-4.6s）
#   b) 连续 2 次失败才重启（每 2 分钟一轮，等于给 4 分钟的容错窗口）
#   c) 进程刚起 120s 内只告警不重启（冷启动实测 20-60s，期间端口本来就不通）
# 2026-12-05 之前是「5s 超时 + 一次失败就重启」，guard.log 里 19 次误报，
# 每次都白跑一遍 run_app.sh；真出故障时反而容易被日志淹没。
# 探活地址/超时可用环境变量覆盖：测试时把地址指到关着的端口，就能验「两次才算故障」
# 而不必真把服务弄挂。
WEB_URL="${RAG_WEB_URL:-${KB_WEB_URL:-http://127.0.0.1:${RAG_PORT:-8765}/health}}"
WEB_TIMEOUT="${RAG_WEB_TIMEOUT:-12}"
WEB_FAIL_FILE="${RAG_WEB_FAIL_FILE:-logs/.web_fail.count}"
WEB_PIDFILE="${RAG_WEB_PIDFILE:-logs/app.pid}"
WEB_RESTART_CMD="${RAG_WEB_RESTART_CMD:-./run_app.sh}"
# 正在进行的对话轮次（agent/runtime.py 起止时写/删标记）。
# 只看 30 分钟内的标记：真有进程僵死时，标记也会跟着超期，守护照常接管。
active_runs() {
  local d="${KB_DATA_DIR:-data}/agent/.runs" f now
  [ -d "$d" ] || return 0
  now=$(date +%s)
  for f in "$d"/*; do
    [ -e "$f" ] || continue
    if [ $((now - $(stat -c %Y "$f" 2>/dev/null || echo 0))) -lt 1800 ]; then
      printf '%s\n' "$(basename "$f")"
    fi
  done
}

probe_web() {
  curl -fsS --max-time "$WEB_TIMEOUT" "$WEB_URL" 2>/dev/null \
    | grep -q '"status"[[:space:]]*:[[:space:]]*"ok"'
}
web_uptime_s() {
  local p a
  p=$(cat "$WEB_PIDFILE" 2>/dev/null || true)
  [ -n "${p:-}" ] || { echo ''; return; }
  ps -p "$p" >/dev/null 2>&1 || { echo ''; return; }
  a=$(ps -o etimes= -p "$p" 2>/dev/null | tr -d ' ')
  echo "${a:-}"
}

if probe_web; then
  rm -f "$WEB_FAIL_FILE"
else
  FAILS=$(cat "$WEB_FAIL_FILE" 2>/dev/null || echo 0)
  case "${FAILS:-0}" in ''|*[!0-9]*) FAILS=0 ;; esac
  FAILS=$((FAILS + 1))
  echo "$FAILS" > "$WEB_FAIL_FILE"
  UP=$(web_uptime_s)
  if [ -n "${UP:-}" ] && [ "$UP" -lt 120 ] 2>/dev/null; then
    # 启动中：跳过重启，但继续往下走（采样/轮转/通道守护照常），别整轮吞掉
    echo "$(ts) [WARN] 主站健康检查失败(第${FAILS}次), 但进程仅运行 ${UP}s, 判定为启动中, 不重启" >> "$LOG"
  elif [ "$FAILS" -lt 2 ]; then
    echo "$(ts) [WARN] 主站健康检查失败(第${FAILS}次/${WEB_TIMEOUT}s 超时), 下一轮仍失败才重启" >> "$LOG"
  elif [ -n "$(active_runs)" ]; then
    # 有对话正在跑（一份长文档要串行写 4-8 分钟）：探活超时多半是被长任务占住，
    # 这时候重启等于把用户刚写了 8 分钟的稿子删掉。只记日志，不动进程。
    echo "$(ts) [SKIP] 主站探活失败，但有对话在跑（$(active_runs | tr '\n' ' ')），本轮不重启" >> "$LOG"
  elif [ "$NO_RESTART" = "1" ]; then
    echo "$(ts) [WARN] 主站连续 ${FAILS} 次无响应；systemd 负责拉起，本轮仅告警" >> "$LOG"
  else
    echo "$(ts) [WARN] 主站连续 ${FAILS} 次无响应, 重启 app.py..." >> "$LOG"
    # 现场留存（T4.2 的「断线原因」）：真挂的那一刻，traceback / OOM kill /
    # 探活返回码只在接下来几十秒里存在。14 天后回看时 app.log 早被 log_rotate
    # 轮转掉，台账里就只剩一句「进程号变了」——原因永远查不出来。
    # 加 timeout：抄现场不能拖慢救服务（最坏 15 秒也要放行重启）。
    INCIDENT_DIR="${RAG_INCIDENT_DIR:-${KB_DATA_DIR:-data}/stability/incidents}"
    timeout 15 ./venv/bin/python tools/incident.py capture --reason web-unresponsive \
      --fails "$FAILS" --out "$INCIDENT_DIR" 9>&- >> "$LOG" 2>&1 || true
    if $WEB_RESTART_CMD 9>&- >> "$LOG" 2>&1; then
      rm -f "$WEB_FAIL_FILE"
      # 带 pid 与「已运行秒数」：run_app.sh 发现「已经好了」时不会真重启，
      # 只写「已恢复」会让事后误判成「守护拉起」（2026-12-05 16:52 那次就是这样）。
      NEWUP=$(web_uptime_s)
      echo "$(ts) [OK] 主站已恢复 pid=$(cat "$WEB_PIDFILE" 2>/dev/null || echo '?') 已运行${NEWUP:-?}s" >> "$LOG"
    else
      echo "$(ts) [ERROR] 主站重启失败" >> "$LOG"
    fi
  fi
fi

# 测试用出口：只验第 1 段逻辑，跑完就退（生产不设这个变量）
if [ "${RAG_GUARD_ONLY_WEB:-0}" = "1" ]; then
  exit 0
fi

# 2. API服务守护(RAG_API_PORT)
# 测试钩子：RAG_GUARD_SKIP_DAEMONS=1 时跳过所有「会拉起常驻进程」的动作，
# 好让测试能在不碰真服务的前提下验采样/日志逻辑。
#
# 2026-12-05（T4.1 预演）：这段原来是「探一次失败 → kill → 起 → 睡 12 秒 →
# 探一次」。在比本机慢的机器上（朋友的 NAS、首次启动、模型冷加载）12 秒根本
# 不够，于是每 2 分钟杀掉一个正在加载的 API 再起一个 —— 永远就绪不了，日志里
# 只有一行行「API服务重启失败」。和主站那条「进程刚起 120s 内只告警不重启」
# 是同一个道理，这里补上同样的宽限：PID 活着且启动不满 180 秒就只告警，
# 真重启时也不再赌 12 秒，而是最多等 90 秒。
if [ "${RAG_GUARD_SKIP_DAEMONS:-0}" != "1" ]; then
API_URL="${KB_API_URL:-http://127.0.0.1:${RAG_API_PORT:-8766}}/health"
API_PIDFILE="${RAG_API_PIDFILE:-logs/api.pid}"
API_CMD="${RAG_GUARD_API_CMD:-./venv/bin/python api_server.py}"
api_uptime_s() {
  local p a
  p=$(cat "$API_PIDFILE" 2>/dev/null || true)
  [ -n "${p:-}" ] || { echo ''; return; }
  ps -p "$p" >/dev/null 2>&1 || { echo ''; return; }
  a=$(ps -o etimes= -p "$p" 2>/dev/null | tr -d ' ')
  echo "${a:-}"
}
if ! curl -fsS --max-time 5 "$API_URL" >/dev/null 2>&1; then
  UP_API=$(api_uptime_s)
  if [ -n "${UP_API:-}" ] && [ "$UP_API" -lt 180 ] 2>/dev/null; then
    echo "$(ts) [WARN] API服务还在启动(已运行 ${UP_API}s)，本轮不重启" >> "$LOG"
  elif [ "$NO_RESTART" = "1" ]; then
    echo "$(ts) [WARN] API服务无响应；systemd 负责拉起，本轮仅告警" >> "$LOG"
  else
    echo "$(ts) [WARN] API服务无响应, 重启中..." >> "$LOG"
    kb_kill_local api_server.py 9>&- >/dev/null 2>&1 || true
    sleep 2
    setsid bash -c "exec 9>&-; exec $API_CMD" >> logs/api.log 2>&1 < /dev/null &
    for _ in $(seq 1 45); do
      sleep 2
      curl -fsS --max-time 5 "$API_URL" >/dev/null 2>&1 && break
    done
    if curl -fsS --max-time 5 "$API_URL" >/dev/null 2>&1; then
      echo "$(ts) [OK] API服务已恢复" >> "$LOG"
    else
      echo "$(ts) [ERROR] API服务重启失败（已等 90s，看 logs/api.log）" >> "$LOG"
    fi
  fi
fi
fi

# 测试用出口：只验 API 这一段
if [ "${RAG_GUARD_ONLY_API:-0}" = "1" ]; then
  exit 0
fi

# 3. 磁盘检查告警
USED=$(df -P "$HERE" 2>/dev/null | tail -1 | awk '{print $5}' | tr -d '%')
if [ "${USED:-0}" -gt 90 ]; then
  echo "$(ts) [ALERT] 磁盘使用率${USED}%" >> "$LOG"
fi

# 4. 日志轮转(滚动保留, 不直接清空)
./venv/bin/python log_rotate.py 9>&- >/dev/null 2>&1 || true

# 5. 稳定性采样(每分钟): 记录健康状态/RSS, 供 24h 运行观察与内存排查
# 这个日志是 T4.2 报表里「断线原因」的第一手材料，所以「启动中」绝不能写成 [DOWN]：
# 冷启动 20-60s 内端口本来就不通，写成 DOWN 会让 14 天报表把每次升级都算成一次断线。
STAB_LOG="${RAG_STAB_LOG:-logs/stability.log}"
H=$(curl -fsS --max-time "$WEB_TIMEOUT" "$WEB_URL" 2>/dev/null || echo '')
RSS=$(printf '%s' "$H" | sed -n 's/.*"rss_mb":\([0-9]*\).*/\1/p')
NODES=$(printf '%s' "$H" | sed -n 's/.*"nodes":\([0-9]*\).*/\1/p')
DOCS=$(printf '%s' "$H" | sed -n 's/.*"docs":\([0-9]*\).*/\1/p')
if [ -n "$H" ]; then
  echo "$(ts) [HEALTH] docs=${DOCS:-?} nodes=${NODES:-?} rss=${RSS:-?}MB" >> "$STAB_LOG"
  if [ -n "$RSS" ] && [ "$RSS" -gt 8192 ] 2>/dev/null; then
    echo "$(ts) [ALERT] 主站 RSS ${RSS}MB 超过 8GB, 建议重启" >> "$STAB_LOG"
  fi
  # 内存硬保险: RSS 超过 7.8GB 时主动重启(冷启动读缓存约 10-20s)。
  # 宁可短暂不可用, 也不要被系统 OOM 杀掉导致长时间黑洞。
  if [ -n "$RSS" ] && [ "$RSS" -gt 7800 ] 2>/dev/null; then
    echo "$(ts) [ALERT] 主站 RSS ${RSS}MB 过高, 主动重启回收" >> "$LOG"
    # 2026-12-06：systemd 接管后必须走 systemctl。以前这里无条件调 restart_app.sh，
    # 会在 systemd 已经管着 kb-app 的情况下再 fork 一个 app.py 抢 8765，
    # 于是 systemd 无限重启、页面时好时坏。NO_RESTART=1 时只交回 systemd。
    if [ "$NO_RESTART" = "1" ]; then
      systemctl restart kb-app >> "$LOG" 2>&1 || true
    else
      ./restart_app.sh "rss-${RSS}mb" 9>&- >> "$LOG" 2>&1 || true
    fi
    exit 0
  fi
else
  UP5=$(web_uptime_s)
  if [ -n "${UP5:-}" ] && [ "$UP5" -lt 120 ] 2>/dev/null; then
    echo "$(ts) [START] 主站启动中(已 ${UP5}s)，本轮采样跳过（不算断线）" >> "$STAB_LOG"
  else
    echo "$(ts) [DOWN] 主站健康检查失败" >> "$STAB_LOG"
  fi
fi

# 5.4 量具自检: 稳定性台账还在进点吗
# T4.2 的 14 天结论全押在 data/stability/*.jsonl 上，而 cron 里那条 --sample
# 一旦失效（crontab 被清、venv 坏了、路径变了），它不会写任何日志 —— 报表自己
# 也看不出来：漏采只比「样本与样本之间」的间隔，末尾的空白从来不算。
# 这里每 2 分钟看一眼最新样本文件的 mtime，停更 30 分钟就把 [ALERT] 写进
# stability.log（报表会把它归成「台账停更」，判定降为数据不足）。
# 节流：同一故障 30 分钟只写一条，恢复进点就清标记。
STAB_DIR_PATH="${RAG_STAB_DIR:-${KB_DATA_DIR:-data}/stability}"
STALE_WARN="${RAG_STAB_STALE_WARN:-logs/.stab_stale.warn}"
NEWEST_STAB=$(ls -t "$STAB_DIR_PATH"/*.jsonl 2>/dev/null | head -1 || true)
STAB_AGE=-1
if [ -n "${NEWEST_STAB:-}" ]; then
  STAB_MT=$(stat -c %Y "$NEWEST_STAB" 2>/dev/null || echo 0)
  STAB_AGE=$(( $(date +%s) - STAB_MT ))
fi
if [ "$STAB_AGE" -lt 0 ] || [ "$STAB_AGE" -gt 1800 ]; then
  NOWS=$(date +%s)
  LASTW=$(stat -c %Y "$STALE_WARN" 2>/dev/null || echo 0)
  if [ $((NOWS - LASTW)) -gt 1800 ]; then
    if [ "$STAB_AGE" -lt 0 ]; then
      echo "$(ts) [ALERT] 采样台账不存在（${STAB_DIR_PATH}/*.jsonl），T4.2 没在采集；查 crontab 里的 stability.py --sample" >> "$STAB_LOG"
    else
      echo "$(ts) [ALERT] 采样台账停更 $((STAB_AGE / 60)) 分钟（最新 ${NEWEST_STAB}），T4.2 结论不可信；查 crontab 里的 stability.py --sample" >> "$STAB_LOG"
    fi
    touch "$STALE_WARN" 2>/dev/null || true
  fi
elif [ -f "$STALE_WARN" ]; then
  rm -f "$STALE_WARN"
fi

# 5.4c 体检自己有没有在跑
#      doctor.py 由 cron 每 30 分钟跑一次，体检里那些「坏了没人知道」的检查全押在它身上。
#      它要是挂了（cron 被清、venv 坏了、脚本语法错），**没有任何东西会报警** ——
#      因为报警的活儿本来归它干。这条是第二双眼睛：体检结论文件超过 2 小时没更新
#      就往守护日志写 [ALERT]（30 分钟节流一次，恢复后清标记）。
#      doctor.py --brief 每轮都会重写 data/doctor_last.json，所以 mtime 就是它的心跳。
DOC_LAST="${RAG_DOCTOR_LAST:-data/doctor_last.json}"
DOC_STALE_MARK="${RAG_DOCTOR_STALE_MARK:-logs/.doctor_stale.warn}"
DOC_AGE=999999
if [ -f "$DOC_LAST" ]; then
  DOC_MT=$(stat -c %Y "$DOC_LAST" 2>/dev/null || echo 0)
  [ "$DOC_MT" -gt 0 ] && DOC_AGE=$(( $(date +%s) - DOC_MT ))
fi
if [ "$DOC_AGE" -gt "${RAG_DOCTOR_STALE_MIN:-7200}" ]; then
  NOWD=$(date +%s)
  LASTD=$(stat -c %Y "$DOC_STALE_MARK" 2>/dev/null || echo 0)
  if [ $((NOWD - LASTD)) -gt 1800 ]; then
    if [ "$DOC_AGE" -ge 999999 ]; then
      echo "$(ts) [ALERT] 体检从没跑过（${DOC_LAST} 不存在）：cron 里 doctor.py --brief 那条没生效，看护等于闭着眼" >> "$LOG"
    else
      echo "$(ts) [ALERT] 体检停摆 $((DOC_AGE / 60)) 分钟（${DOC_LAST} 没再更新）：cron 里 doctor.py --brief 那条可能没在跑，看护等于闭着眼" >> "$LOG"
    fi
    touch "$DOC_STALE_MARK" 2>/dev/null || true
  fi
elif [ -f "$DOC_STALE_MARK" ]; then
  rm -f "$DOC_STALE_MARK"
fi

# 5.4b 故障现场功能的上线标记
# 报表会数「有几次计划外中断没留下现场」。功能上线之前的那几次本来就不可能
# 留下现场，把它们一起算，交付物上就会挂一条跟 T4.2 无关、又永远消不掉的
# 告警 —— 和「每日 06:00 刷新把最长运行告警天天点亮」是同一个错。
# 守护每 2 分钟跑一次，所以这个标记的时间就是功能真的开始生效的时刻。
INCIDENT_DIR_PATH="${RAG_INCIDENT_DIR:-$STAB_DIR_PATH/incidents}"
if [ ! -f "$INCIDENT_DIR_PATH/.enabled_since" ]; then
  mkdir -p "$INCIDENT_DIR_PATH" 2>/dev/null || true
  date +%s > "$INCIDENT_DIR_PATH/.enabled_since" 2>/dev/null || true
fi

# 5.5 飞牛网关桥守护（/app/trim.knowledgehub 入口）
#     这个脚本里会 nohup 起常驻的 kb_gateway.py —— fd 9 必须在这里就关掉。
#     里面的 `nohup ... 9>&-` 只保护那一个进程，脚本自身和它的中间子进程
#     （探测用的 python heredoc、sleep）仍会继承锁；本机 18:03 就因此出现过
#     「守护刚退出、锁还被占几十秒」的瞬时空档。所以整条调用也关 9。
[ "${RAG_GUARD_SKIP_DAEMONS:-0}" = "1" ] || [ "$NO_RESTART" = "1" ] || \
  "$HERE/kb_gateway_start.sh" 9>&- >> "$LOG" 2>&1 || true

# 5.8 IM 通道守护（T3.6/T3.7）：通道进程挂了自动拉起，微信掉线/发件积压告警
#     告警出口用 KB_ALERT_WEBHOOK（企微/钉钉群机器人）或 KB_ALERT_CMD，见 channels/watchdog.py
[ "${RAG_GUARD_SKIP_DAEMONS:-0}" = "1" ] || \
  ./venv/bin/python channels/watchdog.py 9>&- >> logs/channel_guard.log 2>&1 || true

# 6. 清理崩溃遗留的 PID 文件
for f in logs/app.pid; do
  if [ -f "$f" ]; then
    P=$(cat "$f" 2>/dev/null || true)
    if [ -n "${P:-}" ] && ! ps -p "$P" >/dev/null 2>&1; then
      rm -f "$f"
    fi
  fi
done
