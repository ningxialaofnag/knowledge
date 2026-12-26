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
# DSH 等自动化宿主可能注入命令行工具的 SDKROOT；SwiftUI 宏插件随 Xcode 的
# 平台 SDK 提供，强制使用那个 SDK 会导致找不到 SwiftUIMacros。这里只清掉继承值，
# 让 xcode-select 当前选中的 macOS SDK 正常参与编译。
unset SDKROOT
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
# 安装包版没有 .git，/api/version 与自动更新靠 .kb-release.json 对账。
# 优先取同版本标签指向的提交；还没来得及打标签时取当前 HEAD。
BUILD_COMMIT="${KB_BUILD_COMMIT:-$(git -C "$REPO" rev-parse -q --verify "refs/tags/v$VERSION^{commit}" 2>/dev/null || true)}"
if [ -z "$BUILD_COMMIT" ]; then
    BUILD_COMMIT="$(git -C "$REPO" rev-parse HEAD 2>/dev/null || true)"
fi
echo "$BUILD_COMMIT" | grep -qE '^[0-9a-f]{40}$' || {
    echo "读不到构建提交号（40 位 SHA）：$BUILD_COMMIT" >&2
    exit 1
}
# 署名/微信同样只认 config.py：安装器界面、DMG 说明、生成出来的 App 的
# 「显示简介」都从这里取。抄第二份的那天，就是两处开始不一致的那天。
OWNER="$(grep -oE "OWNER = _env\('KB_OWNER', '[^']+'\)" "$REPO/config.py" | sed "s/^.*', '//; s/')$//")"
WECHAT="$(grep -oE "WECHAT = _env\('KB_WECHAT', '[^']*'\)" "$REPO/config.py" | sed "s/^.*', '//; s/')$//")"
[ -n "$OWNER" ] || { echo "读不到作者名（config.py 里的 OWNER）" >&2; exit 1; }
YEAR="$(date +%Y)"
# 微信默认是空的（0.0.56 起开源版不留联系方式）。空着时，版权行和安装说明
# 都不该留下「· 微信 」这种半截文字 —— 这里一次判完，下面各处只管引用。
COPYRIGHT_LINE="© $YEAR $OWNER · 知识中枢"
WECHAT_LINE=""
if [ -n "$WECHAT" ]; then
    COPYRIGHT_LINE="$COPYRIGHT_LINE · 微信 $WECHAT"
    WECHAT_LINE="微信 ${WECHAT}　有问题直接加微信"
fi
DMG="$OUT/知识中枢-$VERSION-macOS.dmg"

# 不打进包的（数据、依赖、模型、git 历史、大文档、开发内部台账）
# 与 deploy/build_fpk.sh 的载荷排除保持同一套：两个包发给同一批人，
# 一边剔了、一边漏了，等于没剔。
EXCLUDES=(
  venv .venv node_modules __pycache__
  /models /data /sources /logs /exports /shots /runtime /dist /wiki /inbox /backups /attic /run
  .git .dsh-wiki-rag _nas-deploy _case-collisions .build
  "*.pyc" ".DS_Store" "*.log" "*.tar.gz" "npm-debug.log*"
  "docs/会话存档"
  "/docs/evidence" "/docs/design" "/kb-next-dev"
  ".pytest_cache" ".ruff_cache"
  "AUDIT_REPORT.md" "AUDIT_TASK.md" "IMPROVEMENT_REPORT.md"
  "PHASE*_REPORT.md" "VERIFY_REPORT.md" "TASK_*.md" "复制说明-*"
  "docs/交接-*" "docs/接手说明-*" "docs/交付-*"
  "docs/shots" "/docs/shots"
  "kb-next/docs" "kb-next/tests"
)

echo "▶ 版本 $VERSION  ·  $COPYRIGHT_LINE"
bash "$REPO/deploy/check_release_integrity.sh" "$REPO" source \
  || { echo "✗ 发版完整性检查未通过，停止打包" >&2; exit 1; }
echo "▶ 清理"
rm -rf "$BUILD"
mkdir -p "$BUILD" "$OUT"
rm -rf "$APP" "$DMG"

