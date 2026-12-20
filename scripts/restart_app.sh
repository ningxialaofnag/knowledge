#!/usr/bin/env bash
# kb-next 主站重启（systemd 托管）；不触碰旧 worker。
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG="${KB_NEXT_RESTART_LOG:-$ROOT/logs/restart.log}"
. "$ROOT/scripts/fnos_appcenter.sh"
mkdir -p "$ROOT/logs"
REASON="${1:-manual}"
ts() { date '+%Y-%m-%d %H:%M:%S'; }
echo "$(ts) [START] 原因=${REASON}" >> "$LOG"
if sudo -n systemctl restart kb-next >> "$LOG" 2>&1 || systemctl restart kb-next >> "$LOG" 2>&1; then
  for _ in $(seq 1 60); do
    if curl -fsS --max-time 5 http://127.0.0.1:8765/healthz 2>/dev/null | grep -q '"code"[[:space:]]*:[[:space:]]*0'; then
      echo "$(ts) [OK] kb-next 重启完成 原因=${REASON}" >> "$LOG"
      # 直接 systemctl restart 可能被 App Center 探活撞上，状态落到 start；不恢复
      # 会让新登录的飞牛桌面看不到“知识中枢”图标（2026-12-20 S-398）。
      if fnos_appcenter_ensure_running; then
        echo "$(ts) [OK] App Center 状态 running 原因=${REASON}" >> "$LOG"
      else
        RC=$?
        if [ "$RC" -eq 1 ]; then
          echo "$(ts) [WARN] App Center 状态未恢复 running（桌面图标可能不显示）原因=${REASON}" >> "$LOG"
        fi
      fi
      exit 0
    fi
    sleep 2
  done
  echo "$(ts) [ERROR] 重启后健康检查失败 原因=${REASON}" >> "$LOG"
  exit 1
fi
echo "$(ts) [ERROR] systemctl restart 失败 原因=${REASON}" >> "$LOG"
exit 1
