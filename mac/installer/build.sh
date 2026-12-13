#!/bin/bash
# =============================================================================
# mac/installer/build.sh — 打 DMG 安装包
#
# 产物：dist/知识中枢-<版本>-macOS.dmg
#   里面只有两样：知识中枢 安装器.app、安装说明.txt
#
# 包里**只装我们自己的代码**。Python 运行时、13 个依赖、向量模型全部现下现装，
# 不进包 —— 所以 DMG 是十几 MB 而不是 1.8 GB。
#
# 不需要 Xcode 工程，只用 Command Line Tools 里的 swiftc。
# =============================================================================
set -euo pipefail
cd "$(dirname "$0")"
HERE="$(pwd)"
REPO="$(cd ../.. && pwd)"
NAME="知识中枢 安装器"
EXEC="kbinstaller"
APP="$NAME.app"
OUT="$REPO/dist"
BUILD="$HERE/.build"

VERSION="${VERSION:-$(grep -oE "VERSION = _env\('KB_VERSION', '[0-9.]+'\)" "$REPO/config.py" \
            | grep -oE "[0-9]+\.[0-9]+\.[0-9]+" | head -1)}"
[ -n "$VERSION" ] || { echo "读不到版本号，用 VERSION=x.y.z 指定" >&2; exit 1; }
DMG="$OUT/知识中枢-$VERSION-macOS.dmg"

# 不打进包的（数据、依赖、模型、git 历史、大文档）
EXCLUDES=(
  venv models data sources logs exports shots runtime dist
  .git _nas-deploy _case-collisions __pycache__ .build
  "*.pyc" ".DS_Store" "*.log" "*.tar.gz" "npm-debug.log*"
)

echo "▶ 版本 $VERSION"
echo "▶ 清理"
rm -rf "$BUILD"
mkdir -p "$BUILD" "$OUT"
rm -rf "$APP" "$DMG"

echo "▶ 编译（arm64 + x86_64 通用二进制）"
swiftc -O -parse-as-library \
  -target arm64-apple-macosx13.0 \
  -o "$BUILD/$EXEC.arm64" Installer.swift
echo "  ✓ arm64"
swiftc -O -parse-as-library \
  -target x86_64-apple-macosx13.0 \
  -o "$BUILD/$EXEC.x86_64" Installer.swift
echo "  ✓ x86_64"
lipo -create -output "$BUILD/$EXEC" "$BUILD/$EXEC.arm64" "$BUILD/$EXEC.x86_64"
file "$BUILD/$EXEC"

echo "▶ 组 App 包"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BUILD/$EXEC" "$APP/Contents/MacOS/$EXEC"
chmod +x "$APP/Contents/MacOS/$EXEC"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>$NAME</string>
  <key>CFBundleDisplayName</key><string>$NAME</string>
  <key>CFBundleIdentifier</key><string>trim.knowledgehub.installer</string>
  <key>CFBundleExecutable</key><string>$EXEC</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
</dict></plist>
PLIST

echo "▶ 装 payload（只装自己的代码）"
RS=()
for e in "${EXCLUDES[@]}"; do RS+=(--exclude "$e"); done
mkdir -p "$APP/Contents/Resources/payload"
rsync -a "${RS[@]}" "$REPO/" "$APP/Contents/Resources/payload/"

# 清掉误入的缓存/临时文件
find "$APP/Contents/Resources/payload" -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null || true
find "$APP/Contents/Resources/payload" -name "*.pyc" -delete 2>/dev/null || true

chmod +x "$APP/Contents/Resources/payload/mac/"*.sh \
         "$APP/Contents/Resources/payload/mac/kbctl" \
         "$APP/Contents/Resources/payload/mac/install.sh" 2>/dev/null || true

# 自检：核心文件在不在
for f in app.py config.py mac/install.sh mac/kbctl deploy/requirements-mac.txt mac/env.mac.sh; do
  [ -f "$APP/Contents/Resources/payload/$f" ] || { echo "✗ payload 缺文件：$f" >&2; exit 1; }
