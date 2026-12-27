#!/bin/bash
# kb_sync_all.sh — 本机总闸：把「已发布」的项目同步到它们的 Gitee / GitHub 镜像
#
# 为什么需要它：
#   1. Gitee 和 GitHub 之间不可能互相自动同步（Gitee 的「镜像」只能从 GitHub 拉，
#      GitHub 没有「从外部拉」的功能）。自动同步只能发生在这台 Mac 上。
#   2. 这台机器到 github.com 的 443 是间歇性被挡的：一堆 IP 里通常只有一两个能通，
#      且隔天会换。所以每次推送前先探一个能通的 IP，用 CURLOPT_RESOLVE 钉住。
#      2026-12-27 S-712：HTTPS 只适合短探测，git ls-remote / push 会被掐；GitHub
#      先走 SSH over 443（与 kb_gh_push.sh 同一条通道），不通再退回钉 IP。
#   3. ~/.gitconfig 里有一条 url.https://github.com/.insteadOf https://github.com/
#      把 GitHub 地址改写成 gh-proxy.com（第三方加速站）。push 走它会失败，还会把
#      token 送给第三方。所以脚本把 GitHub 远端统一改写成 https://github.com:443/...
#      （带显式端口，不匹配那条改写规则）。
#
# 重要：清单里只放「已经到发布期的项目」。没改完、不想公开的项目不要加。
#       加一个项目 = 在清单里加一行路径（外加给那个仓库配好 gitee/github 远端）。
#
# 用法：
#   ./scripts/kb_sync_all.sh              # 同步清单里全部项目（launchd 每 30 分钟调一次）
#   ./scripts/kb_sync_all.sh --dry-run    # 只报告谁落后、要推什么，不真推
#   ./scripts/kb_sync_all.sh --discover   # 扫描家目录，列出各仓库已配的远端（挑项目用）
#   ./scripts/kb_sync_all.sh --repo <路径> # 只同步指定仓库
#
# 发布主线闸门（S-715，2026-12-28）：只同步发布主线分支（默认 sync-055 / main /
#   master，可用环境变量 KB_SYNC_PUBLISH_BRANCHES 覆盖）。当前分支是临时验证分支
#   或 detached HEAD 时整个仓库本轮跳过，不推任何远端，避免把临时提交推到远端 main。
#
# 清单：~/.config/knowledgehub/sync-repos.conf（每行一个仓库绝对路径，# 为注释）
# 日志：~/Library/Logs/kbsync.log
# 凭据：~/.config/knowledgehub/git-credentials（git credential.helper=store 指向它）
# 退出码：0 全部成功 / 1 有失败 / 2 用法或环境错误 / 3 拿不到锁
set -u

CONF="${KB_SYNC_CONF:-$HOME/.config/knowledgehub/sync-repos.conf}"
LOG="${KB_SYNC_LOG:-$HOME/Library/Logs/kbsync.log}"
LOCK="${TMPDIR:-/tmp}/kbsync.lock.d"
export GIT_TERMINAL_PROMPT=0

mkdir -p "$(dirname "$LOG")" 2>/dev/null

log() { printf '%s %s\n' "$(date '+%F %T')" "$*" >>"$LOG"; }
say() { printf '%s\n' "$*"; log "$*"; }

[ -f "$LOG" ] && [ "$(wc -l <"$LOG" 2>/dev/null || echo 0)" -gt 2000 ] && {
  tail -500 "$LOG" >"$LOG.tmp" && mv "$LOG.tmp" "$LOG"
}

# ---------- 单实例锁（macOS 没有 flock） ----------
if ! mkdir "$LOCK" 2>/dev/null; then
  if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +120 2>/dev/null)" ]; then
    log "[锁] 旧锁超过 2 小时，判僵死清掉"
    rm -rf "$LOCK"; mkdir "$LOCK" 2>/dev/null || { echo "拿不到锁"; exit 3; }
  else
    echo "另一个 kb_sync_all 正在跑，跳过"; exit 0
  fi
