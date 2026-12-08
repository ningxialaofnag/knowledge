#!/usr/bin/env bash
# 知识中枢 卸载脚本（T3.9）
#
#   ./deploy/uninstall.sh            # 停服务，保留数据（知识库/会话/配置都在）
#   ./deploy/uninstall.sh --purge    # 连数据一起删（不可恢复，需二次确认）
#   ./deploy/uninstall.sh --purge --yes
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"
PURGE=0
YES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --purge) PURGE=1 ;;
    --yes|-y) YES=1 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 1 ;;
  esac
  shift
done

echo "[uninstall] 移除定时任务（自愈/台账/开机自启）"
if [ -x deploy/cron.sh ]; then
  bash deploy/cron.sh remove || true
else
  echo "[uninstall] deploy/cron.sh 不在，跳过（手工条目请自查 crontab -l）"
fi

echo "[uninstall] 停止服务"
if [ -f logs/app.pid ]; then
  p="$(cat logs/app.pid 2>/dev/null || true)"
  if [ -n "${p:-}" ] && ps -p "$p" >/dev/null 2>&1; then
    kill "$p" 2>/dev/null || true
    sleep 3
    ps -p "$p" >/dev/null 2>&1 && kill -9 "$p" 2>/dev/null || true
  fi
  rm -f logs/app.pid
fi
[ -x channels/channel.sh ] && channels/channel.sh stop >/dev/null 2>&1 || true
# systemd 装过的话一并停掉（没有也不报错）
systemctl stop kb-stack kb-channel 2>/dev/null || true

if [ "$PURGE" = 0 ]; then
  cat <<EOF
[uninstall] 已停止。数据保留在：
  data/     知识库、会话、知识页
  .env      配置（含登录密码、模型 Key）
  sources/  原始资料
如需彻底删除： ./deploy/uninstall.sh --purge
如需重新启用： ./restart_app.sh
EOF
  exit 0
fi

if [ "$YES" = 0 ]; then
  echo "将删除 data/ sources/ inbox/ logs/ venv/ 以及 .env，且不可恢复。"
  read -r -p "确认请输入 DELETE：" ans || true
  [ "$ans" = "DELETE" ] || { echo "已取消"; exit 1; }
fi

tar czf "backups/purge-$(date '+%Y%m%d_%H%M%S').tar.gz" .env logs/app.log 2>/dev/null || true
rm -rf data sources inbox logs venv .env exports shots run
echo "[uninstall] 已删除数据。代码目录保留在 $HERE，可直接删整个目录。"
