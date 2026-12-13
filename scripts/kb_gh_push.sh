#!/bin/bash
# kb_gh_push.sh — 把主线推到 GitHub（自动挑一个当前能连通的 github.com IP）
#
# 为什么需要它：这台机器到 github.com 的 IP 是间歇性被挡的（api.github.com 正常，
# 443 经常连不上）。git 直连会挂几分钟再报 "Proxy CONNECT aborted" 或超时；
# 而 github.com 的一堆 IP 里通常只有一两个能用，且隔天会换。
# 本脚本先探测出能用的 IP，再用 git 自带的 CURLOPT_RESOLVE 把 github.com 钉到它上面推。
#
# 用法：
#   ./scripts/kb_gh_push.sh              # 推当前分支到 GitHub 的 main，并按需补推 tag
#   ./scripts/kb_gh_push.sh --tags-only  # 只补推 tag
#   ./scripts/kb_gh_push.sh --dry-run    # 只探测 IP + 看要推什么，不真推
#
# 依赖：~/config/knowledgehub/git-credentials 里有 ningxialaofnag 的 PAT（600，已配好）；
#       远端 gh 的 URL 是 https://github.com:443/...（带显式端口，绕开全局 gh-proxy 改写）。
# 退出码：0 成功 / 1 无可用 IP / 2 用法错误 / 3 git push 失败
set -u
cd "$(dirname "$0")/.." || exit 2

REMOTE="${KB_GH_REMOTE:-gh}"
MODE="${1:-push}"

IPS="20.205.243.166 20.6.7.17 20.29.134.23 20.199.39.232 20.217.135.5 4.208.26.197
     20.27.177.113 20.200.245.247 20.207.73.82 4.237.22.38 140.82.112.3 140.82.113.3
     140.82.114.3 140.82.116.3 140.82.121.3 20.26.156.215 20.233.83.145 20.175.192.147
     20.201.28.151 20.248.137.48 192.30.255.112"

git remote get-url "$REMOTE" >/dev/null 2>&1 || { echo "没有远端 $REMOTE"; exit 2; }

pick_ip() {
  for ip in $IPS; do
    code=$(curl -s -o /dev/null --max-time 5 -w '%{http_code}' \
             --resolve "github.com:443:$ip" https://github.com/ 2>/dev/null)
    if [ -n "$code" ] && [ "$code" != "000" ]; then
      echo "$ip"; return 0
    fi
  done
  return 1
}

echo "[gh] 探测可用 IP …"
IP=$(pick_ip) || { echo "[gh] ✗ 当前一个 github.com IP 都连不上；过几分钟再试（网络被间歇性挡）"; exit 1; }
echo "[gh] 用 $IP"

GIT_CFG=(-c "http.https://github.com:443.curloptResolve=github.com:443:$IP" \
         -c "http.https://github.com:443.proxy=" \
         -c "http.https://github.com:443.version=HTTP/1.1")
export GIT_TERMINAL_PROMPT=0

if [ "$MODE" = "--dry-run" ]; then
  echo "[gh] 远端现状："; git "${GIT_CFG[@]}" ls-remote --heads --tags "$REMOTE" | head -5
  echo "[gh] 本地待推："; git log --oneline "@{u}..HEAD" 2>/dev/null | head -5 || true
  exit 0
fi

BRANCH=$(git rev-parse --abbrev-ref HEAD)
rc=0
if [ "$MODE" != "--tags-only" ]; then
  echo "[gh] 推 $BRANCH → main"
  git "${GIT_CFG[@]}" push "$REMOTE" "$BRANCH:main" || rc=3
fi
echo "[gh] 补推 tag"
git "${GIT_CFG[@]}" push "$REMOTE" --tags || rc=3

if [ "$rc" = 0 ]; then
  echo "[gh] ✓ 完成：https://github.com/ningxialaofnag/knowledge"
else
  echo "[gh] ✗ 推送失败（退出码 ${rc}）"
fi
exit "$rc"
