#!/bin/bash
# kb_nas_fetch.sh — 把 NAS 上知识中枢仓库的 master 取回本机，放到本地分支 nas-import（只取不合并）
#
# 用法：
#   ./scripts/kb_nas_fetch.sh            # NAS 工作区干净才取
#   ./scripts/kb_nas_fetch.sh --force    # NAS 工作区脏也取（只读 NAS 的已提交历史，不动它的工作区）
#   KB_NAS_BRANCH=personal-1.6.6 ./scripts/kb_nas_fetch.sh  # 指定 NAS 分支（默认 master）
#
# 它做什么：在 NAS 上 git bundle create → scp 回本机 → git fetch 到 refs/heads/nas-import。
# 合并、改版本、测试、发版由人（或巡检的智能体）按 docs/NAS-更新巡检.md 决定，脚本不自动合并。
# 注意：凭据只从 ~/bin/.nas_pass 读；不要把密码写进这个脚本。
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# 主机与远端仓库路径是本机配置，不写进开源仓库：~/.config/knowledgehub/nas-watch.env
CONF="${KB_NAS_WATCH_CONF:-$HOME/.config/knowledgehub/nas-watch.env}"
[ -f "$CONF" ] && . "$CONF"
NAS="${KB_NAS_HELPER:-$HOME/bin/nas}"
HOST="${KB_NAS_HOST:-}"
NAS_REPO="${KB_NAS_REPO:-}"
NAS_BRANCH="${KB_NAS_BRANCH:-master}"
PASS_FILE="${KB_NAS_PASS_FILE:-$HOME/bin/.nas_pass}"
FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1

[ -x "$NAS" ] || { echo "✗ 找不到 $NAS" >&2; exit 2; }
[ -f "$PASS_FILE" ] || { echo "✗ 找不到 $PASS_FILE" >&2; exit 2; }
[ -n "$HOST" ] && [ -n "$NAS_REPO" ] || { echo "✗ 未配置 NAS 主机/仓库路径：在 $CONF 写 KB_NAS_HOST=... 与 KB_NAS_REPO=...（见 docs/NAS-更新巡检.md）" >&2; exit 2; }

remote_cmd=$(cat <<EOF
cd "$NAS_REPO" || exit 3
dirty=\$(git status --porcelain | wc -l | tr -d ' ')
sha=\$(git rev-parse "$NAS_BRANCH")
echo "NAS_DIRTY=\$dirty"
echo "NAS_MASTER=\$sha"
if [ "\$dirty" != "0" ]; then
  echo "NAS_MASTER_DIRTY=1"
fi
EOF
)
info=$(printf '%s' "$remote_cmd" | "$NAS" 2>/dev/null | tr -d '\r' | grep -E '^NAS_(DIRTY|MASTER|MASTER_DIRTY)=' || true)
dirty=$(printf '%s\n' "$info" | sed -n 's/^NAS_DIRTY=//p' | head -1)
sha=$(printf '%s\n' "$info" | sed -n 's/^NAS_MASTER=//p' | head -1)
[ -n "$sha" ] || { echo "✗ 拿不到 NAS master（SSH 失败或仓库不存在）" >&2; exit 2; }
if [ "${dirty:-0}" != "0" ] && [ "$FORCE" != "1" ]; then
  echo "✗ NAS 工作区有 $dirty 个未提交改动（DSH 可能正在改）。"
  echo "  等它收工后再取；确实只要已提交历史时用 --force。"
  exit 1
fi

short=$(printf '%s' "$sha" | cut -c1-12)
remote_bundle="/tmp/kb-nas-$short.bundle"
local_bundle="${TMPDIR:-/tmp}/kb-nas-$short.bundle"

# 1) NAS 上打 bundle（只读它的仓库）
echo "→ 在 NAS 上打包 $NAS_BRANCH @ $short …"
bundle_out=$(printf 'cd %s && git bundle create %s %s 2>&1; echo "NAS_BUNDLE_RC=$?"' "$NAS_REPO" "$remote_bundle" "$NAS_BRANCH" | "$NAS" 2>&1 | tr -d '\r')
if ! printf '%s\n' "$bundle_out" | grep -q '^NAS_BUNDLE_RC=0$'; then
  echo "✗ NAS 上 git bundle 失败：$(printf '%s\n' "$bundle_out" | tail -3)" >&2
  exit 2
fi

# 2) 把 bundle 取回本机（SSH_ASKPASS 免 PTY；密码只从文件读、不打印）
# 2026-12-15：本机可用 PTY 耗尽时 expect 的 spawn ssh/scp 会报 "no more ptys"，
# 这里改用 OpenSSH 自带的 SSH_ASKPASS（SSH_ASKPASS_REQUIRE=force），不占 PTY。
tmp_ask=$(mktemp "${TMPDIR:-/tmp}/kb-nas-askpass.XXXXXX") || { echo "✗ mktemp 失败" >&2; exit 2; }
printf '#!/bin/bash\nexec cat %q\n' "$PASS_FILE" > "$tmp_ask"
chmod 700 "$tmp_ask"
tmp_err=$(mktemp "${TMPDIR:-/tmp}/kb-nas-ssh.XXXXXX")
SSH_ASKPASS="$tmp_ask" SSH_ASKPASS_REQUIRE=force DISPLAY="${DISPLAY:-:0}" \
  ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
      -o PreferredAuthentications=password -o PubkeyAuthentication=no -o ConnectTimeout=15 \
      "${KB_NAS_SSH_USER:-kevin}@$HOST" "cat $remote_bundle" > "$local_bundle" 2>"$tmp_err"
ssh_rc=$?
rm -f "$tmp_ask"
if [ "$ssh_rc" != 0 ] || [ ! -s "$local_bundle" ]; then
  echo "✗ SSH 取 bundle 失败：$(tail -3 "$tmp_err" 2>/dev/null)" >&2
  rm -f "$tmp_err" "$local_bundle"
  exit 2
fi
rm -f "$tmp_err"
# 3) 取进本地 nas-import 分支（不合并、不动工作区）
git -C "$ROOT" fetch --force "$local_bundle" "$NAS_BRANCH:refs/heads/nas-import" || {
  echo "✗ git fetch bundle 失败" >&2; exit 2; }
# 远端 /tmp 的 bundle 用完就删
printf 'rm -f %s' "$remote_bundle" | "$NAS" >/dev/null 2>&1 || true

new_count=$(git -C "$ROOT" rev-list --count "HEAD..nas-import" 2>/dev/null || echo "?")
echo "✓ 已取回 NAS ${NAS_BRANCH}（${sha}）到本地分支 nas-import（${local_bundle}）"
echo "  相对当前 HEAD（$(git -C "$ROOT" rev-parse --short HEAD)）领先 $new_count 个提交："
git -C "$ROOT" log --oneline "HEAD..nas-import" | head -20
echo
echo "下一步按 docs/NAS-更新巡检.md：审阅 → 合并 → 改版本号/CHANGELOG → 测试 → 打包 → 发布。"
