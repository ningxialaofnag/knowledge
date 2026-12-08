#!/bin/bash
# 知识中枢快照备份 —— 硬链接增量，空间高效，可回溯任意一天。
#
# 用法:
#   ./kb_backup.sh              # 正常备份
#   ./kb_backup.sh --dry-run    # 只演练不落盘
#   ./kb_backup.sh --verify     # 只校验最近一份快照
#   ./kb_backup.sh --where      # 只打印「备份到哪、备的是哪两个目录」
#
# 设计要点
#   1. rsync --link-dest 做「快照式增量」：每份快照看起来都是完整目录，
#      未变化的文件只在磁盘上存一份（硬链接），19GB 的库不会每份都占 19GB。
#   2. 备份对象是「配置里真实的目录」，不是脚本旁边那两个同名目录。
#      应用中心版代码在 target/、数据在 var/：$HERE/data 根本不存在。
#      2026-12-05 自查发现照 $HERE/data 备份时，快照里数据是空的（源目录
#      被 `continue` 跳过），校验报「data 快照为空」——用户以为备好了，
#      其实一个字节都没备。现在统一从 env.sh（唯一配置源）取
#      KB_DATA_DIR / RAG_SOURCES_DIR，和运行时用的是同一套。
#   3. 备份根目录按 KB_BACKUP_ROOT → <数据目录>/.backup_root →
#      <数据目录同级>/kb-backups 依次决定，并把最终位置写进日志，
#      不让人猜。备份根落在被备份目录里面直接拒绝（会自己套自己）。
#   4. 口令/配置（.env 或应用中心 etc/kb-agent.env）单独存进快照的
#      config/，恢复时照着放回去；manifest.json 记录来源目录与计数。
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 1
# 唯一配置源：端口/数据目录/资料目录都以 env.sh 为准（它同时会读 .env）
if [ -f ./env.sh ]; then
  # shellcheck disable=SC1091
  . ./env.sh >/dev/null 2>&1 || true
fi

SRC="$HERE"
ROOT_KB="${KB_ROOT:-$HERE}"
DATA_DIR="${KB_DATA_DIR:-${RAG_DATA_DIR:-$ROOT_KB/data}}"
SOURCES_DIR="${RAG_SOURCES_DIR:-$ROOT_KB/sources}"
KEEP="${KB_BACKUP_KEEP:-14}"
ts(){ date '+%Y-%m-%d %H:%M:%S'; }
real(){ readlink -f "$1" 2>/dev/null || echo "$1"; }

# 配置文件在哪：裸装是 $HERE/.env；应用中心是 $ACTIVE/etc/kb-agent.env
config_src(){
  local c
  for c in "$HERE/.env" "${KB_ENV_FILE:-}" "$(dirname "$DATA_DIR")/../etc/kb-agent.env"; do
    [ -n "$c" ] && [ -f "$c" ] && { printf '%s' "$c"; return 0; }
  done
  return 1
}

# ---------- 备份根：可配置、可发现、不会自我嵌套 ----------
# 口径放在 env.sh 的 kb_backup_root()，备份/恢复/手册共用一处，免得两边漂移
if declare -f kb_backup_root >/dev/null 2>&1; then
  ROOT="$(kb_backup_root)"
else
  ROOT="${KB_BACKUP_ROOT:-$(dirname "$DATA_DIR")/kb-backups}"
fi
SNAPS="$ROOT/snapshots"
LOGF="$ROOT/backup.log"
LOCK="$ROOT/.backup.lock"

DRY=""
VERIFY_ONLY=0
WHERE=0
for a in "$@"; do
  case "$a" in
    --dry-run) DRY="--dry-run" ;;
    --verify)  VERIFY_ONLY=1 ;;
    --where)   WHERE=1 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
  esac
done

if [ "$WHERE" = "1" ]; then
  echo "备份目录   $ROOT"
  echo "数据目录   $DATA_DIR"
  echo "资料目录   $SOURCES_DIR"
  echo "配置来源   $(config_src || echo '（没找到 .env / kb-agent.env）')"
  echo "保留份数   $KEEP"
  exit 0
fi

