#!/bin/bash
# make_appicon.sh — 从网页用的站点图标生成 macOS 的 AppIcon.icns
#
# 只有一个来源：static/icon-512.png（网页 PWA / apple-touch-icon 同款暖金图标）。
# 不在仓库里再放一份"重新画的"图标 —— 两处迟早会不一样。
# 生成结果 mac/installer/AppIcon.icns 要提交进 git：Gitee 源码归档升级包里
# 也要带上它，升级器才能顺便把「知识中枢.app」的图标补上。
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
SRC="$REPO/static/icon-512.png"
OUT="$HERE/AppIcon.icns"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
SET="$TMP/AppIcon.iconset"
mkdir -p "$SET"

[ -f "$SRC" ] || { echo "✗ 找不到源图标：$SRC" >&2; exit 1; }

# 512 的源图缩出全部标准尺寸；1024 那一张只能放大（图标本身是矢量感的渐变，
# 在 Dock 里看不出软），等哪天有 1024 原图，直接覆盖源文件重跑本脚本即可。
for pair in "16 icon_16x16.png" "32 icon_16x16@2x.png" "32 icon_32x32.png" \
            "64 icon_32x32@2x.png" "128 icon_128x128.png" "256 icon_128x128@2x.png" \
            "256 icon_256x256.png" "512 icon_256x256@2x.png" \
            "512 icon_512x512.png" "1024 icon_512x512@2x.png"; do
  size="${pair%% *}"
  name="${pair##* }"
  sips -z "$size" "$size" "$SRC" --out "$SET/$name" >/dev/null
done

iconutil -c icns "$SET" -o "$OUT"
echo "✓ $OUT ($(du -h "$OUT" | cut -f1))"
