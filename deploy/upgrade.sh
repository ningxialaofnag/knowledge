#!/usr/bin/env bash
# 知识中枢 升级脚本（T3.9）
#
#   ./deploy/upgrade.sh --from /path/to/new/rag-stack     # 用新代码目录覆盖升级
#   ./deploy/upgrade.sh --from ... --no-restart          # 只换代码，不重启
#
# 规则：
#   - 只替换代码，data/ sources/ inbox/ .env models/ 一律不动；
#   - 升级前把当前代码打成 backups/code-<时间>.tar.gz，升级失败自动回滚；
#   - 依赖有变化才重装（比对 requirements 的 sha1）。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"
FROM=""
RESTART=1
while [ $# -gt 0 ]; do
  case "$1" in
    --from)       FROM="${2:-}"; shift ;;
    --no-restart) RESTART=0 ;;
    -h|--help)    sed -n '2,11p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 1 ;;
  esac
  shift
done

[ -n "$FROM" ] || { echo "用法: $0 --from <新版代码目录>" >&2; exit 1; }
FROM="$(cd "$FROM" && pwd)"
[ -f "$FROM/app.py" ] || { echo "$FROM 不像 rag-stack（缺 app.py）" >&2; exit 1; }

set -a
[ -f .env ] && . ./.env
set +a
PORT="${RAG_PORT:-8765}"
TS="$(date '+%Y%m%d_%H%M%S')"
BACKUP="backups/code-${TS}.tar.gz"
mkdir -p backups

stop_app() {
  local p
  p="$(cat logs/app.pid 2>/dev/null || true)"
  if [ -n "${p:-}" ] && ps -p "$p" >/dev/null 2>&1; then
    kill "$p" 2>/dev/null || true
    for _ in $(seq 1 20); do sleep 1; ps -p "$p" >/dev/null 2>&1 || break; done
    ps -p "$p" >/dev/null 2>&1 && kill -9 "$p" 2>/dev/null || true
  fi
  rm -f logs/app.pid
  [ -x channels/channel.sh ] && channels/channel.sh stop >/dev/null 2>&1 || true
}

echo "[upgrade] 1/6 停止服务"
stop_app

echo "[upgrade] 2/6 备份当前代码 -> $BACKUP"
tar czf "$BACKUP" \
  --exclude='./data' --exclude='./sources' --exclude='./inbox' \
  --exclude='./venv' --exclude='./models' --exclude='./logs' \
  --exclude='./backups' --exclude='./.git' --exclude='./exports' \
  --exclude='./shots' --exclude='./__pycache__' --exclude='./deploy/.build' \
  . 2>/dev/null || true

REQ_OLD="$(sha1sum deploy/requirements-server.txt 2>/dev/null | cut -d' ' -f1 || true)"

echo "[upgrade] 3/6 覆盖代码"
rsync -a --delete \
  --exclude='.git' --exclude='venv' --exclude='data' --exclude='logs' \
  --exclude='sources' --exclude='inbox' --exclude='backups' --exclude='exports' \
  --exclude='shots' --exclude='attic' --exclude='run' --exclude='models' \
  --exclude='__pycache__' --exclude='*.pyc' --exclude='.env' \
  --exclude='dist' --exclude='deploy/.build' --exclude='deploy/fpk' \
  "$FROM/" "$HERE/"

REQ_NEW="$(sha1sum deploy/requirements-server.txt 2>/dev/null | cut -d' ' -f1 || true)"
if [ "$REQ_OLD" != "$REQ_NEW" ] || [ ! -x venv/bin/python ]; then
  echo "[upgrade] 4/6 依赖有变化，安装依赖"
  ./venv/bin/python -m pip install -q -r deploy/requirements-server.txt || {
    echo "[upgrade] 依赖安装失败，回滚代码" >&2
    tar xzf "$BACKUP" -C "$HERE" && echo "[upgrade] 已回滚到 $BACKUP；依赖请手动处理" >&2
    exit 1
  }
else
  echo "[upgrade] 4/6 依赖无变化，跳过"
fi

if [ "$RESTART" = 1 ]; then
  echo "[upgrade] 5/6 启动新版"
  if ! bash run_app.sh; then
    echo "[upgrade] 新版启动失败，回滚到 $BACKUP" >&2
    stop_app
    tar xzf "$BACKUP" -C "$HERE"
    bash run_app.sh || true
    echo "[upgrade] 已回滚并重启旧版" >&2
    exit 1
  fi
else
  echo "[upgrade] 5/6 跳过重启（--no-restart）"
fi

# 老版本没有登记定时任务（ADR-57），升级是除了「新装」之外唯一的补救点
if [ -x deploy/cron.sh ]; then
  echo "[upgrade] 补登记定时任务（自愈/台账/开机自启，幂等）"
  bash deploy/cron.sh install || echo "[upgrade] 定时任务登记失败（不影响使用）：手动跑 ./deploy/cron.sh install"
fi

echo "[upgrade] 6/6 升级完成：http://127.0.0.1:${PORT}/agent"
echo "[upgrade] 备份保留在 $BACKUP（确认无误后可删）"
