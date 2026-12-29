#!/bin/bash
# kb_reingest_daemon.sh — .doc/.wps 老格式资料"干净重入库"守护
# 条件: 入库进程不在跑(避免 LanceDB 并发提交冲突) + 温度正常
# 时段: 只看设置页的夜间窗口（tools/kb_window.py）—— 窗口内单轮 150 份, 窗口外轻量 30 份
#       （2026-12-08 审计：原来写死的「工作日办公时段暂停」按用户决定去掉）
# 每轮限量, 断点续跑(data/reingest_doc_state.json)
#
# 2026-12-07 11:10 修三处：
#   1) 加自锁 + 超时。原来只防"别人"不防"自己"：上一轮没跑完，20 分钟后 cron
#      又拉一个，两个进程同时写同一张 LanceDB 表 —— 正是本文件注释里要避免的
#      "撞版本"。现在 flock + timeout 双保险。
#   2) 兜底不再猜 803。wiki_engine 读不到库内数量时跳过本轮并报警；原来会退回
#      803，DONE 永远追不上 → 每 20 分钟空转拉起重入库。
#   3) 温度阈值改读 env.sh（唯一配置源），原来硬编码 70。
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1   # 被 source 或软链调用时 $0 不可靠
source ./env.sh >/dev/null 2>&1 || exit 1
LOG="$KB_LOG_DIR/reingest_doc.log"
mkdir -p "$KB_LOG_DIR"
exec >>"$LOG" 2>&1
ts(){ date '+%Y-%m-%d %H:%M:%S'; }

[ -f "$KB_DATA_DIR/.maintenance" ] && { echo "$(ts) [SKIP] 维护窗口"; exit 0; }

# 自己上一轮还没跑完就别再起（cron 20 分钟一轮，单轮上限 18 分钟）
exec 8>>"$KB_LOG_DIR/.reingest.lock"
if ! flock -n 8; then
  echo "$(ts) [SKIP] 上一轮重入库还在跑（锁 held），本轮不叠加"
  exit 0
fi

# 入库在跑就让路(同一张表两边写会撞版本)
if ps -eo args= 2>/dev/null | grep -q "[b]ulk_ingest.py"; then
  echo "$(ts) [SKIP] 入库进行中, 重入库让路"
  exit 0
fi

# 全速 / 轻量只看设置页的夜间窗口（tools/kb_window.py）；读不到口径按轻量处理
MODE=day
read -r MODE _W1 _W2 _LEFT < <("$KB_VENV" tools/kb_window.py 2>/dev/null) || true
case "$MODE" in night|day) ;; *) MODE=day ;; esac
LIMIT=30; [ "$MODE" = night ] && LIMIT=150

TEMP=$(cat /sys/class/thermal/thermal_zone1/temp 2>/dev/null | awk '{printf "%d", $1/1000}')
TEMP=${TEMP:-0}; case "$TEMP" in (''|*[!0-9]*) TEMP=0;; esac
COOL=${KB_COOL_TEMP:-75}
if [ "$TEMP" -ge "$COOL" ]; then
  echo "$(ts) [SKIP] 温度${TEMP}°C 偏高(阈${COOL})"
  exit 0
fi

# 已全部处理完则直接退出。
# 注意：这里原来写死 803，是「首次重入库时的库内 .doc/.wps 数量」；
# 去重清理后库内只剩 500 来个，done 永远追不上 803，守护会每 20 分钟空转一次。
# 改成实时读库内数量：done 覆盖住当前库内 .doc/.wps 就算做完。
# 2026-12-07 审计：「文本过短 / 文件不存在」的来源只进 failed 不进 done，而这里只数 done，
# 于是 515/524 永远追不上 —— 每 20 分钟起一次进程、把那 9 份重转一遍、0/0 退出，无限空转。
# 「处理过」的口径是 done + failed（failed 里的要么解析不出正文，要么文件已不在盘上）。
DONE=$("$KB_VENV" -c "import json,os;d=json.load(open(os.path.join('$KB_DATA_DIR','reingest_doc_state.json')));print(len(d.get('done',[]))+len(d.get('failed',{}) or {}))" 2>/dev/null || echo 0)
LIB=$("$KB_VENV" -c "import wiki_engine as w;print(len([x for x in w.all_sources() if str(x).lower().endswith(('.doc','.wps'))]))" 2>/dev/null)
case "${LIB:-}" in
  ''|*[!0-9]*)
    # 读不到库内数量 = 引擎/数据库有问题。猜一个默认值会让守护永远空转，直接跳过。
    echo "$(ts) [WARN] 读不到库内 .doc/.wps 数量, 本轮跳过(不猜默认值)"
    exit 0 ;;
esac
if [ "${DONE:-0}" -ge "$LIB" ]; then
  echo "$(ts) [DONE] 老格式重入库已全部完成(done=${DONE} >= 库内${LIB})"
  exit 0
fi

echo "$(ts) [START] 重入库开始, 已完成${DONE}/${LIB}, 温度${TEMP}°C"
# timeout 是兜底：单轮上限 18 分钟 < cron 20 分钟间隔，防止某份文档解析卡死拖到
# 下一轮（那样又变成两个进程同时写表）。正常情况 --limit 150 自己会结束。
timeout 1080 nice -n 12 "$KB_VENV" tools/reingest_legacy_doc.py --limit "$LIMIT"
RC=$?
[ "$RC" -eq 124 ] && echo "$(ts) [TIMEOUT] 本轮超过 18 分钟被终止"
echo "$(ts) [END] 本轮结束 rc=${RC}"
# 2026-12-07 12:49：重入库救活的文档，还要从知识页/图谱的「失败次数已满」黑名单里
# 放出来，否则正文洗干净了、库也进新版本了，却永远不会再生成知识页和图谱（半程白干）。
# 对方进程在跑时它会自己放弃（rc=3），不影响本轮结果。
"$KB_VENV" tools/unblock_retry.py >> "$KB_LOG_DIR/unblock.log" 2>&1 || true
exit 0