fi
trap 'rm -rf "$LOCK"' EXIT

# ---------- GitHub IP 探测（惰性） ----------
GH_IPS="20.205.243.166 20.6.7.17 20.29.134.23 20.199.39.232 20.217.135.5 4.208.26.197
        20.27.177.113 20.200.245.247 20.207.73.82 4.237.22.38 140.82.112.3 140.82.113.3
        140.82.114.3 140.82.116.3 140.82.121.3 20.26.156.215 20.233.83.145 20.175.192.147
        20.201.28.151 20.248.137.48 192.30.255.112"
GH_IP=""
GH_CFG=()
GATE_STATE=0

probe_gh() {
  [ -n "$GH_IP" ] && return 0
  local ip code
  for ip in $GH_IPS; do
    code=$(curl -s -o /dev/null --max-time 5 -w '%{http_code}' \
             --resolve "github.com:443:$ip" https://github.com/ 2>/dev/null)
    if [ -n "$code" ] && [ "$code" != "000" ]; then
      GH_IP="$ip"
      GH_CFG=(-c "http.https://github.com:443.curloptResolve=github.com:443:$ip"
              -c "http.https://github.com:443.proxy="
              -c "http.https://github.com:443.version=HTTP/1.1")
      log "[gh] 用 IP $ip"
      return 0
    fi
  done
  return 1
}

# 把任意 GitHub 远端地址（含 gh-proxy/ghfast 前缀、ssh 形式）规范成 github.com:443 形式
norm_gh_url() {
  local u="$1" rest
  u="${u#https://gh-proxy.com/}"
  u="${u#https://ghfast.top/}"
  u="${u#https://hub.fastgit.org/}"
  u="${u#ssh://}"
  u="${u#git@}"
  u="${u#https://}"
  case "$u" in
    *github.com*) rest="${u#*github.com}" ;;
    *) printf '%s' "$1"; return 0 ;;
  esac
  rest="${rest#:443}"
  rest="${rest#:}"
  rest="${rest#/}"
  case "$rest" in *.git) ;; *) rest="$rest.git" ;; esac
  printf 'https://github.com:443/%s' "$rest"
}

# ---------- GitHub SSH over 443（首选；与 kb_gh_push.sh 同一条通道） ----------
GH_SSH_KEY="${KB_GH_KEY:-$HOME/.config/knowledgehub/gh_deploy_key}"
GH_SSH_HOST="${KB_GH_SSH_HOST:-ssh.github.com}"
GH_SSH_PORT="${KB_GH_SSH_PORT:-443}"
GH_SSH_PRE=()

# 把任意 GitHub 远端地址（含 gh-proxy/ghfast 前缀、ssh 形式）规范成 SSH over 443 地址
gh_ssh_url() {
  local h rest
  h=$(norm_gh_url "${1:-}")
  case "$h" in
    https://github.com:443/*) rest="${h#https://github.com:443/}" ;;
    *) printf '%s' "${1:-}"; return 0 ;;
  esac
  printf 'ssh://git@%s:%s/%s' "$GH_SSH_HOST" "$GH_SSH_PORT" "$rest"
}

# 只用部署密钥做一次 ls-remote 探测；通了才把 SSH 配置放进 GH_SSH_PRE
gh_ssh_ready() {
  local repo="$1" url="$2"
  [ -f "$GH_SSH_KEY" ] || return 1
  GH_SSH_PRE=(-c "core.sshCommand=ssh -i $GH_SSH_KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 -p $GH_SSH_PORT")
  git "${GH_SSH_PRE[@]}" -C "$repo" ls-remote --heads "$url" >/dev/null 2>&1
}

