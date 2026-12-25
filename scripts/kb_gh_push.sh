#!/bin/bash
# kb_gh_push.sh — 把主线推到 GitHub 镜像
#
# 为什么不能直接 git push：这台机器 -> github.com:443 的路径对**持续传输**会被掐。
# 不是 IP 被封（换 IP 没用，逐 IP 探测全是「连上、返回 200、然后卡死」）：
#   - https://github.com/    返回真页面，收到 64KB 后停住 -> git push 传 pack 必然断
#   - https://api.github.com 0.9 秒正常
#   - ssh.github.com:443     秒连上，git ls-remote 4.7 秒列完所有引用
# 所以传输改走 **SSH over 443**（ssh.github.com），它在另一条入口上，不经过 github.com。
#
# 通道优先级：
#   1) SSH over 443（默认，需要 ~/.config/knowledgehub/gh_deploy_key，仓库的 deploy key）
#   2) HTTPS + 钉 IP（旧办法，SSH 不通时兜底；对持续传输仍可能卡死）
#
# 用法：
#   ./scripts/kb_gh_push.sh                 # 推当前分支到 GitHub main，并补推 tag
#   ./scripts/kb_gh_push.sh --tags-only     # 只补推 tag
#   ./scripts/kb_gh_push.sh --dry-run       # 只探测通道 + 看要推什么
#   ./scripts/kb_gh_push.sh --via https     # 强制走旧的 HTTPS 钉 IP
#   ./scripts/kb_gh_push.sh --via ssh       # 强制走 SSH（默认）
#   ./scripts/kb_gh_push.sh --force         # 只在用户明确批准重写远端历史时用：main 与 tag 加强制覆盖
#
# 默认永不强推（用户 2026-12-13 规则：禁止强制覆盖推送）；--force 必须显式给出。
# 退出码：0 成功 / 1 两条通道都不通 / 2 用法错误 / 3 git push 失败
set -u
cd "$(dirname "$0")/.." || exit 2

REPO_SLUG="${KB_GH_SLUG:-ningxialaofnag/knowledge}"
KEY="${KB_GH_KEY:-$HOME/.config/knowledgehub/gh_deploy_key}"
SSH_HOST="${KB_GH_SSH_HOST:-ssh.github.com}"
SSH_PORT="${KB_GH_SSH_PORT:-443}"
SSH_REMOTE="kbghssh"          # 脚本自建的远端，URL 走 SSH
MODE="push"
VIA="ssh"
FORCE="0"

for arg in "$@"; do
  case "$arg" in
    --tags-only) MODE="tags" ;;
    --dry-run)   MODE="dry" ;;
    --via)       : ;;
    https)       VIA="https" ;;
    ssh)         VIA="ssh" ;;
    --force)     FORCE="1" ;;
    -h|--help)   sed -n '2,24p' "$0"; exit 0 ;;
    *)           echo "未知参数: ${arg}（--tags-only / --dry-run / --via https|ssh / --force）" >&2; exit 2 ;;
  esac
done

export GIT_TERMINAL_PROMPT=0
MASK() { sed -E 's#(https://)[^@/]+@#\1***@#g'; }

# ---------- 通道 1：SSH over 443 ----------
ssh_ready() {
  [ -f "$KEY" ] || return 1
  export GIT_SSH_COMMAND="ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes \
    -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 -p $SSH_PORT"
  git remote get-url "$SSH_REMOTE" >/dev/null 2>&1 \
    || git remote add "$SSH_REMOTE" "ssh://git@$SSH_HOST:$SSH_PORT/$REPO_SLUG.git"
  git ls-remote --heads "$SSH_REMOTE" >/dev/null 2>&1
}

# ---------- 通道 2：HTTPS + 钉 IP（旧办法，兜底） ----------
IPS="20.205.243.166 20.6.7.17 20.29.134.23 20.199.39.232 20.217.135.5 4.208.26.197
     20.27.177.113 20.200.245.247 20.207.73.82 4.237.22.38 140.82.112.3 140.82.113.3
     140.82.114.3 140.82.116.3 140.82.121.3"
