#!/bin/bash
# kb_ver.sh — 合并产品（旧站 + kb-next + 网关/API）统一版本入口
#
# 用法：
#   ./scripts/kb_ver.sh              # 修订号 +1（1.0.0 → 1.0.1）
#   ./scripts/kb_ver.sh 1.0.1        # 指到某个更大的版本
#   ./scripts/kb_ver.sh --check      # 检查所有版本源与 CHANGELOG 一致
#   ./scripts/kb_ver.sh --show       # 只打印当前版本
#
# 2026-12-21 用户定：合并后的生产版本为 1.0.0，不再用 0.0.x 口径，后续在此基础迭代。
# 版本源（必须一致）：
#   config.py（旧站/API）、kb-next/pyproject.toml、kb-next/PRODUCT_VERSION、
#   langbot/__init__.py 的源码兜底、kb_core/__init__.py、kb-next/uv.lock、
#   kb-next/src/knowledgehub.egg-info/PKG-INFO（若存在）、
#   kb-next/builtin/extensions.json 的内置扩展版本、
#   kb-next/docs/UPSTREAM.md 的产品版本与回退文案，以及 CHANGELOG 顶部条目。
# 不再只改 config.py；源码树和生成元数据一起改，避免出现“旧站 1.0、智能体 0.0”式漂移。
# 不自动 push 远端；远端/镜像按用户口径由 NAS 主线同步。

set -u
cd "$(dirname "$0")/.." || exit 2
ROOT="$(pwd)"
CFG=config.py
LOG=CHANGELOG.md
# S-713：优先用项目 venv 的解释器。PATH 里的 python3 可能是与当前 macOS 版本不匹配的
# Homebrew 构建（本机 python@3.15 在 macOS 26.7.5 上 dyld 缺 _dup3 直接中止），命令
# 明明执行了却拿不到结果。
PY=""
for cand in "$ROOT/kb-next/.venv/bin/python" "$ROOT/venv/bin/python" \
            "$(command -v python3 2>/dev/null || true)" /usr/bin/python3; do
  [ -n "$cand" ] || continue
  if [ -x "$cand" ] && "$cand" -c 'import sys' >/dev/null 2>&1; then
    PY="$cand"; break
  fi
done
[ -n "$PY" ] || PY="$(command -v python3 || echo python3)"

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

check_versions() {
  "$PY" - "$ROOT" <<'PY'
import re
import sys
import json
from pathlib import Path

root = Path(sys.argv[1])
expected = ''
checks = []

def add(name, value):
    checks.append((name, str(value or '').strip()))

def read(*parts):
    path = root.joinpath(*parts)
    if not path.is_file():
        return ''
    return path.read_text(encoding='utf-8-sig', errors='replace')

def first(pattern, text):
    m = re.search(pattern, text, re.M)
    return m.group(1) if m else ''

expected = first(r"VERSION = _env\('KB_VERSION', '([^']+)'\)", read('config.py'))
add('config.py', expected)
add('kb-next/pyproject.toml', first(r'^version = "([^"]+)"', read('kb-next', 'pyproject.toml')))
add('kb-next/src/langbot/pkg/product/version.py', first(r'^PRODUCT_VERSION = "([^"]+)"', read('kb-next', 'src', 'langbot', 'pkg', 'product', 'version.py')))
add('kb-next/src/langbot/__init__.py', first(r"__version__ = '([^']+)'", read('kb-next', 'src', 'langbot', '__init__.py')))
add('kb-next/src/kb_core/__init__.py', first(r'^__version__ = "([^"]+)"', read('kb-next', 'src', 'kb_core', '__init__.py')))
add('kb-next/uv.lock', first(r'name = "knowledgehub"\nversion = "([^"]+)"', read('kb-next', 'uv.lock')))
egg = root / 'kb-next' / 'src' / 'knowledgehub.egg-info' / 'PKG-INFO'
if egg.is_file():
    add('kb-next/src/knowledgehub.egg-info/PKG-INFO', first(r'^Version: (.+)$', read('kb-next', 'src', 'knowledgehub.egg-info', 'PKG-INFO')))
extensions_text = read('kb-next', 'builtin', 'extensions.json')
if extensions_text:
    try:
        rows = json.loads(extensions_text).get('extensions', [])
        rows = [row for row in rows if isinstance(row, dict) and row.get('kind') == 'builtin']
        versions = sorted({str(row.get('version', '')).strip() for row in rows})
        if not rows:
            value = '无内置扩展'
        elif versions == [expected]:
            value = expected
        else:
            value = ','.join(v or '空' for v in versions)
    except (ValueError, TypeError, AttributeError):
        value = 'JSON 解析失败'
    add('kb-next/builtin/extensions.json（内置扩展版本）', value)
else:
    add('kb-next/builtin/extensions.json（内置扩展版本）', '')
upstream_text = read('kb-next', 'docs', 'UPSTREAM.md')
add('kb-next/docs/UPSTREAM.md（产品版本）', first(r'^\|\s*产品版本\s*\|\s*([0-9][0-9A-Za-z.\-]*)', upstream_text))
add('kb-next/docs/UPSTREAM.md（回退文案）', first(r'找不到时回退 `([^`]+)`', upstream_text))
changelog_top = first(r'^## \[(\d+\.\d+\.\d+)\]', read('CHANGELOG.md'))
add('CHANGELOG 顶部', changelog_top)

bad = [(name, value) for name, value in checks if value != expected]
for name, value in checks:
    mark = '✓' if value == expected else '✗'
    print(f'  {mark} {name}: {value or "（空）"}')
if bad:
    print(f'✗ 全部版本源应为 {expected}，以下不一致：' + ', '.join(name for name, _ in bad), file=sys.stderr)
    print('  解决：./scripts/kb_ver.sh <更大的版本>；如只差 egg-info，可在 kb-next 执行 uv sync --frozen --offline', file=sys.stderr)
    sys.exit(1)
print(f'✓ 版本一致：{expected}')
PY
}

