#!/bin/bash
# 发版完整性门禁：检查一个待打包/已安装目录是否同时包含旧站、新智能体、混合网关与启动配置。
# 用法: bash deploy/check_release_integrity.sh <目录> [fpk|mac|source]
# 只读检查，不修改任何文件；缺件或依赖断裂即退出 1。
set -u
ROOT="${1:-}"
MODE="${2:-}"
if [ -z "$ROOT" ] || [ ! -d "$ROOT" ]; then
    echo "[integrity] 缺少待检查目录" >&2
    exit 2
fi
fail=0
need() {
    [ -e "$ROOT/$1" ] || { echo "[integrity] 缺少 $1" >&2; fail=1; }
}
# S-627：mac/KBShell 随源码归档分发、供归档自升级替换桌面壳，必须是可执行的
# 合理大小 Mach-O（只看魔数/大小/可执行位，不依赖 file/swift 等构建工具）。
need_macho_exec() {
    local rel="$1" p="$ROOT/$1" size magic
    if [ ! -f "$p" ]; then
        echo "[integrity] 缺少 $rel" >&2; fail=1; return
    fi
    if [ ! -x "$p" ]; then
        echo "[integrity] $rel 没有可执行位（应 chmod 755）" >&2; fail=1; return
    fi
    size="$(wc -c < "$p" 2>/dev/null | tr -d ' ')"
    if [ -z "$size" ] || [ "$size" -lt 4096 ] || [ "$size" -gt 20971520 ]; then
        echo "[integrity] $rel 大小异常（${size:-?} 字节，要求 4KB~20MB）" >&2; fail=1; return
    fi
    magic="$(od -An -tx1 -N4 "$p" 2>/dev/null | tr -d ' \n')"
    case "$magic" in
      cffaedfe|cefaedfe|feedfacf|feedface|cafebabe|bebafeca|cafebabf|bfbafeca) ;;
      *) echo "[integrity] $rel 不是 Mach-O 启动壳（魔数 ${magic:-空}）" >&2; fail=1;;
    esac
}
need app.py
need templates/main.html
need config.py
need kb-next/main.py
need kb-next/uv.lock
need kb-next/pyproject.toml
need kb-next/sdk/pyproject.toml
need kb-next/sdk/src/langbot_plugin/runtime/__init__.py
need kb-next/sdk/src/langbot_plugin/runtime/bounded_executor.py
need kb-next/src/langbot/pkg/platform/sources/satori.yaml
need kb-next/sdk/src/langbot_plugin/cli/run/__init__.py
need kb-next/src/langbot/pkg/product/web_user/routes_shell.py
need kb-next/src/langbot/pkg/product/version.py
need kb-next/gateway/kb_gateway.py
need deploy/requirements-agent.txt

if ! grep -q "agent-settings?embed=1&only=agent" "$ROOT/templates/main.html" 2>/dev/null; then
    echo "[integrity] 旧站设置页没有指向新智能体的 /agent-settings" >&2
    fail=1
fi
if ! grep -q "/agent-settings" "$ROOT/kb-next/src/langbot/pkg/product/web_user/routes_shell.py" 2>/dev/null; then
    echo "[integrity] 新智能体缺少 /agent-settings 路由" >&2
    fail=1
fi
if ! grep -q "KB_LEGACY_PORT" "$ROOT/kb-next/gateway/kb_gateway.py" 2>/dev/null; then
    echo "[integrity] 网关缺少旧站分流配置（KB_LEGACY_PORT）" >&2
    fail=1
fi

