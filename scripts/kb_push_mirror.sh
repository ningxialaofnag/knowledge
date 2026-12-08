#!/usr/bin/env bash
# 把主仓库的分支与 tag 推到裸仓库（第二份历史）。
# 由 cron 每晚调用一次；失败不影响主仓库，只记账。
set -uo pipefail

REPO=/vol2/@appdata/trim.knowledgehub/rag-stack
LOG=$REPO/logs/git_mirror.log
LOCK=/tmp/kb_push_mirror.lock

exec 9>"$LOCK"
if ! flock -n 9; then
  echo "$(date '+%F %T') 跳过：上一次还没跑完" >>"$LOG"
  exit 0
fi

mkdir -p "$(dirname "$LOG")"
cd "$REPO" || { echo "$(date '+%F %T') 仓库目录不存在" >>"$LOG"; exit 1; }

out=$(git push --force origin master 2>&1)
rc1=$?
out2=$(git push --tags origin 2>&1)
rc2=$?

if [ $rc1 -eq 0 ] && [ $rc2 -eq 0 ]; then
  # 正常运行不刷新日志行，只在整点写一条心跳，避免日志无限长
  if [ "$(date +%M)" = "00" ] || [ ! -s "$LOG" ]; then
    echo "$(date '+%F %T') OK  master=$(git rev-parse --short HEAD) tags=$(git tag -l | wc -l)" >>"$LOG"
  fi
  # 日志超过 2000 行就只留最后 500 行
  if [ "$(wc -l <"$LOG" 2>/dev/null || echo 0)" -gt 2000 ]; then
    tail -500 "$LOG" >"$LOG.tmp" && mv "$LOG.tmp" "$LOG"
  fi
else
  echo "$(date '+%F %T') 失败 rc1=$rc1 rc2=$rc2" >>"$LOG"
  echo "$out" | tail -5 >>"$LOG"
  echo "$out2" | tail -5 >>"$LOG"
  exit 1
fi