case "${1:-}" in
  --show)
    echo "$CUR"; exit 0
    ;;
  --check)
    check_versions; exit $?
    ;;
esac

NEW="${1:-}"
if [ -z "$NEW" ]; then
  IFS=. read -r MA MI PA <<< "$CUR"
  NEW="$MA.$MI.$((PA + 1))"
fi

if ! echo "$NEW" | grep -qE '^[0-9]+\.[0-9]+\.[0-9]+$'; then
  echo "✗ 版本号要写成 x.y.z：$NEW" >&2
  exit 1
fi
if [ "$(printf '%s\n%s\n' "$CUR" "$NEW" | sort -V | tail -1)" != "$NEW" ] || [ "$CUR" = "$NEW" ]; then
  echo "✗ 新版本 $NEW 不大于当前 $CUR" >&2
  exit 1
fi

# 1) 所有产品版本源
"$PY" - "$ROOT" "$NEW" <<'PY'
import re
import sys
import json
from pathlib import Path

root = Path(sys.argv[1])
new = sys.argv[2]

def rewrite(rel, pattern, replacement, *, required=True):
    path = root / rel
    if not path.is_file():
        if required:
            raise SystemExit(f'✗ 缺少版本文件：{rel}')
        return
    text = path.read_text(encoding='utf-8-sig')
    changed, count = re.subn(pattern, replacement, text, count=1, flags=re.M)
    if required and count != 1:
        raise SystemExit(f'✗ {rel} 找不到唯一版本行：{pattern}')
    if changed != text:
        path.write_text(changed, encoding='utf-8')
    print(f'  · {rel}')

rewrite('config.py', r"(VERSION = _env\('KB_VERSION', ')[^']+('\))", rf"\g<1>{new}\g<2>")
rewrite('kb-next/pyproject.toml', r'^version = "[^"]+"', f'version = "{new}"')
rewrite('kb-next/src/langbot/pkg/product/version.py', r'^PRODUCT_VERSION = "[^"]+"', f'PRODUCT_VERSION = "{new}"')
rewrite('kb-next/src/langbot/__init__.py', r"__version__ = '[^']+'", f"__version__ = '{new}'")
rewrite('kb-next/src/kb_core/__init__.py', r'^__version__ = "[^"]+"', f'__version__ = "{new}"')
rewrite('kb-next/uv.lock', r'(name = "knowledgehub"\nversion = ")[^"]+(")', rf'\g<1>{new}\g<2>')
rewrite('kb-next/src/knowledgehub.egg-info/PKG-INFO', r'^Version: .+$', f'Version: {new}', required=False)

# 内置扩展目录里的 version 与产品版本同走一个版本号；只改 kind=builtin 的条目，
# 保留原 JSON 的排版与其它扩展（外部技能/插件）的版本。
extensions_path = root / 'kb-next' / 'builtin' / 'extensions.json'
if not extensions_path.is_file():
    raise SystemExit('✗ 缺少版本文件：kb-next/builtin/extensions.json')