# 旧站、智能体与新智能体必须使用同一个对外版本号；版本不一致时拒绝出包。
root_version="$(sed -nE "s/^VERSION = _env\('KB_VERSION', '([^']+)'\).*/\1/p" "$ROOT/config.py" 2>/dev/null | head -1)"
pyproject_version="$(sed -nE 's/^version = "([^"]+)".*/\1/p' "$ROOT/kb-next/pyproject.toml" 2>/dev/null | head -1)"
product_version="$(sed -nE 's/^PRODUCT_VERSION = "([^"]+)".*/\1/p' "$ROOT/kb-next/src/langbot/pkg/product/version.py" 2>/dev/null | head -1)"
lock_version="$(awk -F'"' '
    /^name = "knowledgehub"$/ { found=1; next }
    found && /^version = "/ { print $2; exit }
' "$ROOT/kb-next/uv.lock" 2>/dev/null)"
version_note="config.py=${root_version:-?} pyproject=${pyproject_version:-?} PRODUCT_VERSION=${product_version:-?} uv.lock=${lock_version:-?}"
if [ -f "$ROOT/VERSION" ]; then
    payload_version="$(tr -d '[:space:]' < "$ROOT/VERSION")"
    version_note="$version_note VERSION=${payload_version:-?}"
else
    payload_version="$root_version"
fi
if [ -z "$root_version" ] || [ -z "$pyproject_version" ] || [ -z "$product_version" ] || [ -z "$lock_version" ]; then
    echo "[integrity] 无法读取完整版本号：$version_note" >&2
    fail=1
elif [ "$root_version" != "$pyproject_version" ] || [ "$root_version" != "$product_version" ] \
    || [ "$root_version" != "$lock_version" ] || [ "$root_version" != "$payload_version" ]; then
    echo "[integrity] 版本不一致：$version_note" >&2
    fail=1
else
    echo "[integrity] 版本一致：$root_version"
fi

case "$MODE" in
  fpk)
    need run.sh
    grep -q 'start_gateway' "$ROOT/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 启动器没有拉起混合网关" >&2; fail=1; }
    grep -q 'kb_gateway.py' "$ROOT/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 启动器没有引用混合网关脚本" >&2; fail=1; }
    grep -q 'workdocs' "$ROOT/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 启动器没有准备文档库目录（workdocs）" >&2; fail=1; }
    grep -q 'start_agent' "$ROOT/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 启动器没有拉起新智能体" >&2; fail=1; }
    ;;
  mac)
    need mac/kbctl
    need mac/env.mac.sh
    need_macho_exec mac/KBShell
    grep -q 'start_agent' "$ROOT/mac/kbctl" 2>/dev/null \
        || { echo "[integrity] macOS 启动器没有拉起新智能体" >&2; fail=1; }
    # kbctl 通过 AGENT_ROOT（默认 $ROOT/kb-next）拼网关路径，源码里是
    # "$AGENT_ROOT/gateway/kb_gateway.py"；检查实际引用并另核 AGENT_ROOT 默认值。
    grep -q 'gateway/kb_gateway.py' "$ROOT/mac/kbctl" 2>/dev/null \
        && grep -q 'AGENT_ROOT="\${KB_AGENT_ROOT:-\$ROOT/kb-next}"' "$ROOT/mac/kbctl" 2>/dev/null \
        || { echo "[integrity] macOS 启动器没有拉起混合网关" >&2; fail=1; }
    grep -q 'kb_gateway.py' "$ROOT/mac/kbctl" 2>/dev/null \
        || { echo "[integrity] macOS 启动器没有引用混合网关脚本" >&2; fail=1; }
    grep -q 'workdocs' "$ROOT/mac/env.mac.sh" 2>/dev/null \
        || { echo "[integrity] macOS 环境脚本没有准备文档库目录（workdocs）" >&2; fail=1; }
    ;;
  source)
    need deploy/fpk/payload/run.sh
    need mac/kbctl
    need_macho_exec mac/KBShell
    need mac/installer/AppShell.swift
    grep -q 'win.appearance = NSAppearance(named: .aqua)' "$ROOT/mac/installer/AppShell.swift" 2>/dev/null \
        && grep -q 'win.titlebarAppearsTransparent = true' "$ROOT/mac/installer/AppShell.swift" 2>/dev/null \
        && ! grep -q 'NSAppearance(named: .darkAqua)' "$ROOT/mac/installer/AppShell.swift" 2>/dev/null \
        || { echo "[integrity] macOS 桌面壳顶部栏不是浅色主题" >&2; fail=1; }
    grep -q 'writeReleaseMarker' "$ROOT/mac/installer/Installer.swift" 2>/dev/null \
        || { echo "[integrity] macOS 安装器升级后不会刷新版本标记" >&2; fail=1; }
    grep -q 'static let commit' "$ROOT/mac/installer/build.sh" 2>/dev/null \
        || { echo "[integrity] macOS 构建未写入提交号" >&2; fail=1; }
    need mac/env.mac.sh
    grep -q 'start_agent' "$ROOT/deploy/fpk/payload/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 源启动器没有拉起新智能体" >&2; fail=1; }
    grep -q 'start_gateway' "$ROOT/deploy/fpk/payload/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 源启动器没有拉起混合网关" >&2; fail=1; }
    grep -q 'kb_gateway.py' "$ROOT/deploy/fpk/payload/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 源启动器没有引用混合网关脚本" >&2; fail=1; }
    grep -q 'workdocs' "$ROOT/deploy/fpk/payload/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 源启动器没有准备文档库目录（workdocs）" >&2; fail=1; }
    grep -q 'start_agent' "$ROOT/mac/kbctl" 2>/dev/null \
        || { echo "[integrity] macOS 启动器没有拉起新智能体" >&2; fail=1; }
    grep -q 'start_gateway' "$ROOT/mac/kbctl" 2>/dev/null \
        || { echo "[integrity] macOS 启动器没有拉起混合网关" >&2; fail=1; }
    grep -q 'kb_gateway.py' "$ROOT/mac/kbctl" 2>/dev/null \
        || { echo "[integrity] macOS 启动器没有引用混合网关脚本" >&2; fail=1; }
    grep -q 'workdocs' "$ROOT/mac/env.mac.sh" 2>/dev/null \
        || { echo "[integrity] macOS 环境脚本没有准备文档库目录（workdocs）" >&2; fail=1; }
    ;;
  *)
    echo "[integrity] 必须指定 fpk、mac 或 source 模式" >&2
    fail=1
    ;;
esac
if [ "$fail" -ne 0 ]; then
    echo "[integrity] FAIL：交付物不完整，拒绝继续打包" >&2
    exit 1
fi
echo "[integrity] OK：旧站、新智能体、混合网关与启动配置齐全"
