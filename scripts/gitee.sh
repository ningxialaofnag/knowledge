#!/bin/bash
# gitee.sh — 知识中枢 ↔ Gitee 的推送/拉取入口
#
# 为什么要有这个脚本：本地分支叫 macos，公开仓库的默认分支叫 main。
# 直接用 git push 会推成 macos 分支、`git pull` 又不知道该拉哪个，
# 每次都要记一条 refspec；这里把它固定成两条命令，谁都不会推错。
#
# 用法：
#   ./scripts/gitee.sh status      # 看本地状态 + 远端 refs（默认）
#   ./scripts/gitee.sh push        # 提交当前分支 → 远端 main（绝不带 --force）
#   ./scripts/gitee.sh pull        # 远端 main → 合并进当前分支（--no-rebase）
#   ./scripts/gitee.sh check       # 只检查令牌/连通性，不动仓库
#   ./scripts/gitee.sh secrets     # 只扫敏感信息（个人微信/手机/内网 IP/密钥）
#
# 规矩（用户 2026-12-13 明确）：禁止强制覆盖推送。本脚本没有任何 force 选项，
# 也别自己补 -f / --force —— 远端历史被别人拉走之后，覆盖是不可逆的。
set -u
cd "$(dirname "$0")/.." || exit 1

REMOTE=gitee
REMOTE_BRANCH=main
CRED_FILE="$HOME/.config/knowledgehub/git-credentials"
TOKEN_FILE="$HOME/.config/knowledgehub/gitee-token"

die() { echo "[gitee] $*" >&2; exit 1; }

need_cred() {
  [ -s "$TOKEN_FILE" ] || die "缺少令牌文件 $TOKEN_FILE（内容就是 Gitee 私人令牌，一行）。见 docs/开源-Gitee仓库.md"
  if [ ! -s "$CRED_FILE" ]; then
    die "缺少凭据文件 ${CRED_FILE}。按 docs/开源-Gitee仓库.md 的「凭据」一节重建（0600）。"
  fi
  chmod 600 "$TOKEN_FILE" "$CRED_FILE" 2>/dev/null || true
}

case "${1:-status}" in
  check)
    need_cred
    git ls-remote "$REMOTE" >/dev/null 2>&1 \
      || die "连不上或认证失败：先看 docs/开源-Gitee仓库.md 的「排障」。"
    echo "[gitee] 令牌有效，远端可读："
    git ls-remote --heads "$REMOTE"
    ;;

  status)
    echo '--- 本地 ---'
    git status -sb
    echo "--- 远端（$REMOTE/${REMOTE_BRANCH}）---"
    need_cred
    git ls-remote --heads "$REMOTE" 2>/dev/null || echo '（读不到远端，令牌可能失效）'
    ;;

  secrets)
    bash scripts/secret_scan.sh
    ;;

  push)
    need_cred
    # 开源硬闸门（用户 2026-12-13）：当前 HEAD 树里不许有个人秘密/凭据
    if ! bash scripts/secret_scan.sh --rev HEAD >/tmp/.gitee_secret.out 2>&1; then
      echo '[gitee] 拒绝推送：HEAD 里有敏感信息' >&2
      grep -E '^✗|^    ' /tmp/.gitee_secret.out | head -20 >&2
      exit 3
    fi
    # 用户规矩：一件改动 = 一次提交。工作区不干净就别推，先交代清楚。
    if [ -n "$(git status --porcelain)" ]; then
      echo '[gitee] 工作区不干净，先提交（./scripts/kbc.sh "标题"）再推：' >&2
      git status --short >&2
      exit 2
    fi
    BRANCH=$(git rev-parse --abbrev-ref HEAD)
    echo "[gitee] 推送 $BRANCH → $REMOTE/$REMOTE_BRANCH"
    # 永远不带 -f/--force；万一远端有新提交，这里会失败，按提示先 pull
    git push "$REMOTE" "HEAD:$REMOTE_BRANCH" || {
      echo '[gitee] 推送失败。如果提示 non-fast-forward：先 ./scripts/gitee.sh pull 再推。' >&2
      echo '[gitee] 绝对不要用 --force 绕过。' >&2
      exit 1
    }
    ;;

  pull)
    need_cred
    BRANCH=$(git rev-parse --abbrev-ref HEAD)
    echo "[gitee] 拉取 $REMOTE/$REMOTE_BRANCH → $BRANCH（--no-rebase，冲突留给你看）"
    git pull --no-rebase "$REMOTE" "$REMOTE_BRANCH"
    ;;

  *)
    sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
    exit 1
    ;;
esac