# 备份根不能落在被备份的目录里，否则每备一次就多一份自己
for d in "$DATA_DIR" "$SOURCES_DIR"; do
  case "$(real "$ROOT")/" in
    "$(real "$d")"/*)
      echo "备份目录 $ROOT 在 $d 里面，会把备份自己也备进去；请换一个位置" >&2
      echo "  （改 KB_BACKUP_ROOT，或在 $DATA_DIR/.backup_root 里写一行路径）" >&2
      exit 1 ;;
  esac
done

mkdir -p "$SNAPS" || { echo "无法创建 $SNAPS（换个位置：KB_BACKUP_ROOT=/your/path）"; exit 1; }

exec 9>"$LOCK"
if ! flock -n 9; then
  echo "$(ts) [SKIP] 另一个备份正在进行" >>"$LOGF"
  exit 0
fi

log(){ echo "$(ts) $*" | tee -a "$LOGF"; }

LATEST="$(ls -1d "$SNAPS"/*/ 2>/dev/null | sort | tail -1)"
LATEST="${LATEST%/}"

# data 用「去掉索引之后」的口径：备份里本来就不含索引，若按全量比，校验会误报
# 「体积缩水 90%」。这里把 INDEX 与 COMMON 两套排除抄成 find/du 谓词，
# 让「源的数据量」和「快照的数据量」用同一把尺子量。
# 必须定义在 verify_snap 之前：--verify 只跑校验，不走后面的 COMMON_EXCLUDES。
DATA_DU_EXCL=(--exclude=lancedb --exclude=bm25_fast --exclude=paddle-cache --exclude=stability
              --exclude=bm25_cache.pkl --exclude=.dedup_hash_cache.json --exclude='*.pyc'
              --exclude=logs --exclude=backups --exclude=inbox --exclude=venv --exclude=.venv
              --exclude=__pycache__ --exclude=.git --exclude='*.tmp' --exclude='*.bak.*')
DATA_FIND_EXCL=(-not -path '*/lancedb/*' -not -path '*/bm25_fast/*' -not -path '*/paddle-cache/*'
                -not -path '*/stability/*' -not -path '*/logs/*' -not -path '*/backups/*'
                -not -path '*/inbox/*' -not -path '*/venv/*' -not -path '*/.venv/*'
                -not -path '*/__pycache__/*' -not -path '*/.git/*'
                -not -name 'bm25_cache.pkl' -not -name '.dedup_hash_cache.json'
                -not -name '*.pyc' -not -name '*.tmp' -not -name '*.bak.*')

count_dir(){ find "$1" -type f 2>/dev/null | wc -l; }
size_dir(){ du -sb "$1" 2>/dev/null | awk '{print $1}'; }
count_data(){ find "$1" -type f "${DATA_FIND_EXCL[@]}" 2>/dev/null | wc -l; }
size_data(){ du -sb "${DATA_DU_EXCL[@]}" "$1" 2>/dev/null | awk '{print $1}'; }

verify_snap(){
  # 活系统上"源"在备份期间仍在写入, 所以源与快照必然有小差异。
  # 这里只判「快照是否可用」: 有内容、且体积没有明显缩水(>5% 才算异常)。
  local s="$1" bad=0
  local sub src
  for sub in data sources; do
    case "$sub" in
      data)    src="$DATA_DIR" ;;
      sources) src="$SOURCES_DIR" ;;
    esac
    if [ ! -d "$src" ]; then
      # 少一个源目录就是「备了个假备份」，必须判异常（安装流程会建好这两个目录）
      log "  [异常] $sub 源目录不存在：$src"; bad=1; continue
    fi
    local a b sa sb
    if [ "$sub" = "data" ]; then
      a=$(count_data "$src"); b=$(count_data "$s/$sub")
      sa=$(size_data "$src"); sb=$(size_data "$s/$sub")
    else
      a=$(count_dir "$src"); b=$(count_dir "$s/$sub")
      sa=$(size_dir "$src"); sb=$(size_dir "$s/$sub")
    fi
    if [ "${b:-0}" -eq 0 ]; then
      if [ "${a:-0}" -eq 0 ]; then
        log "  [OK] $sub  源目录本来就是空的（新装机），快照里也没有"; continue
      fi
      log "  [异常] $sub 快照为空 (源 $a 个文件，路径 $src)"; bad=1; continue
    fi
    local db pct
    db=$((sa - sb))
    if [ "$sa" -gt 0 ]; then pct=$(( db * 100 / sa )); else pct=0; fi
    if [ "$pct" -gt 5 ] || [ "$pct" -lt -5 ]; then
      log "  [异常] $sub 体积偏差 ${pct}%  源 ${a}/${sa}  快照 ${b}/${sb}"; bad=1
    else
      log "  [OK] $sub  快照 ${b} 个 / ${sb} 字节  (备份期间源新增 $((a - b)) 个文件, 属正常)"
    fi
  done
  return $bad
}

