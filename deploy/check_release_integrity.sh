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
need app.py
need templates/main.html
need kb-next/main.py
need kb-next/uv.lock
need kb-next/pyproject.toml
need kb-next/sdk/pyproject.toml
need kb-next/sdk/src/langbot_plugin/runtime/__init__.py
need kb-next/sdk/src/langbot_plugin/runtime/bounded_executor.py
need kb-next/src/langbot/pkg/platform/sources/satori.yaml
need kb-next/sdk/src/langbot_plugin/cli/run/__init__.py
need kb-next/src/langbot/pkg/product/web_user/routes_shell.py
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
case "$MODE" in
  fpk)
    need run.sh
    grep -q 'kb-next/gateway/kb_gateway.py' "$ROOT/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 启动器没有拉起混合网关" >&2; fail=1; }
    grep -q 'start_agent' "$ROOT/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 启动器没有拉起新智能体" >&2; fail=1; }
    ;;
  mac)
    need mac/kbctl
    grep -q 'start_agent' "$ROOT/mac/kbctl" 2>/dev/null \
        || { echo "[integrity] macOS 启动器没有拉起新智能体" >&2; fail=1; }
    # kbctl 通过 AGENT_ROOT（默认 $ROOT/kb-next）拼网关路径，源码里是
    # "$AGENT_ROOT/gateway/kb_gateway.py"；检查实际引用并另核 AGENT_ROOT 默认值。
    grep -q 'gateway/kb_gateway.py' "$ROOT/mac/kbctl" 2>/dev/null \
        && grep -q 'AGENT_ROOT="\${KB_AGENT_ROOT:-\$ROOT/kb-next}"' "$ROOT/mac/kbctl" 2>/dev/null \
        || { echo "[integrity] macOS 启动器没有拉起混合网关" >&2; fail=1; }
    ;;
  source)
    need deploy/fpk/payload/run.sh
    need mac/kbctl
    grep -q 'writeReleaseMarker' "$ROOT/mac/installer/Installer.swift" 2>/dev/null \
        || { echo "[integrity] macOS 安装器升级后不会刷新版本标记" >&2; fail=1; }
    grep -q 'static let commit' "$ROOT/mac/installer/build.sh" 2>/dev/null \
        || { echo "[integrity] macOS 构建未写入提交号" >&2; fail=1; }
    grep -q 'start_agent' "$ROOT/deploy/fpk/payload/run.sh" 2>/dev/null \
        || { echo "[integrity] FPK 源启动器没有拉起新智能体" >&2; fail=1; }
    grep -q 'start_agent' "$ROOT/mac/kbctl" 2>/dev/null \
        || { echo "[integrity] macOS 启动器没有拉起新智能体" >&2; fail=1; }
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
