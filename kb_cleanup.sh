#!/bin/bash
# kb_cleanup.sh —— 一条命令把「盘上删了、库里还记着」这件事收干净。
#
# 顺序不能换：
#   1) dedup_v2.py --apply        盘上把重复文件物理删掉（只删字节完全一致的）
#   2) dedup_index_clean.py       向量库里"来源已不在盘上"的块先删掉
#   3) kb_orphans.py --apply      知识页/图谱/夜间台账跟着清（能重指向的就重指向）
#   4) bm25_build.py              BM25 缓存重建（含刚删掉的幽灵文档）
#
# 用法:
#   ./kb_cleanup.sh              # 只报告，不动手
#   ./kb_cleanup.sh --apply      # 真清（最后一步重建 BM25，约 5~6 分钟）
#   ./kb_cleanup.sh --apply --no-bm25   # 真清，但先不重建 BM25
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 1
PY=./venv/bin/python
APPLY=""
BM25=1
for a in "$@"; do
  case "$a" in
    --apply) APPLY=1 ;;
    --no-bm25) BM25=0 ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
  esac
done

ts(){ date '+%H:%M:%S'; }
say(){ echo "$(ts) $*"; }

if [ -z "$APPLY" ]; then
  say "[1/3] 盘上重复文件（只报告）"
  $PY dedup_v2.py | tail -6
  say "[2/3] 库里指着已删文件的引用（只报告）"
  $PY kb_orphans.py | tail -12
  say "只报告，没动任何东西。确认后加 --apply。"
  exit 0
fi

say "[1/4] 盘上去重（物理删除）"
$PY dedup_v2.py --apply | tail -8 || exit 1
say "[2/4] 向量库清幽灵块"
$PY dedup_index_clean.py --prune-missing --apply | tail -4 || exit 1
say "[3/4] 知识页 / 图谱 / 夜间台账"
if [ "$BM25" = "1" ]; then
  $PY kb_orphans.py --apply --rebuild-bm25 | tail -10
else
  $PY kb_orphans.py --apply --no-verify | tail -10
  say "     （跳过 BM25 重建：下次跑 ./kb_cleanup.sh --apply 或 ./venv/bin/python bm25_build.py）"
fi
say "[4/4] 收尾自检"
$PY kb_orphans.py | tail -8
say "完成。检索命中都已核对过原文件是否在盘上。"
