#!/bin/bash
# secret_scan.sh — 敏感信息扫描（开源仓库的硬闸门）
#
# 用户 2026-12-13 定：开源出去的只是「软件」，个人秘密一律不进库——
# 个人微信/手机号、内网 IP、NAS 私有路径、任何 Key/令牌/密码、私钥。
# 软件装到别人机器上，联系方式由部署者用环境变量自己填。
#
# 用法：
#   ./scripts/secret_scan.sh             # 扫工作区中所有被 git 跟踪的文件
#   ./scripts/secret_scan.sh --staged    # 只扫暂存区（pre-commit 调用）
#   ./scripts/secret_scan.sh --rev HEAD  # 扫某个提交的树（push 前调用）
#
# 退出码：0 = 干净；1 = 有阻断项；2 = 用法错误
#
# 判定分两级：
#   BLOCK 直接拒绝提交/推送
#   WARN  只提示，不拦截（例如 NAS 部署路径，属公开源码可接受）
#
# 误报处理：确实需要保留的样例值请写成占位形式（your_xxx / <TOKEN> / 空串），
# 而不是往白名单里加文件——白名单只放第三方压缩库。

set -u
cd "$(dirname "$0")/.." || exit 2

MODE="${1:-worktree}"
REV="${2:-HEAD}"

# 第三方压缩库/构建产物：里面是别人的代码，不参与判定
EXCLUDE=(
  ':!static/*.min.js'
  ':!static/*.map'
  ':!**/*.min.js'
  ':!**/*.map'
)

# 明确是占位/测试值的内容不算泄露：test / fake / dummy / example / your_ / xxx /
# placeholder / change-me / <大写占位>。S-575 起所有 BLOCK 规则默认用 content 模式：
# 只看行内容、不看文件路径（S-567 先从内网 IP 规则开始），行内容里写明占位标记的
# 仍放行。WARN 规则保持整行判断，不受影响。
PLACEHOLDER_RE='test|fake|dummy|example|placeholder|your_|changeme|change-me|xxx|<[A-Z_]+>'

run_git_grep() {
  # $1 是 -E 正则；$2 可选：命中行里出现这个正则就放过（已知误报的上下文）
  # $3 可选：占位豁免范围 line（默认，整行含路径）| content（只看行内容）| value（只看命中片段本身）
  # 输出 "文件:行号"（不打印命中原文，避免二次泄露）
  local pat="$1" ctx="${2:-}" scope="${3:-line}" raw
  if [ "$MODE" = "--rev" ]; then
    raw="$(git grep -n -I -E "$pat" "$REV" -- . "${EXCLUDE[@]}" 2>/dev/null)"
  elif [ "$MODE" = "--staged" ]; then
    # -H 是必须的：暂存区常常只改一个文件，单文件 grep 默认不打印文件名前缀，
    # 于是 $ctx 白名单（如 README\.md）匹配不到路径，作者本人指定公开的联系方式
    # 反被当成泄露拦下。加 -H 后输出恒为「文件:行号:内容」，与 git grep 一致。
    raw="$(git diff --cached --name-only --diff-filter=ACMR -z 2>/dev/null \
      | xargs -0 -r grep -I -H -n -E "$pat" -- 2>/dev/null)"
  else
    raw="$(git grep -n -I -E "$pat" -- . "${EXCLUDE[@]}" 2>/dev/null)"
  fi
  [ -z "$raw" ] && return 0
  if [ -n "$ctx" ]; then
    raw="$(printf '%s\n' "$raw" | grep -Ev "$ctx" 2>/dev/null)"
    [ -z "$raw" ] && return 0
  fi
  if [ "$scope" = "content" ]; then
    # 去掉「路径:行号:」前缀后再做占位豁免，路径里的 test 等字样不再豁免整行
    printf '%s\n' "$raw" | while IFS= read -r l; do
      body="$(strip_body "$l")"
      if ! printf '%s' "$body" | grep -Eiq "$PLACEHOLDER_RE"; then
        printf '%s\n' "$l" | cut -d: -f1,2
      fi
    done
    return 0
  fi
  if [ "$scope" = "value" ]; then
    # S-574：只看规则实际命中的片段本身（不含路径、不看整行其它字）。
    # 一行里有多个命中片段时，只要有一个不是占位值就报。
    printf '%s\n' "$raw" | while IFS= read -r l; do
      body="$(strip_body "$l")"
      m="$(printf '%s' "$body" | grep -oE "$pat" 2>/dev/null)"
      [ -z "$m" ] && continue
      if printf '%s\n' "$m" | grep -Eivq "$PLACEHOLDER_RE"; then
        printf '%s\n' "$l" | cut -d: -f1,2
      fi
    done
    return 0
  fi
  printf '%s\n' "$raw" | grep -Eiv "$PLACEHOLDER_RE" | cut -d: -f1,2
}

