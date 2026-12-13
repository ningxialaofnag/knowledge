#!/bin/bash
# kb_ver.sh — 版本号只跑这一条，别手改
#
# 用法：
#   ./scripts/kb_ver.sh              # 修订号 +1（0.0.56 → 0.0.57）
#   ./scripts/kb_ver.sh 0.1.0        # 指到某个版本（必须比当前大）
#   ./scripts/kb_ver.sh --check      # 只检查：config.py 的版本 == CHANGELOG 顶部版本
#   ./scripts/kb_ver.sh --show       # 只打印当前版本
#
# 它做三件事：改 config.py 里唯一那处 VERSION、在 CHANGELOG 顶部插一条空条目、
# 跑一次 --check 自检。版本号只认事实（config.py 当前值 + git 历史），不认任何人口述。

set -u
cd "$(dirname "$0")/.." || exit 2

CFG=config.py
LOG=CHANGELOG.md
PY="$(command -v python3 || echo python3)"

cur_version() {
  grep -oE "VERSION = _env\('KB_VERSION', '[0-9]+\.[0-9]+\.[0-9]+'\)" "$CFG" \
    | grep -oE "[0-9]+\.[0-9]+\.[0-9]+" | head -1
}
top_changelog_version() {
  grep -oE '^## \[[0-9]+\.[0-9]+\.[0-9]+\]' "$LOG" | head -1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+'
}

CUR="$(cur_version)"
if [ -z "$CUR" ]; then
  echo "✗ 在 $CFG 里找不到 VERSION = _env('KB_VERSION', 'x.y.z')，先修这一行" >&2
  exit 1
fi

case "${1:-}" in
  --show|"")
    if [ "${1:-}" = "--show" ]; then echo "$CUR"; exit 0; fi
    ;;
  --check)
    TOP="$(top_changelog_version)"
    echo "config.py VERSION = $CUR"
    echo "CHANGELOG 顶部    = ${TOP:-（没有版本条目）}"
    if [ "$CUR" = "$TOP" ]; then
      echo "✓ 一致"
      exit 0
    fi
    echo "✗ 不一致：改过代码却没推版本号，或者 CHANGELOG 没写。" >&2
    echo "  解决：./scripts/kb_ver.sh  （然后补 CHANGELOG 正文）" >&2
    exit 1
    ;;
esac

NEW="${1:-}"
if [ -z "$NEW" ]; then
  IFS=. read -r MA MI PA <<< "$CUR"
  NEW="$MA.$MI.$((PA + 1))"
fi

# 校验格式
if ! echo "$NEW" | grep -qE '^[0-9]+\.[0-9]+\.[0-9]+$'; then
  echo "✗ 版本号要写成 x.y.z：$NEW" >&2
  exit 1
fi
# 必须比当前大（同号也算错：改代码就要推修订号）
if [ "$(printf '%s\n%s\n' "$CUR" "$NEW" | sort -V | tail -1)" != "$NEW" ] || [ "$CUR" = "$NEW" ]; then
  echo "✗ 新版本 $NEW 不大于当前 $CUR" >&2
  exit 1
fi

# 1) config.py
before_md5="$(md5 -q "$CFG" 2>/dev/null || md5sum "$CFG" | cut -d' ' -f1)"
"$PY" - "$CFG" "$CUR" "$NEW" <<'PY'
import re, sys
path, cur, new = sys.argv[1], sys.argv[2], sys.argv[3]
s = open(path, encoding='utf-8').read()
pat = "VERSION = _env('KB_VERSION', '%s')" % cur
assert s.count(pat) == 1, '期望 1 处，实际 %d 处' % s.count(pat)
open(path, 'w', encoding='utf-8').write(s.replace(pat, "VERSION = _env('KB_VERSION', '%s')" % new))
PY
[ $? -ne 0 ] && { echo "✗ 改 $CFG 失败" >&2; exit 1; }

# 2) CHANGELOG 顶部插条目
if grep -qE "^## \[$NEW\]" "$LOG"; then
  echo "· CHANGELOG 已有 [$NEW]，不重复插"
else
  TODAY="$(date +%Y-%m-%d)"
  "$PY" - "$LOG" "$NEW" "$TODAY" <<'PY'
import sys
path, new, today = sys.argv[1], sys.argv[2], sys.argv[3]
lines = open(path, encoding='utf-8').read().split('\n')
idx = next((i for i, l in enumerate(lines) if l.startswith('## [0.')), None)
block = ['## [%s] - %s' % (new, today), '', '### 新增', '', '- ', '']
lines[idx:idx] = block if idx is not None else block + lines
open(path, 'w', encoding='utf-8').write('\n'.join(lines))
PY
  [ $? -ne 0 ] && { echo "✗ 改 $LOG 失败" >&2; exit 1; }
  echo "· CHANGELOG 已插入 [$NEW] 空条目（正文自己补）"
fi

# 3) 自检
echo
./scripts/kb_ver.sh --check || exit 1
echo
echo "下一步："
echo "  1) 补 CHANGELOG 正文（现象/改了什么/为什么）"
echo "  2) ./scripts/kbc.sh \"<标题>\" --what … --why … --how … --proof …"
echo "  3) git tag handoff-<名字>-\$(date +%Y%m%d-%H%M) && git push gitee sync-055:main"
