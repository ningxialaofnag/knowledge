#!/bin/bash
# 飞牛桌面入口自愈（2026-12-07 06:00 事故后补）
# 背景：应用中心把健康检查失败的第三方应用状态改成 start（启动中）后不会自己恢复，
#      桌面按 status 过滤，图标就消失。服务本身可能一直好好的。
# 动作：每 10 分钟对一次 appcenter 状态；服务健康而状态不是 running 时，start 一次把状态机走完。
# 边界：只修「状态卡住」；服务真死了交给 systemd Restart=always 和 health_guard，这里不动。
set -u
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
. ./env.sh 2>/dev/null || true
LOG="${KB_ENTRY_LOG:-logs/entry_health.log}"
mkdir -p logs
ts(){ date '+%Y-%m-%d %H:%M:%S'; }
APP=trim.knowledgehub
CLI=/usr/trim/bin/appcenter-cli

STATUS=$(sudo -n "$CLI" status "$APP" 2>/dev/null | tr -d '[:space:]')
[ "$STATUS" = "running" ] && exit 0
[ -z "$STATUS" ] && exit 0

# 服务活着才修状态；服务不健康就不碰（避免 start 打断 systemd 的恢复流程）
curl -fsS --max-time 4 "${KB_WEB_URL:-http://127.0.0.1:${RAG_PORT:-8765}/health}" >/dev/null 2>&1 || exit 0

echo "$(ts) [FIX] appcenter status=${STATUS}，服务健康 → start" >> "$LOG"
sudo -n "$CLI" start "$APP" >> "$LOG" 2>&1
NEW=$(sudo -n "$CLI" status "$APP" 2>/dev/null | tr -d '[:space:]')
echo "$(ts) [DONE] status=${NEW:-unknown}" >> "$LOG"