# ---------- 推送前的安全闸门 ----------
# 定时器每 30 分钟把「已提交」的内容公开，一旦某次提交误带密钥，我还没看一眼就出去了。
# 所以闸门放在推送前而不是提交前：命中就整仓库不推（Gitee 与 GitHub 一起停），日志只记
# 「文件:行号」，不记命中原文 —— 日志本身不能变成二次泄露源。
GATE_PAT='BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|(password|passwd|pwd|secret|api[_-]?key|access[_-]?key|token)[[:space:]]*[:=][[:space:]]*["'"'"'][^"'"'"']{6,}["'"'"']|(^|[^0-9])192\.168\.[0-9]{1,3}\.[0-9]{1,3}([^0-9]|$)|(^|[^0-9.])10\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}([^0-9]|$)|(^|[^0-9])172\.(1[6-9]|2[0-9]|3[01])\.[0-9]{1,3}\.[0-9]{1,3}([^0-9]|$)|(^|[^0-9])1[3-9][0-9]{9}([^0-9]|$)'
# 白名单只放「明确是占位/保留值/已知误报上下文」，别把 test 这种词放进来：
# 踩过一次 —— 过滤器作用在带路径的输出上，文件名里的 test 把整行放过，假密钥真的推出去了。
GATE_ALLOW='fake|dummy|example|placeholder|your_|changeme|change-me|xxx|<[A-Z_]+>|192\.0\.2\.|127\.0\.0\.1|dmsetup|linear [0-9]+|wrong-|file-secret|e2e-token|test-token|wc-token|t-test|mock-|sample-'
GATE_SKIP='*.png|*.jpg|*.jpeg|*.gif|*.webp|*.ico|*.woff|*.woff2|*.ttf|*.zip|*.gz|*.fpk|*.dmg|*.pdf|*.docx|*.pptx|*.xlsx'

gate_repo() {
  local repo="$1" rsha="$2" out bad=0 files hit="" f tmp
  # ① 项目自带扫描器（有就用它的规则，更懂本项目）
  if [ -x "$repo/scripts/secret_scan.sh" ]; then
    tmp="$(mktemp "${TMPDIR:-/tmp}/kbgate.XXXXXX")"
    if ! ( cd "$repo" && ./scripts/secret_scan.sh --rev HEAD ) >"$tmp" 2>&1; then
      say "[闸门] ✗ $(basename "$repo") 项目自带 secret_scan 报阻断"
      head -15 "$tmp" | sed 's/^/    /' | while IFS= read -r l; do log "  $l"; done
      bad=1
    fi
    rm -f "$tmp"
  fi
  # ② 通用规则：只扫本轮真正要公开出去的文件
  if [ -n "$rsha" ] && git -C "$repo" cat-file -e "${rsha}^{commit}" 2>/dev/null; then
    files=$(git -C "$repo" diff --name-only "$rsha..HEAD" 2>/dev/null)
  else
    files=$(git -C "$repo" ls-files 2>/dev/null)
  fi
  [ -z "$files" ] && { [ "$bad" = 0 ] && return 0 || return 1; }

  while IFS= read -r f; do
    [ -z "$f" ] && continue
    [ -f "$repo/$f" ] || continue
    case "$f" in $GATE_SKIP) continue ;; esac
    # -h（不带路径）+ 白名单只过滤内容；截取行号做日志
    out=$(grep -h -I -n -E "$GATE_PAT" -- "$repo/$f" 2>/dev/null \
          | grep -Eiv "$GATE_ALLOW" | cut -d: -f1 | tr '\n' ' ')
    [ -n "$out" ] && hit="${hit}    ${f}: ${out}
"
  done <<EOF
$files
EOF

  if [ -n "$hit" ]; then
    say "[闸门] ✗ $(basename "$repo") 待推送内容里疑似有密钥/内网地址，本轮不推"
    printf '%s' "$hit" | head -12 | while IFS= read -r l; do log "$l"; done
    bad=1
  fi
  return "$bad"
}

