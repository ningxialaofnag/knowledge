#!/bin/bash
# 发版完整性门禁的确定性正反例：整包齐全通过；缺智能体、缺路由、缺启动项或版本不一致必须拒绝。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
GATE="$ROOT/deploy/check_release_integrity.sh"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/kb-integrity-test.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

passed=0
failed=0

make_tree() {
    local d="$1"
    mkdir -p "$d/templates" "$d/kb-next/src/langbot/pkg/product/web_user" \
        "$d/kb-next/src/langbot/pkg/product" "$d/kb-next/gateway" \
        "$d/kb-next/sdk" "$d/deploy/fpk/payload" "$d/mac"
    printf 'app\n' > "$d/app.py"
    printf 'agent-settings?embed=1&only=agent\n' > "$d/templates/main.html"
    printf 'VERSION = _env(\x27KB_VERSION\x27, \x270.0.111\x27)\n' > "$d/config.py"
    printf 'kb-next\n' > "$d/kb-next/main.py"
    printf '[project]\nversion = "0.0.111"\n' > "$d/kb-next/pyproject.toml"
    printf '[project]\nversion = "0.0.111"\n' > "$d/kb-next/sdk/pyproject.toml"
    printf 'PRODUCT_VERSION = "0.0.111"\n' > "$d/kb-next/src/langbot/pkg/product/version.py"
    printf '[[package]]\nname = "knowledgehub"\nversion = "0.0.111"\n' > "$d/kb-next/uv.lock"
    printf 'route("/agent-settings")\n' > "$d/kb-next/src/langbot/pkg/product/web_user/routes_shell.py"
    printf 'KB_LEGACY_PORT = 1\n' > "$d/kb-next/gateway/kb_gateway.py"
    printf 'requirements\n' > "$d/deploy/requirements-agent.txt"
    printf '#!/bin/bash\nAGENT_ROOT="$ROOT/kb-next"\nGATEWAY="$AGENT_ROOT/gateway/kb_gateway.py"\nmkdir -p "$RAG_SOURCES_DIR/workdocs"\nstart_agent\nstart_gateway\n' > "$d/deploy/fpk/payload/run.sh"
    printf '#!/bin/bash\nAGENT_ROOT="$ROOT/kb-next"\nGATEWAY="$AGENT_ROOT/gateway/kb_gateway.py"\nmkdir -p "$RAG_SOURCES_DIR/workdocs"\nstart_agent\nstart_gateway\n' > "$d/run.sh"
    printf '#!/bin/bash\nAGENT_ROOT="${KB_AGENT_ROOT:-$ROOT/kb-next}"\nGATEWAY="$AGENT_ROOT/gateway/kb_gateway.py"\nstart_agent\nstart_gateway\n' > "$d/mac/kbctl"
    printf 'mkdir -p "$KB_SOURCES_DIR/workdocs"\n' > "$d/mac/env.mac.sh"
}

run_gate() {
    local dir="$1" mode="$2"
    bash "$GATE" "$dir" "$mode" >"$WORK/out.txt" 2>&1
    return $?
}

expect_of() {
    local name="$1" dir="$2" mode="$3" want="$4"
    local rc
    run_gate "$dir" "$mode"
    rc=$?
    if [ "$want" = "ok" ]; then
        if [ "$rc" -eq 0 ]; then passed=$((passed + 1)); printf 'PASS %s\n' "$name"
        else failed=$((failed + 1)); printf 'FAIL %s (expected 0, got %s)\n' "$name" "$rc"; sed 's/^/  /' "$WORK/out.txt"
        fi
    else
        if [ "$rc" -ne 0 ]; then passed=$((passed + 1)); printf 'PASS %s (rejected)\n' "$name"
        else failed=$((failed + 1)); printf 'FAIL %s (expected rejection, got 0)\n' "$name"; sed 's/^/  /' "$WORK/out.txt"
        fi
    fi
}

tree="$WORK/ok"
make_tree "$tree"
expect_of "完整源码通过(source)" "$tree" source ok
expect_of "完整载荷通过(fpk)" "$tree" fpk ok
expect_of "完整载荷通过(mac)" "$tree" mac ok