strip_body() {
  if [ "$MODE" = "--rev" ]; then
    # --rev 输出是「REV:路径:行号:内容」，先剥 REV: 再剥 路径:行号:
    printf '%s' "$1" | sed -E 's/^[^:]+://' | sed -E 's/^[^:]+:[0-9]+://'
  else
    printf '%s' "$1" | sed -E 's/^[^:]+:[0-9]+://'
  fi
}

hits=0
warns=0

block() {
  local name="$1" pat="$2" ctx="${3:-}" scope="${4:-content}" out
  out="$(run_git_grep "$pat" "$ctx" "$scope")"
  if [ -n "$out" ]; then
    echo "✗ [阻断] ${name}"
    echo "$out" | sed 's/^/    /' | head -20
    hits=$((hits + 1))
  fi
}

warn() {
  local name="$1" pat="$2" out
  out="$(run_git_grep "$pat")"
  if [ -n "$out" ]; then
    echo "· [提示] ${name}（公开源码可接受；确认不是私有部署信息）"
    echo "$out" | sed 's/^/    /' | head -10
    warns=$((warns + 1))
  fi
}

echo "[secret] 扫描范围：${MODE}${REV:+ ${REV}}"

# ---------- BLOCK：个人身份信息 ----------
# 字面量拆成 [6]，避免扫描器扫到自己的规则行
# 个人微信号：README 的「联系」一节是作者本人指定对外公开的商务联系方式（2026-12-13 定），
# 只放行这两份公开首页（README.md / README.en.md）；其它文件里出现一律阻断。
block "个人微信号"            'fangzn[6]00795' 'README(\.en)?\.md' value
# 误报样例：台账里引 dmsetup 输出「0 12345678901 linear 8:97」——11 位扇区数长得像手机号。
# 这类「设备表/块数」上下文放过（$3 是放过上下文的正则），别为了它把整体门槛放松。
# 十六进制哈希、版本锁定表里的长串数字（两边是字母）不是手机号，按数字/字母
# 边界判断，避免把 sha256 和依赖锁文件误报成个人号码。
block "手机号（中国大陆）"     '(^|[^0-9A-Za-z])1[3-9][0-9]{9}([^0-9A-Za-z]|$)' 'dmsetup|linear [0-9]+'

# ---------- BLOCK：内网地址（保留地址 192.0.2.x / 127.x 不算）----------
block "内网 IP 192.168.x.x"   '(^|[^0-9])192\.168\.[0-9]{1,3}\.[0-9]{1,3}([^0-9]|$)' '' content
block "内网 IP 10.x.x.x"      '(^|[^0-9.])10\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}([^0-9]|$)' '' content
block "内网 IP 172.16-31.x.x" '(^|[^0-9])172\.(1[6-9]|2[0-9]|3[01])\.[0-9]{1,3}\.[0-9]{1,3}([^0-9]|$)' '' content

# ---------- BLOCK：凭据 / 密钥 ----------
block "私钥块"                'BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY'
block "OpenAI 风格 Key"       'sk-[A-Za-z0-9_-]{20,}'
block "GitHub Token"          'ghp_[A-Za-z0-9]{20,}'
block "AWS Access Key"        'AKIA[0-9A-Z]{16}'
block "Slack Token"           'xox[baprs]-[A-Za-z0-9-]{10,}'
block "密码赋值（明文）"       '(password|passwd|pwd|secret)[[:space:]]*[:=][[:space:]]*['"'"'"][^'"'"'"]{6,}['"'"'"]'
# 上游企微适配器里的 `'access_token=' + self.access_token` 是 URL 拼接而非
# 字面量凭据；只放过这种精确的自身变量拼接，真实字面量仍会被拦截。
block "令牌赋值（明文）"       '(api[_-]?key|access[_-]?key|token)[[:space:]]*[:=][[:space:]]*['"'"'"][^'"'"'"]{12,}['"'"'"]' 'access_token=.*self\.access_token'
# S-574：正文里写成「账号/值」并带反引号的凭据（如登录说明）不像赋值语句，
# 上面的规则都匹配不到。这里用 value 级占位豁免：只有命中片段自身写明占位
# （test / your_ / <大写占位> 等）才放过，整行别处或路径里的占位词不能豁免它。
block "正文凭据（账号/值）"   '(密码|口令).*`[A-Za-z][A-Za-z0-9]{0,15}/[A-Za-z0-9]{6,24}`|`[A-Za-z][A-Za-z0-9]{0,15}/[A-Za-z0-9]{6,24}`.*(密码|口令)' '' value

# ---------- WARN：私有部署痕迹 ----------
warn "NAS 数据卷路径 /vol1 /vol2" '/vol[12]/'
warn "个人应用标识 trim.*"        '@appdata/trim\.'

echo "[secret] 阻断项=${hits} 提示项=${warns}"
if [ "${hits}" -gt 0 ]; then
  echo "[secret] ✗ 有敏感信息，已拒绝。改成占位值或环境变量后再提交。" >&2
  exit 1
fi
echo "[secret] ✓ 干净"
exit 0