# ---------- 同步一个仓库 ----------
sync_repo() {
  local repo="$1" dry="$2" rc=0
  repo="${repo%/}"
  [ -d "$repo/.git" ] || { say "[跳过] $repo 不是 git 仓库"; return 1; }

  local name branch dirty
  name=$(basename "$repo")
  branch=$(git -C "$repo" rev-parse --abbrev-ref HEAD 2>/dev/null) || { say "[跳过] $name 取不到分支"; return 1; }
  # S-715：定时同步只允许从发布主线推送。临时验证分支（或 detached HEAD）一律跳过，
  # 否则会把临时提交当成当前分支推到远端默认分支（2026-12-28 00:51 的真实事故）。
  local allowed="${KB_SYNC_PUBLISH_BRANCHES:-sync-055 main master}"
  case " $allowed " in
    *" $branch "*) ;;
    *) say "[跳过] $name 当前分支 $branch 不是发布主线（允许：${allowed}），本轮不同步"
       log "[跳过] $name 当前分支 $branch 不是发布主线（允许：${allowed}），未推任何远端"
       return 0 ;;
  esac
  dirty=$(git -C "$repo" status --porcelain 2>/dev/null | head -1)
  [ -n "$dirty" ] && say "[注意] $name 工作区有未提交改动（只推已提交的部分）"

  local any=0 r url kind
  for r in $(git -C "$repo" remote 2>/dev/null); do
    url=$(git -C "$repo" remote get-url "$r" 2>/dev/null) || continue
    case "$url" in
      *gitee.com*)                                   kind=gitee ;;
      *github.com*|*gh-proxy.com*|*ghfast.top*)      kind=github ;;
      *) continue ;;
    esac
    any=1

    local push_url target lsha rsha ltags rtags
    local pre=()
    if [ "$kind" = gitee ]; then
      push_url="$url"
    else
      push_url=$(gh_ssh_url "$url")
      if gh_ssh_ready "$repo" "$push_url"; then
        pre=("${GH_SSH_PRE[@]}")
        log "[gh] 用 SSH over $GH_SSH_PORT"
      else
        push_url=$(norm_gh_url "$url")
        if ! probe_gh; then
          say "[$name] ✗ GitHub 两路都不通（SSH over $GH_SSH_PORT / HTTPS 钉 IP），先跳过 GitHub（网络间歇挡，下轮再试）"
          rc=1; continue
        fi
        pre=("${GH_CFG[@]}")
      fi
    fi

    local heads_out heads_actual
    if ! heads_out=$(git "${pre[@]+"${pre[@]}"}" -C "$repo" ls-remote --symref "$push_url" HEAD "refs/heads/*" 2>/dev/null); then
      say "[$name] ✗ $kind 读不到远端引用，无法确定安全闸门范围，本轮跳过（下轮再试）"
      rc=1; continue
    fi
    heads_actual=$(printf '%s\n' "$heads_out" | grep -v '^ref:')
    target=$(printf '%s\n' "$heads_out" | awk '/^ref:/{sub("refs/heads/","",$2); print $2; exit}')
    [ -n "$target" ] || target=main

    lsha=$(git -C "$repo" rev-parse HEAD)
    rsha=$(printf '%s\n' "$heads_actual" | awk -v ref="refs/heads/$target" '$2==ref{print $1}')
    if [ -z "$rsha" ] && [ -n "$heads_actual" ]; then
      say "[$name] ✗ $kind 远端没有分支 ${target}，无法确定安全闸门范围，本轮跳过"
      rc=1; continue
    fi
    ltags=$(git -C "$repo" tag | wc -l | tr -d ' ')
    rtags=$(git "${pre[@]+"${pre[@]}"}" -C "$repo" ls-remote --tags "$push_url" 2>/dev/null | grep -vc '\^{}')

    if [ "$lsha" = "$rsha" ] && [ "$ltags" = "$rtags" ]; then
      say "[$name] $kind 已同步（$(printf '%s' "$lsha" | cut -c1-7) / $ltags tag）"
      continue
    fi
    if [ "$dry" = 1 ]; then
      [ "$GATE_STATE" = 0 ] && { gate_repo "$repo" "$rsha" && GATE_STATE=1 || GATE_STATE=2; }
      [ "$GATE_STATE" = 2 ] && say "[$name] ⚠ 安全闸门会拦下本轮推送（按上面列出的文件处理）"
      say "[$name] $kind 落后：${branch}→$target (${rsha:0:7} → ${lsha:0:7})，tag 远端 $rtags / 本地 $ltags"
      continue
    fi

    # 真要推了：先过安全闸门（同一仓库每轮只过一遍）
    if [ "$GATE_STATE" = 2 ]; then
      say "[$name] ✗ 已因安全闸门跳过 $kind"; rc=1; continue
    fi
    if [ "$GATE_STATE" = 0 ]; then
      if gate_repo "$repo" "$rsha"; then
        GATE_STATE=1
      else
        GATE_STATE=2
        say "[$name] ✗ 安全闸门拦下：本轮不推任何远端（处理完再跑一次）"
        rc=1; continue
      fi
    fi

    if [ "$lsha" != "$rsha" ]; then
      say "[$name] → $kind 推 $branch:$target"
      if git "${pre[@]+"${pre[@]}"}" -C "$repo" push "$push_url" "$branch:refs/heads/$target"; then
        say "[$name] ✓ $kind 分支已推"
      else
        say "[$name] ✗ $kind 分支推送失败"; rc=1; continue
      fi
    fi
    if [ "$ltags" != "$rtags" ]; then
      say "[$name] → $kind 推 tag（本地 $ltags / 远端 ${rtags}）"
      if git "${pre[@]+"${pre[@]}"}" -C "$repo" push "$push_url" --tags; then
        say "[$name] ✓ $kind tag 已推"
      else
        say "[$name] ✗ $kind tag 推送失败"; rc=1
      fi
    fi
  done

  [ "$any" = 0 ] && say "[跳过] $name 没有 gitee/github 远端"
  return $rc
}

