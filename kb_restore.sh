#!/bin/bash
# 知识中枢恢复 —— 从 kb_backup.sh 的快照还原。
#
# 用法:
#   ./kb_restore.sh --list                       列出所有快照
#   ./kb_restore.sh --where                      打印「从哪恢复、恢复到哪」
#   ./kb_restore.sh --check <快照名>             只校验该快照是否可用
#   ./kb_restore.sh <快照名> <目标目录>           还原到指定目录（推荐：先看，再决定）
#   ./kb_restore.sh <快照名> --inplace           原地还原（会先停服务；当前数据改名留档）
#   ./kb_restore.sh <快照名> --inplace --yes     不问确认（脚本里用）
#   ./kb_restore.sh <快照名> --inplace --with-config
#                                                连配置（.env / kb-agent.env）一起放回，旧的存成 .bak-时间
#
# 为什么有这些选项：2026-12-05 自查发现旧版按「脚本旁边的 data/」还原。
# 应用中心版代码在 target/、数据在 var/，于是它把快照倒进 target/data，
# 看起来「完成」，真实知识库一个字节没动 —— 恢复了个寂寞，而且没人会立刻发现。
# 现在还原目标同样从 env.sh（唯一配置源）取，和备份、和服务本身用同一套路径。
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 1
if [ -f ./env.sh ]; then
  # shellcheck disable=SC1091
  . ./env.sh >/dev/null 2>&1 || true
fi

ROOT_KB="${KB_ROOT:-$HERE}"
DATA_DIR="${KB_DATA_DIR:-${RAG_DATA_DIR:-$ROOT_KB/data}}"
SOURCES_DIR="${KB_SOURCES_DIR:-${RAG_SOURCES_DIR:-$ROOT_KB/sources}}"
if declare -f kb_backup_root >/dev/null 2>&1; then
  ROOT="$(kb_backup_root)"
else
  ROOT="${KB_BACKUP_ROOT:-$(dirname "$DATA_DIR")/kb-backups}"
fi
SNAPS="$ROOT/snapshots"
ts(){ date '+%Y%m%d_%H%M%S'; }

usage(){ sed -n '2,20p' "$0"; exit 1; }

config_src(){
  local c
  for c in "$HERE/.env" "${KB_ENV_FILE:-}" "$(dirname "$DATA_DIR")/../etc/kb-agent.env"; do
    [ -n "$c" ] && [ -f "$c" ] && { printf '%s' "$c"; return 0; }
  done
  return 1
}

snap_path(){   # $1 快照名（也接受绝对路径）
  case "$1" in
    /*) printf '%s' "$1" ;;
    *)  printf '%s' "$SNAPS/$1" ;;
  esac
}

show_manifest(){
  local s="$1"
  [ -f "$s/manifest.json" ] || return 0
  echo "  --- manifest"
  sed 's/^/  /' "$s/manifest.json"
}

case "${1:-}" in
  --where)
    echo "快照目录   $SNAPS"
    echo "数据目录   $DATA_DIR"
    echo "资料目录   $SOURCES_DIR"
    echo "配置来源   $(config_src || echo '（没找到 .env / kb-agent.env）')"
    exit 0 ;;
  --list)
    echo "快照目录: $SNAPS"
    if [ ! -d "$SNAPS" ] || [ -z "$(ls -1d "$SNAPS"/*/ 2>/dev/null)" ]; then
      echo "（还没有任何快照，先跑 ./kb_backup.sh）"; exit 0
    fi
    ls -1d "$SNAPS"/*/ 2>/dev/null | xargs -r -n1 basename | sort
    echo
    for d in "$SNAPS"/*/; do
      [ -f "$d/manifest.json" ] && echo "--- $(basename "$d")" && cat "$d/manifest.json"
    done
    exit 0 ;;
  --check)
    S="$(snap_path "${2:-}")"
    [ -d "$S" ] || { echo "快照不存在: $S"; exit 1; }
    echo "校验 $(basename "$S")"
    bad=0
    for pair in "data:$DATA_DIR" "sources:$SOURCES_DIR"; do
      sub="${pair%%:*}"; cur="${pair#*:}"
      a=$(find "$cur" -type f 2>/dev/null | wc -l)
      b=$(find "$S/$sub" -type f 2>/dev/null | wc -l)
      echo "  $sub: 当前 $a / 快照 $b"
      [ "$b" -eq 0 ] && [ "$a" -gt 0 ] && bad=1
    done
    [ -d "$S/config" ] && echo "  config: 含授权/Key 配置" || echo "  config: 无"
    show_manifest "$S"
    [ "$bad" = 0 ] || { echo "结论：快照不完整（有源目录为空）"; exit 1; }
    echo "结论：快照可用"; exit 0 ;;
  ""|--inplace|--with-config|--yes|-h|--help)
    [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ] && { usage; }
    usage ;;
esac

SNAP="$(snap_path "${1:-}")"
shift
[ -d "$SNAP" ] || { echo "快照不存在: $SNAP"; echo "看看有哪些： $0 --list"; exit 1; }

