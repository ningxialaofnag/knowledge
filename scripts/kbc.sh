#!/bin/bash
# kbc.sh — 语义化提交：一件改动 = 一次提交 + 一条可追溯记录
#
# 用法：
#   ./scripts/kbc.sh "标题"                          # 最少：只给标题
#   ./scripts/kbc.sh "标题" -i 2026-12-08-git-1      # 关联 ISSUES 条目号
#   ./scripts/kbc.sh "标题" -a glm-5.4                # 标明是哪个智能体改的
#   ./scripts/kbc.sh "标题" --what "现象…" --why "根因…" --how "修法…" --proof "证据…"
#
# 四项正文（现象/根因/修法/证据）没填的会写成「未填」并在结尾提示。
# 证据为空时脚本会说一句：指不到数或日志的，不算修完。
#
# 追溯方式（设计说明）：不把 commit hash 写回 ISSUES.md —— 因为写完 hash 再 amend 会让
# hash 变化，形成自引用。改为提交信息里带 `Issue: ISSUES#<编号>`，反查用：
#   git log --grep 'ISSUES#2026-12-08-git-1' --oneline

set -u
cd "$(dirname "$0")/.." || exit 0
export GIT_OPTIONAL_LOCKS=0

TITLE="${1:-}"
[ -n "$TITLE" ] && shift || true

ISSUE=""
AGENT_NAME="${KB_AGENT:-$(git config --get kb.agent 2>/dev/null || echo unknown)}"
WHAT="" ; WHY="" ; HOW="" ; PROOF=""

while [ $# -gt 0 ]; do
  case "$1" in
    -i|--issue)  ISSUE="${2:-}"; shift 2 2>/dev/null || shift ;;
    -a|--agent)  AGENT_NAME="${2:-}"; shift 2 2>/dev/null || shift ;;
    --what)      WHAT="${2:-}"; shift 2 2>/dev/null || shift ;;
    --why)       WHY="${2:-}"; shift 2 2>/dev/null || shift ;;
    --how)       HOW="${2:-}"; shift 2 2>/dev/null || shift ;;
    --proof)     PROOF="${2:-}"; shift 2 2>/dev/null || shift ;;
    *)           shift ;;
  esac
done

if [ -z "$TITLE" ]; then
  echo "用法: ./scripts/kbc.sh \"标题\" [-i 条目号] [-a 智能体名] [--what/--why/--how/--proof 文字]"
  exit 2
fi

git add -A 2>/dev/null || { echo "git add 失败"; exit 1; }

if git diff --cached --quiet 2>/dev/null; then
  echo "没有可提交的改动（工作区是干净的）。"
  exit 0
fi

# —— 提交前两道闸门 ——
BAD="$(git diff --cached --name-only | grep -E '^(data|sources|logs|shots|venv|backups|attic|deploy/\.build)/' | head -5)"
if [ -n "$BAD" ]; then
  echo "拒绝提交：有数据/产物目录混进来："
  echo "$BAD" | sed 's/^/  /'
  echo "先修 .gitignore，再 git reset 撤销暂存。"
  exit 1
fi
BIG="$(git diff --cached --name-only -z | xargs -0 -r du -k 2>/dev/null | awk '$1>2048{print $2}' | head -3)"
if [ -n "$BIG" ]; then
  echo "拒绝提交：有超过 2MB 的文件："
  echo "$BIG" | sed 's/^/  /'
  exit 1
fi

# —— 改动清单（提交前让人看见）——
echo "将提交 $(git diff --cached --name-only | wc -l | tr -d ' ') 个文件："
git diff --cached --stat | tail -n 12

# —— 组织提交信息 ——
[ -n "$WHAT" ]  || WHAT="未填（本次提交没说明现象）"
[ -n "$WHY" ]   || WHY="未填"
[ -n "$HOW" ]   || HOW="未填"
[ -n "$PROOF" ] || PROOF="未填（没有证据就是没修完）"

MSG="$TITLE

现象：$WHAT
根因：$WHY
修法：$HOW
证据：$PROOF
Agent: $AGENT_NAME"
[ -n "$ISSUE" ] && MSG="$MSG
Issue: ISSUES#$ISSUE"

if git commit -q -m "$MSG"; then
  H="$(git rev-parse --short HEAD)"
  echo
  echo "已提交 $H · $TITLE"
  [ -n "$ISSUE" ] && echo "反查这条改动的代码：git show $H   （台账里写 Issue: ISSUES#${ISSUE}）"
  [ "$PROOF" != "未填（没有证据就是没修完）" ] || echo "提醒：证据一栏是空的。指不到一个数或一行日志，就不该说「已修复」。"
else
  echo "提交失败（见上面的 git 输出）。"
  exit 1
fi
