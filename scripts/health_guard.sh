#!/usr/bin/env bash
# kb-next 主站健康守护：守新智能体 + 旧知识中枢 UI/API；不动旧 worker。
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG="${KB_NEXT_GUARD_LOG:-$ROOT/logs/health_guard.log}"
. "$ROOT/scripts/fnos_appcenter.sh"
mkdir -p "$ROOT/logs"
date '+%Y-%m-%d %H:%M:%S' > "$ROOT/logs/.health_guard.heartbeat" 2>/dev/null || true
WEB_URL="${KB_NEXT_WEB_URL:-http://127.0.0.1:8765/healthz}"
FAIL_FILE="${KB_NEXT_FAIL_FILE:-$ROOT/logs/.web_fail.count}"
LEGACY_WEB_URL="${KB_LEGACY_WEB_URL:-http://127.0.0.1:8770/health}"
LEGACY_API_URL="${KB_LEGACY_API_URL:-http://127.0.0.1:8766/health}"
LEGACY_FAIL_FILE="${KB_LEGACY_FAIL_FILE:-$ROOT/logs/.legacy_fail.count}"
GUARD_LOCK="${KB_NEXT_GUARD_LOCK:-$ROOT/logs/.guard.lock}"
ts() { date '+%Y-%m-%d %H:%M:%S'; }

exec 9>"$GUARD_LOCK"
flock -w 3 9 || exit 0

probe() {
  curl -fsS --max-time 12 "$WEB_URL" 2>/dev/null | grep -q '"code"[[:space:]]*:[[:space:]]*0'
}

legacy_probe() {
  curl -fsS --max-time 8 "$LEGACY_WEB_URL" >/dev/null 2>&1 && \
    curl -fsS --max-time 8 "$LEGACY_API_URL" >/dev/null 2>&1
}

if legacy_probe; then
  rm -f "$LEGACY_FAIL_FILE"
else
  LFAILS=$(cat "$LEGACY_FAIL_FILE" 2>/dev/null || echo 0)
  case "${LFAILS:-0}" in ''|*[!0-9]*) LFAILS=0 ;; esac
  LFAILS=$((LFAILS + 1))
  echo "$LFAILS" > "$LEGACY_FAIL_FILE"
  if [ "$LFAILS" -lt 2 ]; then
    echo "$(ts) [WARN] 旧知识中枢/API 健康检查失败(第${LFAILS}次)，下一轮仍失败才重启" >> "$LOG"
  else
    echo "$(ts) [WARN] 旧知识中枢/API 连续 ${LFAILS} 次失败，重启 kb-api kb-app-legacy" >> "$LOG"
    sudo -n systemctl restart kb-api kb-app-legacy >> "$LOG" 2>&1 || systemctl restart kb-api kb-app-legacy >> "$LOG" 2>&1 || true
    rm -f "$LEGACY_FAIL_FILE"
    for _ in $(seq 1 30); do
      sleep 2
      if legacy_probe; then
        echo "$(ts) [OK] 旧知识中枢/API 已恢复" >> "$LOG"
        break
      fi
    done
  fi
fi

if probe; then
  rm -f "$FAIL_FILE"
else
  FAILS=$(cat "$FAIL_FILE" 2>/dev/null || echo 0)
  case "${FAILS:-0}" in ''|*[!0-9]*) FAILS=0 ;; esac
  FAILS=$((FAILS + 1))
  echo "$FAILS" > "$FAIL_FILE"
  PID="$(systemctl show -p MainPID --value kb-next 2>/dev/null || true)"
  UP=""
  if [ -n "${PID:-}" ] && [ "$PID" != "0" ]; then
    UP="$(ps -o etimes= -p "$PID" 2>/dev/null | tr -d ' ')"
  fi
  if [ -n "${UP:-}" ] && [ "$UP" -lt 120 ] 2>/dev/null; then
    echo "$(ts) [WARN] kb-next 健康检查失败(第${FAILS}次)，启动中(${UP}s)，本轮不重启" >> "$LOG"
  elif [ "$FAILS" -lt 2 ]; then
    echo "$(ts) [WARN] kb-next 健康检查失败(第${FAILS}次)，下一轮仍失败才重启" >> "$LOG"
  else
    echo "$(ts) [WARN] kb-next 连续 ${FAILS} 次健康检查失败，重启 kb-next.service" >> "$LOG"
    sudo -n systemctl restart kb-next >> "$LOG" 2>&1 || systemctl restart kb-next >> "$LOG" 2>&1 || true
    rm -f "$FAIL_FILE"
    for _ in $(seq 1 60); do
      sleep 2
      if probe; then
        echo "$(ts) [OK] kb-next 已恢复" >> "$LOG"
        # 自动重启与手动重启同路径：恢复后让 App Center 回到 running，
        # 避免新开桌面/另一台电脑的“知识中枢”图标消失（S-398）。
        if fnos_appcenter_ensure_running; then
          echo "$(ts) [OK] App Center 状态 running" >> "$LOG"
        else
          RC=$?
          if [ "$RC" -eq 1 ]; then
            echo "$(ts) [WARN] App Center 状态未恢复 running（桌面图标可能不显示）" >> "$LOG"
          fi
        fi
        break
      fi
    done
  fi
fi

# 兜底（S-398）：App Center 可能因任何一次瞬时 S3（包括 systemd 自启/人工
# systemctl）停在 start；每两分钟巡检一次，不在 running 就拉回 running，否则
# 新开飞牛桌面/另一台电脑看不到“知识中枢”图标。
if fnos_appcenter_ensure_running; then
  :
else
  RC=$?
  if [ "$RC" -eq 1 ]; then
    echo "$(ts) [WARN] App Center 状态未恢复 running（桌面图标可能不显示）" >> "$LOG"
  fi
fi

SOCK="${KB_GATEWAY_SOCKET:-/vol2/@appdata/trim.knowledgehub/rag-stack/run/kb.sock}"
if [ ! -S "$SOCK" ]; then
  echo "$(ts) [WARN] 网关 socket 缺失：$SOCK，重启 kb-next-gw.service" >> "$LOG"
  sudo -n systemctl restart kb-next-gw >> "$LOG" 2>&1 || true
fi

USED=$(df -P "$ROOT" 2>/dev/null | tail -1 | awk '{print $5}' | tr -d '%')
if [ "${USED:-0}" -gt 90 ] 2>/dev/null; then
  echo "$(ts) [ALERT] 磁盘使用率${USED}%" >> "$LOG"
fi