extensions_raw = extensions_path.read_text(encoding='utf-8')
try:
    extensions_data = json.loads(extensions_raw)
except ValueError as exc:
    raise SystemExit(f'✗ kb-next/builtin/extensions.json 不是合法 JSON：{exc}') from exc
builtin_ids = [
    str(item.get('id') or '')
    for item in extensions_data.get('extensions', [])
    if isinstance(item, dict) and item.get('kind') == 'builtin'
]
if not builtin_ids or any(not item for item in builtin_ids):
    raise SystemExit('✗ kb-next/builtin/extensions.json 里找不到可升版的内置扩展')
cursor = 0
for item_id in builtin_ids:
    needle = re.escape(json.dumps(item_id, ensure_ascii=False))
    found = re.search(r'"id"\s*:\s*' + needle, extensions_raw[cursor:])
    if not found:
        raise SystemExit(f'✗ kb-next/builtin/extensions.json 找不到内置扩展 id：{item_id}')
    start = cursor + found.start()
    rest = extensions_raw[start + len(found.group(0)):]
    next_id = re.search(r'"id"\s*:', rest)
    end = start + len(found.group(0)) + (next_id.start() if next_id else len(rest))
    block = extensions_raw[start:end]
    changed, count = re.subn(r'("version"\s*:\s*")[^"]+(")', rf'\g<1>{new}\g<2>', block, count=1)
    if count != 1:
        raise SystemExit(f'✗ kb-next/builtin/extensions.json 的内置扩展 {item_id} 找不到唯一 version')
    extensions_raw = extensions_raw[:start] + changed + extensions_raw[end:]
    cursor = start + len(changed)
try:
    extensions_check = json.loads(extensions_raw)
except ValueError as exc:
    raise SystemExit(f'✗ 更新后的 kb-next/builtin/extensions.json 不是合法 JSON：{exc}') from exc
bad_versions = [
    item.get('id')
    for item in extensions_check.get('extensions', [])
    if isinstance(item, dict) and item.get('kind') == 'builtin' and item.get('version') != new
]
if bad_versions:
    raise SystemExit(f'✗ 内置扩展版本未同步：{bad_versions}')
extensions_path.write_text(extensions_raw, encoding='utf-8')
print('  · kb-next/builtin/extensions.json（内置扩展版本）')

rewrite('kb-next/docs/UPSTREAM.md', r'^(\|\s*产品版本\s*\|\s*)[0-9][0-9A-Za-z.\-]*', rf'\g<1>{new}')
rewrite('kb-next/docs/UPSTREAM.md', r'(找不到时回退 `)[^`]+(`)', rf'\g<1>{new}\g<2>')
PY
[ $? -ne 0 ] && { echo "✗ 同步版本源失败" >&2; exit 1; }

# 2) CHANGELOG 顶部插条目（放在 Unreleased 之后、首个版本条目之前）
if grep -qE "^## \[$NEW\]" "$LOG"; then
  echo "· CHANGELOG 已有 [$NEW]，不重复插"
else
  TODAY="$(date +%Y-%m-%d)"
  "$PY" - "$LOG" "$NEW" "$TODAY" <<'PY'
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
new, today = sys.argv[2], sys.argv[3]
lines = path.read_text(encoding='utf-8').split('\n')
idx = next((i for i, line in enumerate(lines) if re.match(r'^## \[\d+\.\d+\.\d+\]', line)), None)
block = [f'## [{new}] - {today}', '', '### 新增', '', '- ', '']
if idx is None:
    idx = next((i for i, line in enumerate(lines) if line.startswith('## [')) + 1, len(lines))
lines[idx:idx] = block
path.write_text('\n'.join(lines), encoding='utf-8')
PY
  [ $? -ne 0 ] && { echo "✗ 改 $LOG 失败" >&2; exit 1; }
  echo "· CHANGELOG 已插入 [$NEW] 空条目（正文自己补）"
fi

# 3) 自检
echo
check_versions || exit 1
echo
echo "下一步："
echo "  1) 补 CHANGELOG 正文（现象/改了什么/为什么）"
echo "  2) 如本地 kb-next/.venv 存在，运行: cd kb-next && uv sync --frozen --offline（刷新 .venv 包元数据）"
echo "  3) ./scripts/kbc.sh \"<标题>\" --what … --why … --how … --proof …"
echo "  4) git tag handoff-<名字>-\$(date +%Y%m%d-%H%M)；不自动推远端"