done
RSYNC_PY=$(find "$APP/Contents/Resources/payload" -name "*.py" | wc -l | tr -d ' ')
REPO_PY=$(find "$REPO" -name "*.py" -not -path "*/venv/*" -not -path "*/.git/*" \
          -not -path "*/__pycache__/*" -not -path "*/dist/*" -not -path "*/models/*" \
          -not -path "*/.build/*" | wc -l | tr -d ' ')
echo "  ✓ payload：$(du -sh "$APP/Contents/Resources/payload" | cut -f1) / $RSYNC_PY 个 .py（仓库里 $REPO_PY 个）"

echo "▶ 签名（本机没有 Developer ID，只能 ad-hoc）"
codesign --force --sign - --timestamp=none "$APP" 2>&1 | tail -1
codesign -dv "$APP" 2>&1 | grep -E "Identifier|Signature|Format" | sed 's/^/  /'

echo "▶ 打 DMG"
STAGE="$BUILD/stage"
rm -rf "$STAGE"; mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
cat > "$STAGE/安装说明.txt" <<TXT
知识中枢 ${VERSION} · macOS 版
========================================

【怎么装】
1. 双击「${NAME}」，按界面上的清单从上往下点。
2. 一共 6 项。前面装好，后面的按钮才会亮 —— 这是故意的，避免装到一半报一堆看不懂的错。
3. 最后一项是「知识中枢程序」本身：本机生成，不下载。
4. 全绿以后点「启动知识中枢」，浏览器会自己打开。

【装的时候要不要改系统设置】
不用。所有东西都写在你自己家目录
    ~/Library/Application Support/知识中枢
服务只听 127.0.0.1，不装系统级服务，不会弹防火墙。

【万一第一次双击打不开】
安装包没做苹果签名，macOS 可能提示「无法验证开发者」。
  ・打开「系统设置」→「隐私与安全性」→ 往下滚到「安全性」
  ・点「仍要打开」
或者在安装器界面里点「安装遇到问题？」→「打开『隐私与安全性』」，直接跳过去。
装完后生成的「知识中枢.app」是本机生成的，不带隔离标记，以后双击直接开。

【包里有什么 / 没有什么】
有：我们自己的程序代码（约十几 MB）。
没有：Python 运行时、13 个 Python 依赖、向量模型 —— 这些按你的机器现下现装，
      合计约 350 MB 下载，装在 ~/Library/Application Support/知识中枢/runtime。

【装到一半失败了怎么办】
界面上会就地展开三条处理办法 + 一条可以直接复制的命令。
已经装好的部分不会重来，点「重试」从这一项接着走。
完整日志：~/Library/Application Support/知识中枢/安装日志.txt
TXT

hdiutil create -volname "知识中枢 $VERSION" -srcfolder "$STAGE" \
  -ov -format UDZO -quiet "$DMG"

echo "▶ 验收"
MNT="$(mktemp -d)/mnt"
hdiutil attach "$DMG" -nobrowse -quiet -mountpoint "$MNT"
echo "  DMG 内："; ls -1 "$MNT" | sed 's/^/    /'
# 别去「运行」这个二进制做验收：它是 GUI，不会自己退出，会把构建卡死（踩过一次）。
  # 只验它是 Mach-O、签名完好、payload 完整。
  file "$MNT/$NAME.app/Contents/MacOS/$EXEC" | sed 's/^/    /'
  if codesign -v "$MNT/$NAME.app" 2>/dev/null; then echo "    签名自检通过"; else echo "    ✗ 签名自检失败" >&2; exit 1; fi
PAYLOAD_MB=$(du -sm "$MNT/$NAME.app/Contents/Resources/payload" | cut -f1)
hdiutil detach "$MNT" -quiet
rm -rf "$(dirname "$MNT")"

rm -rf "$APP" "$BUILD/stage"
echo
echo "✓ 完成：$DMG"
echo "  大小：$(du -h "$DMG" | cut -f1)（payload ${PAYLOAD_MB} MB + 安装器 $(du -h "$BUILD/$EXEC" | cut -f1)）"
