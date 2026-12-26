#!/bin/bash
# =============================================================================
# mac/installer/build_shell.sh — 生成/校验随源码归档分发的通用启动壳 mac/KBShell
#
# 用法：
#   bash mac/installer/build_shell.sh
#     用 build.sh 同一套 swiftc 参数重新编译 arm64 + x86_64 通用壳（不嵌 commit，
#     避免“壳要入库、commit 又依赖壳哈希”的循环），更新仓库根 mac/KBShell
#     （chmod 755）。改了 AppShell.swift（或版本/署名/年份，壳内「关于」菜单引用了
#     这些常量）之后、打标签前运行并提交 mac/KBShell。
#   bash mac/installer/build_shell.sh --check <刚编译的壳> <仓库 mac/KBShell>
#     build.sh 打包时的逐字节门禁（sha256）：仓库预编译壳必须与本机构建产物一致。
#     实测同一仓库/同一 swiftc 重新编译是位级可复现的（2.0.32 发布壳 9e797917…
#     重复在 mac/installer 下按 build.sh 参数编译得到完全相同的字节）；若换了
#     swiftc 工具链导致哈希不同，运行本脚本重新生成并提交即可。
# =============================================================================
set -euo pipefail
unset SDKROOT
ORIG_PWD="$(pwd)"
cd "$(dirname "$0")"
HERE="$(pwd)"
REPO="$(cd ../.. && pwd)"

usage() {
  echo "用法: bash mac/installer/build_shell.sh [--check <新编译的壳> <仓库 mac/KBShell>]" >&2
}

if [ "${1:-}" = "--check" ]; then
  [ "$#" -eq 3 ] || { usage; exit 2; }
  BUILT="$2"
  REPO_SHELL="$3"
  case "$BUILT" in /*) ;; *) BUILT="$ORIG_PWD/$BUILT" ;; esac
  case "$REPO_SHELL" in /*) ;; *) REPO_SHELL="$ORIG_PWD/$REPO_SHELL" ;; esac
  [ -f "$BUILT" ] || { echo "✗ 找不到新编译的启动壳：$BUILT" >&2; exit 1; }
  if [ ! -f "$REPO_SHELL" ]; then
    echo "✗ 仓库缺少 mac/KBShell；请运行：bash mac/installer/build_shell.sh 并提交 mac/KBShell" >&2
    exit 1
  fi
  A="$(shasum -a 256 "$BUILT" | cut -d' ' -f1)"
  B="$(shasum -a 256 "$REPO_SHELL" | cut -d' ' -f1)"
  if [ "$A" = "$B" ]; then
    echo "  ✓ mac/KBShell 与本机构建产物逐字节一致（sha256 ${A}）"
    exit 0
  fi
  echo "✗ mac/KBShell 与当前本机构建产物不一致（新构建 sha256 ${A} ≠ 仓库 ${B}）" >&2
  echo "  请运行：bash mac/installer/build_shell.sh" >&2
  echo "  然后提交更新后的 mac/KBShell（改过 AppShell.swift 或版本/署名/年份，或本机 swiftc 版本变了）。" >&2
  exit 1
fi
[ "$#" -eq 0 ] || { usage; exit 2; }

VERSION="${VERSION:-$(grep -oE "VERSION = _env\('KB_VERSION', '[0-9.]+'\)" "$REPO/config.py" \
            | grep -oE "[0-9]+\.[0-9]+\.[0-9]+" | head -1)}"
[ -n "$VERSION" ] || { echo "读不到版本号，用 VERSION=x.y.z 指定" >&2; exit 1; }
OWNER="$(grep -oE "OWNER = _env\('KB_OWNER', '[^']+'\)" "$REPO/config.py" | sed "s/^.*', '//; s/')$//")"
WECHAT="$(grep -oE "WECHAT = _env\('KB_WECHAT', '[^']*'\)" "$REPO/config.py" | sed "s/^.*', '//; s/')$//")"
[ -n "$OWNER" ] || { echo "读不到作者名（config.py 里的 OWNER）" >&2; exit 1; }
YEAR="$(date +%Y)"

BUILD="$(mktemp -d "${TMPDIR:-/tmp}/kb-shell-build.XXXXXX")"
TMP_REPO=""
cleanup() {
  rm -rf "$BUILD"
  [ -z "$TMP_REPO" ] || rm -f "$TMP_REPO"
}
trap cleanup EXIT

cat > "$BUILD/BuildInfoShell.swift" <<SWIFT
// 由 mac/installer/build_shell.sh 生成 —— 不要手改。
// 给桌面壳用：只含「关于」菜单实际显示的四项；commit 不参与壳构建，
// 否则提交里包含壳、壳又嵌入提交哈希会形成循环。
enum KBBuild {
    static let version = "$VERSION"
    static let owner = "$OWNER"
    static let wechat = "$WECHAT"
    static let year = "$YEAR"
}
SWIFT

echo "▶ 编译通用启动壳（arm64 + x86_64，${VERSION}）"
swiftc -O -parse-as-library -target arm64-apple-macosx13.0 \
  -o "$BUILD/KBShell.arm64" AppShell.swift "$BUILD/BuildInfoShell.swift"
swiftc -O -parse-as-library -target x86_64-apple-macosx13.0 \
  -o "$BUILD/KBShell.x86_64" AppShell.swift "$BUILD/BuildInfoShell.swift"
lipo -create -output "$BUILD/KBShell" "$BUILD/KBShell.arm64" "$BUILD/KBShell.x86_64"
file "$BUILD/KBShell"

TMP_REPO="$REPO/mac/.KBShell.tmp.$$"
cp "$BUILD/KBShell" "$TMP_REPO"
chmod 755 "$TMP_REPO"
mv -f "$TMP_REPO" "$REPO/mac/KBShell"
TMP_REPO=""
echo "✓ 已更新 mac/KBShell：$(wc -c < "$REPO/mac/KBShell" | tr -d ' ') 字节，sha256 $(shasum -a 256 "$REPO/mac/KBShell" | cut -d' ' -f1)"
echo "  请提交 mac/KBShell：之后 build.sh 的校验会要求仓库壳与当前源码编译产物一致。"
