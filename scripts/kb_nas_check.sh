#!/bin/bash
# kb_nas_check.sh — 看飞牛 NAS 上的知识中枢仓库有没有新东西（定时巡检用，只读，不改 NAS、不改本机）
#
# 为什么要有它：NAS 上的 DSH 会自己审计、改代码、提交；主线这边需要定时去看一眼：
#   - 它在改还没提交（工作区脏） → 不动，等它收工
#   - 提交了、本机还没合过     → 提示 new-commits，由巡检的智能体按 docs/NAS-更新巡检.md 同步
#   - 已经合过                 → up-to-date，什么都不做
#
# 用法：
#   ./scripts/kb_nas_check.sh
# 输出（每行一个 KEY=VALUE，便于智能体判断；最后一行 STATUS=）：
#   NAS_HEAD / NAS_BRANCH / NAS_VERSION / NAS_DIRTY / NAS_LAST
#   LOCAL_HEAD / LOCAL_BRANCH / LOCAL_VERSION / LOCAL_DIRTY
#   STATUS=up-to-date | new-commits | updating | error
# 退出码：0 正常（不论 STATUS 是什么）；2 本机缺少 ~/bin/nas 或 SSH 拿不到 NAS 状态
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# 主机与远端仓库路径是本机配置，不写进开源仓库：~/.config/knowledgehub/nas-watch.env
CONF="${KB_NAS_WATCH_CONF:-$HOME/.config/knowledgehub/nas-watch.env}"
[ -f "$CONF" ] && . "$CONF"
NAS="${KB_NAS_HELPER:-$HOME/bin/nas}"
NAS_REPO="${KB_NAS_REPO:-}"

emit_error() {
  echo "STATUS=error"
  echo "ERROR=$1"
  exit 2
}

[ -x "$NAS" ] || emit_error "找不到免交互执行 NAS 命令的助手：$NAS"
[ -n "$NAS_REPO" ] || emit_error "未配置 NAS 仓库路径：请在 $CONF 写 KB_NAS_REPO=<NAS 上的仓库绝对路径>（见 docs/NAS-更新巡检.md）"

remote_cmd=$(cat <<EOF
cd "$NAS_REPO" 2>/dev/null || { echo "NAS_ERR=no-repo"; exit 0; }
echo "NAS_HEAD=\$(git rev-parse HEAD 2>/dev/null)"
echo "NAS_BRANCH=\$(git branch --show-current 2>/dev/null)"
echo "NAS_DIRTY=\$(git status --porcelain 2>/dev/null | wc -l | tr -d ' ')"
echo "NAS_VERSION=\$(sed -n '/KB_VERSION/p' config.py 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)"
echo "NAS_LAST=\$(git log -1 --format=%cI 2>/dev/null)"
echo "NAS_HANDOFF=\$(git tag --points-at HEAD 2>/dev/null | grep '^handoff-' | head -1)"
EOF
)

out=$(printf '%s' "$remote_cmd" | "$NAS" 2>/dev/null | tr -d '\r')
nas_lines=$(printf '%s\n' "$out" | grep -E '^(NAS_HEAD|NAS_BRANCH|NAS_DIRTY|NAS_VERSION|NAS_LAST|NAS_HANDOFF|NAS_ERR)=' || true)
if ! printf '%s\n' "$nas_lines" | grep -q '^NAS_HEAD='; then
  echo "STATUS=error"
  echo "ERROR=SSH 没有拿到 NAS 仓库状态（${NAS_REPO}）；原始输出："
  printf '%s\n' "$out" | head -5
  exit 2
fi

printf '%s\n' "$nas_lines"
if printf '%s\n' "$nas_lines" | grep -q '^NAS_HANDOFF=.'; then
  printf 'NAS_ROUND_DONE=yes\n'
else
  printf 'NAS_ROUND_DONE=no\n'
fi

# 本机状态（只读）
printf 'LOCAL_HEAD=%s\n' "$(git -C "$ROOT" rev-parse HEAD 2>/dev/null)"
printf 'LOCAL_BRANCH=%s\n' "$(git -C "$ROOT" branch --show-current 2>/dev/null)"
printf 'LOCAL_VERSION=%s\n' "$(sed -n '/KB_VERSION/p' "$ROOT/config.py" 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)"
printf 'LOCAL_DIRTY=%s\n' "$(git -C "$ROOT" status --porcelain 2>/dev/null | wc -l | tr -d ' ')"

nas_head=$(printf '%s\n' "$nas_lines" | sed -n 's/^NAS_HEAD=//p' | head -1)
nas_dirty=$(printf '%s\n' "$nas_lines" | sed -n 's/^NAS_DIRTY=//p' | head -1)
local_head=$(git -C "$ROOT" rev-parse HEAD 2>/dev/null)

if [ "${nas_dirty:-0}" != "0" ]; then
  echo "STATUS=updating"
  echo "提示：NAS 有 $nas_dirty 个未提交改动，DSH 可能正在改；本次不同步。"
elif [ -n "$nas_head" ] && { [ "$nas_head" = "$local_head" ] || git -C "$ROOT" merge-base --is-ancestor "$nas_head" "$local_head" 2>/dev/null; }; then
  echo "STATUS=up-to-date"
elif [ -n "$nas_head" ] && git -C "$ROOT" cat-file -e "$nas_head^{commit}" 2>/dev/null; then
  echo "STATUS=new-commits"
  echo "提示：NAS 的 $nas_head 还没合进本机 $local_head，运行 ./scripts/kb_nas_fetch.sh 取回来。"
else
  echo "STATUS=new-commits"
  echo "提示：NAS 有本机没有的提交或分叉，运行 ./scripts/kb_nas_fetch.sh 取回来。"
fi