if [ "$VERIFY_ONLY" = "1" ]; then
  if [ -z "$LATEST" ]; then log "没有可校验的快照（$SNAPS）"; exit 1; fi
  log "[校验] $(basename "$LATEST")"
  verify_snap "$LATEST"; exit $?
fi

STAMP="$(date '+%Y%m%d_%H%M%S')"
DST="$SNAPS/$STAMP"
# 同一秒里跑两次（手工 + cron 撞车）会互相覆盖，第二次换个名字
n=1
while [ -d "$DST" ]; do
  n=$((n + 1)); DST="$SNAPS/${STAMP}_$n"
done
STAMP="$(basename "$DST")"

log "===== 备份开始 -> $DST ====="
log "[来源] 数据 $DATA_DIR"
log "[来源] 资料 $SOURCES_DIR"
[ -n "$LATEST" ] && log "基准快照: $(basename "$LATEST")" || log "首次备份(全量)"

COMMON_EXCLUDES=(
  --exclude='logs/' --exclude='venv/' --exclude='.venv/' --exclude='__pycache__/'
  --exclude='*.pyc' --exclude='backups/' --exclude='inbox/'
  --exclude='.git/' --exclude='*.tmp' --exclude='*.bak.*'
  --exclude='.maintenance' --exclude='.restart.lock' --exclude='.run_app.lock'
  --exclude='.guard.lock' --exclude='.inbox_ingest.lock' --exclude='.bulk_ingest*.lock'
)