tree="$WORK/no-agent"
make_tree "$tree"; rm "$tree/kb-next/main.py"
expect_of "缺新智能体拒绝(source)" "$tree" source fail

tree="$WORK/no-route"
make_tree "$tree"; rm "$tree/kb-next/src/langbot/pkg/product/web_user/routes_shell.py"
expect_of "缺设置路由文件拒绝(source)" "$tree" source fail

tree="$WORK/route-text"
make_tree "$tree"; printf 'route("/other")\n' > "$tree/kb-next/src/langbot/pkg/product/web_user/routes_shell.py"
expect_of "路由文件不含/agent-settings拒绝(source)" "$tree" source fail

tree="$WORK/no-gateway"
make_tree "$tree"; rm "$tree/kb-next/gateway/kb_gateway.py"
expect_of "缺混合网关拒绝(source)" "$tree" source fail

tree="$WORK/no-run"
make_tree "$tree"; rm "$tree/deploy/fpk/payload/run.sh"
expect_of "缺FPK启动器拒绝(source)" "$tree" source fail

tree="$WORK/run-no-agent"
make_tree "$tree"; printf '#!/bin/bash\nAGENT_ROOT="$ROOT/kb-next"\nGATEWAY="$AGENT_ROOT/gateway/kb_gateway.py"\nmkdir -p "$RAG_SOURCES_DIR/workdocs"\nstart_gateway\n' > "$tree/deploy/fpk/payload/run.sh"
expect_of "FPK启动器缺start_agent拒绝(source)" "$tree" source fail

tree="$WORK/mac-no-gateway"
make_tree "$tree"; printf '#!/bin/bash\nstart_agent\n' > "$tree/mac/kbctl"
expect_of "macOS启动器缺混合网关拒绝(source)" "$tree" source fail

tree="$WORK/no-workdocs-run"
make_tree "$tree"; printf '#!/bin/bash\nAGENT_ROOT="$ROOT/kb-next"\nGATEWAY="$AGENT_ROOT/gateway/kb_gateway.py"\nstart_agent\nstart_gateway\n' > "$tree/run.sh"
expect_of "FPK启动器缺文档库目录拒绝(fpk)" "$tree" fpk fail

tree="$WORK/no-workdocs-mac"
make_tree "$tree"; printf '#!/bin/bash\n' > "$tree/mac/env.mac.sh"
expect_of "macOS环境脚本缺文档库目录拒绝(mac)" "$tree" mac fail

tree="$WORK/pyproject-version"
make_tree "$tree"; printf '[project]\nversion = "0.0.110"\n' > "$tree/kb-next/pyproject.toml"
expect_of "pyproject版本不一致拒绝(source)" "$tree" source fail

tree="$WORK/product-version"
make_tree "$tree"; printf 'PRODUCT_VERSION = "0.0.110"\n' > "$tree/kb-next/src/langbot/pkg/product/version.py"
expect_of "PRODUCT_VERSION版本不一致拒绝(source)" "$tree" source fail

tree="$WORK/lock-version"
make_tree "$tree"; printf '[[package]]\nname = "knowledgehub"\nversion = "0.0.110"\n' > "$tree/kb-next/uv.lock"
expect_of "uv.lock版本不一致拒绝(source)" "$tree" source fail

tree="$WORK/payload-version"
make_tree "$tree"; printf '0.0.110\n' > "$tree/VERSION"
expect_of "载荷VERSION版本不一致拒绝(source)" "$tree" source fail

tree="$WORK/no-config"
make_tree "$tree"; rm "$tree/config.py"
expect_of "缺config.py拒绝(source)" "$tree" source fail

tree="$WORK/no-version-file"
make_tree "$tree"; rm "$tree/kb-next/src/langbot/pkg/product/version.py"
expect_of "缺PRODUCT_VERSION拒绝(source)" "$tree" source fail

printf '\n%d passed, %d failed\n' "$passed" "$failed"
[ "$failed" -eq 0 ]