INPLACE=0; YES=0; WITH_CONFIG=0; TARGET=""
while [ $# -gt 0 ]; do
  case "$1" in
    --inplace) INPLACE=1 ;;
    --with-config) WITH_CONFIG=1 ;;
    --yes|-y) YES=1 ;;
    *) TARGET="$1" ;;
  esac
  shift
done

stop_service(){
  local p
  p="$(cat logs/app.pid 2>/dev/null || true)"
  if [ -n "${p:-}" ] && ps -p "$p" >/dev/null 2>&1; then
    echo "  停止主服务 pid=$p"
    kill -TERM "$p" 2>/dev/null || true
    for _ in $(seq 1 20); do sleep 1; ps -p "$p" >/dev/null 2>&1 || break; done
    ps -p "$p" >/dev/null 2>&1 && kill -9 "$p" 2>/dev/null || true
  fi
  declare -f kb_kill_local >/dev/null 2>&1 && kb_kill_local app.py >/dev/null 2>&1 || true
  rm -f logs/app.pid
}

if [ "$INPLACE" = 1 ]; then
  echo "!! 原地还原会用快照覆盖当前知识库 !!"
  echo "   数据目录 $DATA_DIR"
  echo "   资料目录 $SOURCES_DIR"
  show_manifest "$SNAP"
  if [ "$YES" = 0 ]; then
    read -r -p "确认继续? 输入 YES: " ans
    [ "$ans" = "YES" ] || { echo "已取消"; exit 1; }
  fi
  stop_service
  STAMP="$(ts)"
  for pair in "data:$DATA_DIR" "sources:$SOURCES_DIR"; do
    sub="${pair%%:*}"; dst="${pair#*:}"
    [ -d "$SNAP/$sub" ] || { echo "  快照里没有 $sub，跳过"; continue; }
    mkdir -p "$(dirname "$dst")"
    if [ -d "$dst" ]; then
      # 当前数据先改名留档（同盘 mv 是原子的，比 rsync 覆盖安全）
      if mv "$dst" "$dst.pre-restore-$STAMP" 2>/dev/null; then
        echo "  当前 $sub 已留档：$dst.pre-restore-$STAMP"
      else
        echo "  [警告] 无法改名 $dst，直接覆盖（原内容不保留）"
      fi
    fi
    mkdir -p "$dst"
    echo "  还原 $sub -> $dst"
    rsync -a "$SNAP/$sub/" "$dst/"
  done
  if [ "$WITH_CONFIG" = 1 ] && [ -d "$SNAP/config" ]; then
    CFG="$(config_src || true)"
    if [ -n "${CFG:-}" ]; then
      cp -p "$CFG" "$CFG.bak-$STAMP" 2>/dev/null || true
      cp -p "$SNAP/config/$(basename "$CFG")" "$CFG" 2>/dev/null \
        || cp -p "$(ls "$SNAP"/config/* 2>/dev/null | head -1)" "$CFG" 2>/dev/null || true
      chmod 600 "$CFG" 2>/dev/null || true
      echo "  配置已还原：${CFG}（旧的在 ${CFG}.bak-${STAMP}）"
    else
      echo "  [提示] 没找到当前配置文件，快照里的在 $SNAP/config/"
    fi
  elif [ -d "$SNAP/config" ]; then
    echo "  [提示] 快照里有配置（口令/Key）：$SNAP/config/，要一起放回就加 --with-config"
  fi
  echo "还原完成。重新启动服务: ./run_app.sh（或 ./restart_app.sh）"
  exit 0
fi

TARGET="${TARGET:-$ROOT/restore_$(ts)}"
mkdir -p "$TARGET" || { echo "无法创建 $TARGET"; exit 1; }
echo "从 $SNAP 还原到 $TARGET"
for sub in data sources; do
  [ -d "$SNAP/$sub" ] || continue
  echo "  -> $sub"
  rsync -a "$SNAP/$sub/" "$TARGET/$sub/"
done
[ -d "$SNAP/config" ] && echo "  -> config（含口令/Key，别外传）" && rsync -a "$SNAP/config/" "$TARGET/config/"
cat > "$TARGET/README-恢复说明.txt" <<EOF
这是 $(basename "$SNAP") 快照展开出来的副本，没有动正在运行的知识库。

要把它换成线上数据，二选一：
  a) 原地还原（推荐，会先停服务、把当前数据改名留档）：
       ./kb_restore.sh $(basename "$SNAP") --inplace
  b) 手工搬：
       停服务 ./run_app.sh stop 2>/dev/null || ./kb.sh stop
       数据目录 $DATA_DIR   ← 用本目录的 data/
       资料目录 $SOURCES_DIR ← 用本目录的 sources/
       再启动 ./run_app.sh

数据（data/）是索引，资料（sources/）是事实源；索引坏了可以用资料重建，
资料没了才真的没了 —— 所以两份都在快照里。
EOF
echo "完成。说明见 $TARGET/README-恢复说明.txt"
