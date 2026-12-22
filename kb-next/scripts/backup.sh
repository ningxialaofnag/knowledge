#!/usr/bin/env bash
# 知识中枢 kb-next 产品数据备份：目录快照 + sha256 清单。
# 只读取 source，不修改被备份目录；输出到独立快照目录。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
SOURCE="${LANGBOT_DATA_ROOT:-}"
OUT_DIR="${KB_BACKUP_ROOT:-}"
LABEL="product"

usage() {
  cat <<'EOF'
用法: scripts/backup.sh [--source DIR] [--out-dir DIR] [--label NAME]
  --source  要备份的目录（默认 LANGBOT_DATA_ROOT；--source 可用）
  --out-dir 备份输出根（默认 KB_BACKUP_ROOT/product）
  --label   快照标签（默认 product）
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --source) SOURCE="${2:?--source 缺少值}"; shift 2 ;;
    --out-dir) OUT_DIR="${2:?--out-dir 缺少值}"; shift 2 ;;
    --label) LABEL="${2:?--label 缺少值}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ -z "$SOURCE" ]; then
  if [ -d "${ROOT}/../kb-next-dev/langbot-data" ]; then
    SOURCE="${ROOT}/../kb-next-dev/langbot-data"
  else
    echo "找不到备份源：请设置 LANGBOT_DATA_ROOT 或传 --source" >&2
    exit 2
  fi
fi
[ -d "$SOURCE" ] || { echo "备份源不存在: $SOURCE" >&2; exit 2; }
[ -n "$OUT_DIR" ] || OUT_DIR="/vol2/@appdata/trim.knowledgehub/kb-backups/product"
STAMP="$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT_DIR"
# mktemp 原子创建，避免同一秒+同一标签覆盖已有快照
SNAP="$(mktemp -d "${OUT_DIR}/${STAMP}_${LABEL}.XXXXXX")"

# 固定 stage + SQLite 在线备份 + 归档/清单同源：见 scripts/backup_snapshot.py。
"$PYTHON" "$ROOT/scripts/backup_snapshot.py" --source "$SOURCE" --snapshot "$SNAP"
echo "SNAPSHOT $SNAP"
