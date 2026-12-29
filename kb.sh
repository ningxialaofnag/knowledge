#!/bin/bash
# kb.sh — 知识中枢唯一入口
#
#   ./kb.sh doctor           一键体检（推荐每天跑一次）
#   ./kb.sh status           精简状态
#   ./kb.sh search "关键词" [条数]
#   ./kb.sh get "来源路径"
#   ./kb.sh stats            索引规模
#   ./kb.sh queue [条数]     待 OCR 队列 / 失败明细
#   ./kb.sh logs [行数]      入库日志
#   ./kb.sh pause            暂停入库（文档检索不受影响）
#   ./kb.sh resume           恢复入库
#   ./kb.sh restart          重启入库分片
#   ./kb.sh stability [天|md]   稳定性台账（T4.2：可用率/断线/重启/按天趋势/资源）
#   ./kb.sh compact [--if-needed]  合并向量库碎片、清理过期版本（检索越跑越慢时跑一次）
set -uo pipefail
cd "$(dirname "$0")" || exit 1
source ./env.sh 2>/dev/null || true
PY="${KB_VENV:-./venv/bin/python}"
KB_DATA="${KB_DATA_DIR:-$PWD/data}"
KB_LOGS="${KB_LOG_DIR:-$PWD/logs}"
API="${KB_API_URL:-http://127.0.0.1:${RAG_API_PORT:-8766}}"

case "${1:-doctor}" in
  doctor) exec $PY doctor.py ${2:-} ;;
  status)
    $PY doctor.py | sed -n '1,6p;/^结论/p' ;;
  search)
    Q="${2:?用法: kb.sh search 关键词 [条数]}"; K="${3:-5}"
    curl -s -m 60 --get --data-urlencode "q=$Q" --data-urlencode "k=$K" \
      "$API/api/search" \
      | $PY -c "
import json,sys
d=json.load(sys.stdin)
if d.get('error'): print('错误:',d['error']); sys.exit(1)
for i,r in enumerate(d.get('results',[]),1):
    print(f\"[{i}] {r['source']}  (score {r.get('score'):.3f})\")
    print('    '+ (r.get('text') or '').replace(chr(10),' ')[:300])
print(f\"-- {len(d.get('results',[]))} 条, 耗时 {d.get('elapsed_ms')}ms\")"
    ;;
  get)
    S="${2:?用法: kb.sh get 来源路径}"
    curl -s -m 30 --get --data-urlencode "source=$S" "$API/api/get" \
      | $PY -c "import json,sys;d=json.load(sys.stdin);print(d.get('content') or d)"
    ;;
  stats) curl -s -m 10 --noproxy '*' "$API/api/stats" | $PY -c "import json,sys;d=json.load(sys.stdin);print('文档',d.get('sources'),'分块',d.get('chunks'))" ;;
  queue)
    $PY - "$@" <<'EOF'
import json,sys,os
dd = os.environ.get('KB_DATA_DIR') or os.path.join(os.getcwd(), 'data')
q=json.load(open(os.path.join(dd,'ocr_queue.json'))); f=json.load(open(os.path.join(dd,'failed_docs.json')))['failed']
print('待OCR %d 份 | 失败 %d 条' % (q.get('count',0), len(f)))
n=int(sys.argv[2]) if len(sys.argv)>2 and sys.argv[2].isdigit() else 8
for k,v in list(f.items())[:n]: print('  ✗', k[:70], '|', str((v or {}).get('error',''))[:50])
EOF
    ;;
  logs) tail -n "${2:-40}" "$KB_LOGS/ingest_daemon.log"; echo "--- 分片"; tail -n 6 "$KB_LOGS/bulk_ingest.s1.log" ;;
  pause) touch "$KB_DATA/.maintenance"; pkill -f "bulk_ingest[.]py" 2>/dev/null; echo "已暂停（$KB_DATA/.maintenance）" ;;
  resume) rm -f "$KB_DATA/.maintenance"; bash kb_ingest_daemon.sh >/dev/null 2>&1; echo "已恢复，分片将由守护拉起" ;;
  stability)
    # ./kb.sh stability         → 终端报表
    # ./kb.sh stability md      → 额外写一份 Markdown 到 logs/stability-report.md
    # ./kb.sh stability 7       → 只看最近 7 天
    if [ "${2:-14}" = "md" ]; then
      OUT="$KB_LOGS/stability-report.md"
      $PY stability.py --report "${3:-14}" --md "$OUT"
      echo "终端报表："
      $PY stability.py --report "${3:-14}"
    else
      exec $PY stability.py --report "${2:-14}"
    fi ;;
  restart) touch "$KB_DATA/.maintenance"; pkill -f "bulk_ingest[.]py" 2>/dev/null; sleep 3; rm -f "$KB_DATA/.maintenance"; bash kb_ingest_daemon.sh >/dev/null 2>&1; echo "已重启" ;;
  compact) exec $PY tools/compact_db.py ${2:-} ;;
  *) sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