# ---------- 参数 ----------
MODE=run; ONLY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run)  MODE=dry ;;
    --discover) MODE=discover ;;
    --repo)     shift; ONLY="${1:-}" ;;
    -h|--help)  sed -n '2,32p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "未知参数：$1"; exit 2 ;;
  esac
  shift
done

if [ "$MODE" = discover ]; then
  say "=== 扫描 ~ 下 5 层内的 git 仓库 ==="
  find "$HOME" -maxdepth 5 -name .git -type d \
       -not -path '*/.Trash/*' -not -path '*/node_modules/*' -not -path '*/Library/*' 2>/dev/null \
  | sed 's|/\.git$||' | while read -r d; do
      g=""; h=""
      for r in $(git -C "$d" remote 2>/dev/null); do
        u=$(git -C "$d" remote get-url "$r" 2>/dev/null)
        case "$u" in *gitee.com*) g="$r";; *github.com*|*gh-proxy.com*|*ghfast.top*) h="$r";; esac
      done
      if [ -n "$g" ] || [ -n "$h" ]; then
        say "  [有远端] $d  gitee=${g:--} github=${h:--}"
      else
        say "  [无远端] $d"
      fi
    done
  exit 0
fi

[ -f "$CONF" ] || { say "没有清单文件 $CONF"; exit 2; }

TOTAL=0; FAIL=0
while IFS= read -r line; do
  line="${line%%#*}"
  line="$(printf '%s' "$line" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
  [ -z "$line" ] && continue
  if [ -n "$ONLY" ]; then
    [ "$(cd "$line" 2>/dev/null && pwd)" = "$(cd "$ONLY" 2>/dev/null && pwd)" ] || continue
  fi
  TOTAL=$((TOTAL+1))
  GATE_STATE=0
  if [ "$MODE" = dry ]; then D=1; else D=0; fi
  sync_repo "$line" "$D" || FAIL=$((FAIL+1))
done <"$CONF"

[ "$TOTAL" = 0 ] && { say "清单里没有要同步的仓库（${CONF}）"; exit 2; }
if [ "$MODE" = dry ]; then say "=== 预演结束：$TOTAL 个仓库，未推送 ==="; exit 0; fi
say "=== 本轮结束：$TOTAL 个仓库，失败 $FAIL 个 ==="
[ "$FAIL" = 0 ] || exit 1
exit 0