# 把 config.py 里的版本/署名摊成 Swift 常量，交给安装器编译进去。
# 为什么不在 Installer.swift 里写死：写死过 0.0.51，版本一升，生成出来的
# 「知识中枢.app」显示的版本就和程序对不上，而且没人会想起来改第二处。
cat > "$BUILD/BuildInfo.swift" <<SWIFT
// 由 mac/installer/build.sh 生成 —— 不要手改。
// 版本、作者、微信号的唯一来源是仓库根的 config.py。
enum KBBuild {
    static let version = "$VERSION"
    static let commit = "$BUILD_COMMIT"
    static let owner = "$OWNER"
    static let wechat = "$WECHAT"
    /// 版权年份取构建当年，跨年不用改代码
    static let year = "$YEAR"
}
SWIFT
# 桌面壳只显示版本/作者/微信/年份，不嵌入 commit。否则会出现循环：
# 壳二进制要提交进仓库、而 commit 又取决于这份二进制的哈希。
cat > "$BUILD/BuildInfoShell.swift" <<SWIFT
// 由 mac/installer/build.sh 生成，给桌面壳用（不含 commit，见上）。
enum KBBuild {
    static let version = "$VERSION"
    static let owner = "$OWNER"
    static let wechat = "$WECHAT"
    static let year = "$YEAR"
}
SWIFT

echo "▶ 编译（arm64 + x86_64 通用二进制）"
swiftc -O -parse-as-library \
  -target arm64-apple-macosx13.0 \
  -o "$BUILD/$EXEC.arm64" Installer.swift "$BUILD/BuildInfo.swift"
echo "  ✓ arm64"
swiftc -O -parse-as-library \
  -target x86_64-apple-macosx13.0 \
  -o "$BUILD/$EXEC.x86_64" Installer.swift "$BUILD/BuildInfo.swift"
echo "  ✓ x86_64"
lipo -create -output "$BUILD/$EXEC" "$BUILD/$EXEC.arm64" "$BUILD/$EXEC.x86_64"
file "$BUILD/$EXEC"

echo "▶ 编译桌面壳（WKWebView，在自家窗口里跑，不开浏览器）"
swiftc -O -parse-as-library -target arm64-apple-macosx13.0 \
  -o "$BUILD/KBShell.arm64" AppShell.swift "$BUILD/BuildInfoShell.swift"
swiftc -O -parse-as-library -target x86_64-apple-macosx13.0 \
  -o "$BUILD/KBShell.x86_64" AppShell.swift "$BUILD/BuildInfoShell.swift"
lipo -create -output "$BUILD/KBShell" "$BUILD/KBShell.arm64" "$BUILD/KBShell.x86_64"
echo "  ✓ 壳 $(du -h "$BUILD/KBShell" | cut -f1)"
# S-627：源码归档靠仓库里预编译的 mac/KBShell 自升级桌面壳；打包时校验它与当前
# AppShell.swift 的编译产物逐字节一致（本仓库同一 swiftc 编译实测位级可复现）。
bash "$HERE/build_shell.sh" --check "$BUILD/KBShell" "$REPO/mac/KBShell" \
  || { echo "✗ 仓库 mac/KBShell 与当前构建产物不一致，停止打包" >&2; exit 1; }

echo "▶ 组 App 包"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BUILD/$EXEC" "$APP/Contents/MacOS/$EXEC"
chmod +x "$APP/Contents/MacOS/$EXEC"
# 应用图标：网页同一个暖金图标转出来的 icns（make_appicon.sh 生成，已入库）。
# 安装器 App 自己有图标；生成的「知识中枢.app」也从 payload 里拿同一份。
cp "$HERE/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>$NAME</string>
  <key>CFBundleDisplayName</key><string>$NAME</string>
  <key>CFBundleIdentifier</key><string>trim.knowledgehub.installer</string>
  <key>CFBundleExecutable</key><string>$EXEC</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
  <key>CFBundleDevelopmentRegion</key><string>zh_CN</string>
  <key>CFBundleLocalizations</key><array><string>zh_CN</string><string>en</string></array>
  <key>NSHumanReadableCopyright</key><string>$COPYRIGHT_LINE</string>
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

