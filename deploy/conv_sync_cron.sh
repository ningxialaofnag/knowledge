#!/bin/bash
# deploy/conv_sync_cron.sh — 飞牛应用中心版的「对话记录自动同步」cron 入口。
#
# 为什么需要它：设置页承诺「对话自动同步 / 每 N 分钟」，但 FPK 只登记了开机自启，
# 没有周期任务，DSH / WorkBuddy / 豆包就只在手动点「立即同步」时更新。
# 本脚本由 kb-agent 的 crontab 每分钟调起，dsh_conv_sync.py 自己按
# conversation.auto_sync 与 sync_interval_min 判断是否真正执行（默认每 30 分钟一轮）。
#
# 应用中心布局固定为 /var/apps/kb-agent：
#   etc -> @appconf/kb-agent、var -> @appdata/kb-agent、target -> @appcenter/kb-agent。
# 用符号链接而不是 /vol1 写死，存储卷在 /vol2 时也能工作。
set -u
APP="/var/apps/kb-agent"
ENVF="$APP/etc/kb-agent.env"
[ -f "$ENVF" ] || { echo "缺少应用配置：$ENVF" >&2; exit 1; }
set -a
. "$ENVF"
set +a

# 包用户没有可用的 /home 时，ssh known_hosts 与 pip/uv 缓存都要落在包自己的数据目录。
export HOME="$APP/var/home"
export XDG_CACHE_HOME="$APP/var/cache"
export PIP_CACHE_DIR="$APP/var/cache/pip"
export UV_CACHE_DIR="$APP/var/cache/uv"
export TMPDIR="$APP/var/tmp"
mkdir -p "$HOME" "$XDG_CACHE_HOME" "$TMPDIR"

PY="$APP/var/venv/bin/python"
[ -x "$PY" ] || PY="$APP/target/kb/venv/bin/python"
[ -x "$PY" ] || { echo "找不到 Python：$PY" >&2; exit 1; }
mkdir -p "$APP/var/logs"
exec "$PY" "$APP/target/kb/dsh_conv_sync.py" --quiet >> "$APP/var/logs/conv_sync.log" 2>&1