pick_ip() {
  for ip in $IPS; do
    code=$(curl -s -o /dev/null --max-time 4 -w '%{http_code}' \
             --resolve "github.com:443:$ip" https://github.com/ 2>/dev/null)
    [ -n "$code" ] && [ "$code" != "000" ] && { echo "$ip"; return 0; }
  done
  return 1
}

if [ "$VIA" = "ssh" ]; then
  echo "[gh] 通道：SSH over ${SSH_PORT} → ${SSH_HOST}"
  if ssh_ready; then
    REMOTE="$SSH_REMOTE"; GIT_CFG=()
  else
    echo "[gh] ✗ SSH 通道不通（密钥缺失或端口被挡）：$KEY"
    echo "[gh]   修复：生成并登记 deploy key（PAT 在 ~/.config/knowledgehub/github_pat）"
    echo "[gh]     ssh-keygen -t ed25519 -N '' -f $KEY"
    echo "[gh]     python3 scripts/kb_gh_key.py"
    echo "[gh] 试 HTTPS 兜底：--via https"
    exit 1
  fi
else
  echo "[gh] 通道：HTTPS + 钉 IP（旧办法，持续传输可能被掐）"
  git remote get-url gh >/dev/null 2>&1 || { echo "[gh] 没有远端 gh"; exit 2; }
  IP=$(pick_ip) || { echo "[gh] ✗ 一个 github.com IP 都连不上"; exit 1; }
  echo "[gh] 用 $IP"
  REMOTE="gh"
  GIT_CFG=(-c "http.https://github.com:443.curloptResolve=github.com:443:$IP" \
           -c "http.https://github.com:443.proxy=" \
           -c "http.https://github.com:443.version=HTTP/1.1")
fi

# bash 3.2（macOS 自带）在 set -u 下展开空数组会报 unbound variable，
# 所以统一走这个包装，别直接写 "${GIT_CFG[@]}"。
gitc() { if [ "${#GIT_CFG[@]}" -gt 0 ]; then git "${GIT_CFG[@]}" "$@"; else git "$@"; fi; }
# 只有显式 --force 才加强制覆盖；默认路径与以前完全一致（不强推）。
push_remote() { if [ "$FORCE" = "1" ]; then gitc push --force "$@"; else gitc push "$@"; fi; }

BRANCH=$(git rev-parse --abbrev-ref HEAD)

if [ "$MODE" = "dry" ]; then
  echo "[gh] 远端现状："; gitc ls-remote --heads "$REMOTE" | head -3
  echo "[gh] 待推提交："; git log --oneline -1 HEAD
  echo "[gh] 版本：$(grep -oE "VERSION = _env\('KB_VERSION', '[0-9.]+'\)" config.py | grep -oE '[0-9]+\.[0-9]+\.[0-9]+')"
  exit 0
fi

rc=0
LOG=$(mktemp)
if [ "$FORCE" = "1" ]; then
  echo "[gh] ⚠ --force：将强制覆盖远端 main 与同名 tag；仅在用户明确批准历史重写时使用"
fi
if [ "$MODE" != "tags" ]; then
  echo "[gh] 推 $BRANCH → main"
  if ! push_remote "$REMOTE" "$BRANCH:main" >"$LOG" 2>&1; then rc=3; fi
  MASK <"$LOG" | tail -4
fi
echo "[gh] 补推 tag"
if ! push_remote "$REMOTE" --tags >"$LOG" 2>&1; then [ "$rc" -eq 0 ] && rc=3; fi
MASK <"$LOG" | tail -3
rm -f "$LOG"

LOCAL_SHA=$(git rev-parse HEAD)
REMOTE_SHA=$(gitc ls-remote --heads "$REMOTE" 2>/dev/null | awk '/refs\/heads\/main$/{print $1}')
if [ "$rc" -eq 0 ] && [ -n "$REMOTE_SHA" ] && [ "$REMOTE_SHA" = "$LOCAL_SHA" ]; then
  echo "[gh] ✓ 已同步 → https://github.com/$REPO_SLUG"
  echo "[gh]   远端 main = ${REMOTE_SHA}（与本地 HEAD 一致）"
  echo "[gh]   版本 $(grep -oE "VERSION = _env\('KB_VERSION', '[0-9.]+'\)" config.py | grep -oE '[0-9]+\.[0-9]+\.[0-9]+')"
else
  echo "[gh] ✗ 未同步（本地 $LOCAL_SHA / 远端 ${REMOTE_SHA:-读不到}）。判断卡在哪一层："
  echo "[gh]   api 层：curl -s -o /dev/null -w '%{http_code}' https://api.github.com/repos/$REPO_SLUG"
  echo "[gh]   ssh 层：ssh -T -p $SSH_PORT -i $KEY git@$SSH_HOST"
  echo "[gh]   若 ssh 层正常而 git push 仍断，说明是传输被掐，改走 --via https 或换个时段"
fi
exit "$rc"