# 索引不进备份（2026-12-07 定）：向量库 / BM25 缓存 / OCR 缓存 / 哈希缓存都能
# 从 sources/ 重新生成，而且每天在变。备份它们等于把同一份东西在盘上再存一份
# ——一份 lancedb 就 1.6~2.7G，14 份快照就是白占几十 G。
# 事实性数据（graph.json、knowledge_pages/、conversations/、agent/）照旧备份。
INDEX_EXCLUDES=(
  --exclude='lancedb/' --exclude='bm25_cache.pkl' --exclude='bm25_fast/'
  --exclude='paddle-cache/' --exclude='.dedup_hash_cache.json'
  --exclude='stability/'
)
# 校验/统计口径见文件上部 DATA_DU_EXCL / DATA_FIND_EXCL（与 INDEX_EXCLUDES 一一对应）
# 备份根本身在源目录里时（配置允许，但产物不该被同步进快照）
case "$(real "$ROOT")/" in
  "$(real "$DATA_DIR")"/*) COMMON_EXCLUDES+=(--exclude="$(real "$ROOT")/") ;;
esac

mkdir -p "$DST"

# --link-dest 必须指向「与本次传输根同层」的旧目录。
# 我们把 $DATA_DIR/ 同步进 $DST/data/, 传输根就是 DATA_DIR,
# 所以基准要写 $LATEST/data; 写成 $LATEST 会导致 rsync 找不到同名文件而全量复制。
link_for(){
  local sub="$1"
  if [ -n "$LATEST" ] && [ -d "$LATEST/$sub" ]; then
    echo "--link-dest=$LATEST/$sub"
  fi
}

# 1) 本体：数据（索引/会话/知识页）+ 事实源
#    注意：rsync 非 0 不是「小警告」——那是「有文件没备进去」（权限/读错误）。
#    2026-12-05 实测本机 sources/ 里有 30 个文件属主是别的用户（0600），
#    rsync 跳过它们只回了个 23，旧版记一句警告、校验还判「快照可用」。
#    备份少文件而不报错，比备份失败更坏：用户以为备好了。
RSYNC_BAD=0
ERRF="$ROOT/.backup-err.$$"
sync_one(){   # $1=名字 $2=源目录 [其余=额外 --exclude]
  local name="$1" src="$2" rcv
  shift 2
  if [ ! -d "$src" ]; then
    log "[异常] $name 目录不存在：$src"
    return 0
  fi
  log "[rsync] $name  $src"
  rsync -a --delete $DRY $(link_for "$name") "${COMMON_EXCLUDES[@]}" "$@" "$src/" "$DST/$name/" >>"$LOGF" 2>"$ERRF"
  rcv=$?
  if [ "$rcv" -ne 0 ]; then
    log "  [异常] rsync $name 返回 $rcv：有文件没备进去（权限/读错误）"
    head -n 3 "$ERRF" 2>/dev/null | sed 's/^/         /' | tee -a "$LOGF"
    log "         （修：把不可读的文件改成和服务同一个用户/可读权限；/kb.sh doctor 会列出是哪几个）"
    RSYNC_BAD=1
  fi
  return 0
}
sync_one data "$DATA_DIR" "${INDEX_EXCLUDES[@]}"
sync_one sources "$SOURCES_DIR"
rm -f "$ERRF"

# 2) 代码与文档（不含依赖/日志）—— 只为将来能对着看，不参与恢复
log "[rsync] code/docs ..."
mkdir -p "$DST/code"
rsync -a --delete $DRY $(link_for code) "${COMMON_EXCLUDES[@]}" \
  --include='*.py' --include='*.sh' --include='*.html' --include='*.css' --include='*.js' \
  --include='*.json' --include='*.md' --include='*.yml' --include='*.yaml' \
  --include='deploy/' --include='docs/' \
  --exclude='*' \
  "$SRC/" "$DST/code/" >>"$LOGF" 2>&1

# 3) 配置（口令/Key 都在里面，权限 600）
CFG="$(config_src || true)"
if [ -n "${CFG:-}" ]; then
  mkdir -p "$DST/config"
  cp -p "$CFG" "$DST/config/$(basename "$CFG")" 2>/dev/null && {
    chmod 600 "$DST/config/$(basename "$CFG")" 2>/dev/null || true
    log "[配置] $CFG -> config/$(basename "$CFG")（含口令与 Key，注意别外传）"
  }
else
  log "[配置] 没找到 .env / kb-agent.env，快照里不含配置"
fi

if [ -n "$DRY" ]; then
  log "[dry-run] 结束, 未写 manifest"
  rm -rf "$DST"
  exit 0
fi

# 4) manifest
VER="$(cat "$DATA_DIR/.ingest_version" 2>/dev/null || echo '')"
cat > "$DST/manifest.json" <<EOF
{
  "snapshot": "$STAMP",
  "created_at": "$(ts)",
  "base_snapshot": "$(basename "${LATEST:-none}")",
  "backup_root": "$ROOT",
  "data_dir": "$DATA_DIR",
  "sources_dir": "$SOURCES_DIR",
  "config_file": "${CFG:-}",
  "ingest_version": "$VER",
  "sources_files": $(count_dir "$SOURCES_DIR"),
  "sources_bytes": $(size_dir "$SOURCES_DIR"),
  "data_files": $(count_data "$DATA_DIR"),
  "data_bytes": $(size_data "$DATA_DIR"),
  "index_backed_up": false,
  "snapshot_bytes": $(size_dir "$DST")
}
EOF

log "[校验] 检查快照可用性"
RC=0
if verify_snap "$DST"; then
  if [ "$RSYNC_BAD" = 1 ]; then
    log "  [结果] 快照不完整：有文件没备进去（见上面 [异常] 行），这份不能当备份用"
    RC=1
  else
    log "  [结果] 快照可用"
  fi
else
  log "  [结果] 快照异常，见上面 [异常] 行"; RC=1
fi
log "[体积] $(du -sh "$DST" 2>/dev/null | awk '{print $1}')  (硬链接共用以外的实际占用见 du -sh $SNAPS)"

# 5) 保留策略
ALL=$(ls -1d "$SNAPS"/*/ 2>/dev/null | sort)
N=$(echo "$ALL" | grep -c . )
if [ "$N" -gt "$KEEP" ]; then
  echo "$ALL" | head -n $((N - KEEP)) | while read -r old; do
    [ -z "$old" ] && continue
    log "[清理] $(basename "$old")"
    rm -rf "$old"
  done
fi

log "===== 备份完成 -> $DST ====="
log "恢复： ./kb_restore.sh --list  然后  ./kb_restore.sh $(basename "$DST") --inplace"
exit $RC