cp "$BUILD/KBShell" "$APP/Contents/Resources/payload/mac/KBShell"
chmod +x "$APP/Contents/Resources/payload/mac/KBShell"
# 启动壳生成的「知识中枢.app」用这份 icns（Installer.swift / 自升级器都会拷贝它）
cp "$HERE/AppIcon.icns" "$APP/Contents/Resources/payload/mac/AppIcon.icns"

chmod +x "$APP/Contents/Resources/payload/mac/"*.sh \
         "$APP/Contents/Resources/payload/mac/kbctl" \
         "$APP/Contents/Resources/payload/mac/install.sh" 2>/dev/null || true
# S-628：docs/shots 是开发机巡检截图目录的软链，shot 目录不入包；若载荷里仍留
# 悬空链接，ad-hoc 的 codesign --verify --strict 会报 No such file or directory。
# 打包阶段直接拦截并列出链接，避免再打出一个普通验签通过、严格验签失败的 DMG。
DANGLING="$(find "$APP/Contents/Resources/payload" -type l ! -exec test -e {} \; -print)"
if [ -n "$DANGLING" ]; then
  echo "✗ payload 含有悬空符号链接，停止打包：" >&2
  printf '%s\n' "$DANGLING" | sed 's/^/    /' >&2
  exit 1
fi
# 完整性门禁放在 KBShell/图标脚本都铺好之后，校验的是最终交付的 payload。
bash "$REPO/deploy/check_release_integrity.sh" "$APP/Contents/Resources/payload" mac \
  || { echo "✗ 打出的载荷缺旧站/新智能体/网关/启动壳，停止打包" >&2; exit 1; }

# 自检：核心文件在不在
for f in app.py config.py mac/install.sh mac/kbctl mac/KBShell deploy/requirements-mac.txt mac/env.mac.sh; do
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
if codesign --verify --strict "$APP"; then
  echo "  ✓ 安装器签名 strict 自检通过"
else
  echo "  ✗ 安装器签名 strict 自检失败" >&2
  exit 1
fi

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
4. 全绿以后点「配置」：填模型服务（端点 + API Key，先「测试连接」，
   通过了「保存」才亮），再选原文件目录，然后点「保存」。
   保存那一刻就自动开始提取，安装到此结束，主页自己打开。
   提取在后台跑，不挡你用软件；主页上有一条进度。

【第一次配置 · 两件事】
① 模型服务：哪个服务商都行（DeepSeek、通义、Kimi、智谱、OpenAI、本地 Ollama……），
   只要给你的是 OpenAI 兼容接口：填地址、填 Key、测试通过再保存。
② 原文件目录：你自己放文档的文件夹，可以加多个（点「＋ 添加目录」）。
   ・第一个是主目录：网页上传的新文档进这里；
   ・其余是只读来源：只读取、只提取，不改名、不删除、不搬走；
   ・索引和检索数据在程序自己的目录，不在你的文件夹里；
   ・以后往这些文件夹里新放的文件，下次打开软件会自动补提取。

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
没有：Python 运行时、Python 依赖库、向量模型 —— 这些按你的机器现下现装，
      合计约 350 MB 下载，装在 ~/Library/Application Support/知识中枢/runtime。
      （依赖里包含 Word/Excel/PPT 的解析库：不装它们，Office 文档一份都进不来。）

【装到一半失败了怎么办】
界面上会就地展开三条处理办法 + 一条可以直接复制的命令。
已经装好的部分不会重来，点「重试」从这一项接着走。
完整日志：~/Library/Application Support/知识中枢/安装日志.txt

----------------------------------------
© $YEAR $OWNER · 知识中枢 v$VERSION
${WECHAT_LINE}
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
  if codesign --verify --strict "$MNT/$NAME.app"; then echo "    签名 strict 自检通过"; else echo "    ✗ 签名 strict 自检失败" >&2; exit 1; fi
PAYLOAD_MB=$(du -sm "$MNT/$NAME.app/Contents/Resources/payload" | cut -f1)
hdiutil detach "$MNT" -quiet
rm -rf "$(dirname "$MNT")"

rm -rf "$APP" "$BUILD/stage"
echo
echo "✓ 完成：$DMG"
echo "  大小：$(du -h "$DMG" | cut -f1)（payload ${PAYLOAD_MB} MB + 安装器 $(du -h "$BUILD/$EXEC" | cut -f1)）"
