#!/bin/bash
# kb_snapshot.sh — 自动存档（安全网）
#
# 作用：把「已跟踪路径」的改动提交成一条 snapshot，**不改变工作区任何文件内容**。
# 触发：cron 每 30 分钟一次；restart_app.sh 重启前一次（--reason restart）。
#
# 设计原则（按重要性）：
#   1. 绝不污染历史：只要发现 data/ sources/ logs/ shots/ venv/ 或 >2MB 的文件进了暂存区，
#      就整体放弃这次提交（宁可漏存一次，也不让 890MB 数据进 git 后无法清理）。
#   2. 绝不打扰主流程：任何失败都以 0 退出，调用方（尤其是重启）不受影响。
#   3. 绝不抢资源：nice 19 + ionice idle，夜间编译在跑时也不影响它。
#   4. 无变化就静默退出，不产生空提交、不写日志噪音。
#
# 用法：./scripts/kb_snapshot.sh [--reason "重启前快照"|cron|manual]

set -u
cd "$(dirname "$0")/.." || exit 0
export GIT_OPTIONAL_LOCKS=0

REASON="cron"
[ "${1:-}" = "--reason" ] && REASON="${2:-manual}"

LOGFILE="logs/git-snapshot.log"
mkdir -p logs 2>/dev/null
say() { echo "$(date '+%F %T') $*" >> "$LOGFILE" 2>/dev/null; }

[ -d .git ] || exit 0

# 单实例：上一次还没跑完就跳过（不排队，避免堆积）
exec 9>"data/.kb_snapshot.lock" 2>/dev/null || exit 0
flock -n 9 2>/dev/null || exit 0

git add -A 2>/dev/null || exit 0

# 无变化 → 静默退出
if git diff --cached --quiet 2>/dev/null; then
  exit 0
fi

# 闸门一：数据/产物目录不允许进历史
BAD="$(git diff --cached --name-only | grep -E '^(data|sources|logs|shots|venv|backups|attic|deploy/\.build)/' | head -5)"
if [ -n "$BAD" ]; then
  say "[跳过] 有数据目录混入暂存区：$(echo "$BAD" | paste -sd', ')"
  git reset -q 2>/dev/null
  exit 0
fi

# 闸门二：单文件 >2MB 不允许进历史
BIG="$(git diff --cached --name-only -z | xargs -0 -r du -k 2>/dev/null | awk '$1>2048{print $2}' | head -3)"
if [ -n "$BIG" ]; then
  say "[跳过] 有超过 2MB 的文件：$(echo "$BIG" | paste -sd', ')"
  git reset -q 2>/dev/null
  exit 0
fi

N="$(git diff --cached --name-only | wc -l | tr -d ' ')"
MAIN="$(git diff --cached --name-only | head -3 | xargs -r -n1 basename 2>/dev/null | paste -sd', ')"

MSG="snapshot: $(date '+%m-%d %H:%M') · ${N} files${MAIN:+ · $MAIN}

自动存档（原因：$REASON）。工作区文件内容未改动，仅记录到历史。
如需说明这次改动，请用 ./scripts/kbc.sh \"标题\" 提交一条语义化记录。
"

if nice -n 19 ionice -c3 git commit -q -m "$MSG" 2>>"$LOGFILE"; then
  say "已存档 $REASON · $N 个文件 · $(git rev-parse --short HEAD)"
  # 当天第一条快照打 tag：night-YYYYMMDD
  TAG="night-$(date '+%Y%m%d')"
  if ! git rev-parse -q --verify "refs/tags/$TAG" >/dev/null 2>&1; then
    git tag "$TAG" 2>/dev/null && say "打 tag $TAG"
  fi
else
  say "[失败] 提交没成功，见上一行 git 输出"
fi

exit 0
