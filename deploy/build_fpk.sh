#!/bin/bash
# deploy/build_fpk.sh — 打飞牛 fpk 安装包（T3.9）
#
#   ./deploy/build_fpk.sh                 # 发布包（嵌入模型，不内置 Node，约 70MB）
#   ./deploy/build_fpk.sh --with-node     # 完整包（内置 Node，约 121MB，超过 Gitee 单文件 100MB）
#   ./deploy/build_fpk.sh --no-models     # 瘦包（模型在首次启动时提示下载，约 60MB）
#   ./deploy/build_fpk.sh --version 1.0.1
#
# 产物： dist/kb-agent_<version>_all.fpk
#
# 包结构（应用中心约定）：
#   fpk/
#   ├── manifest           应用元信息（版本/端口/显示名）
#   ├── cmd/               install_init / main / upgrade ... 生命周期脚本
#   ├── config/            privilege（运行用户）、resource（共享目录）
#   ├── ui/                桌面图标与入口
#   ├── wizard/            （预留：应用中心安装向导）
#   └── app.tgz            实际程序：代码 + Node + 模型；安装时解到 target/
#
# 升级行为：应用中心替换 target/，var/（数据、配置、知识库）不动。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FPK="$ROOT/deploy/fpk"
BUILD="$ROOT/deploy/.build"
DIST="$ROOT/dist"
# 不给 --version 时跟 config.py 走，同时避免手写版本漂移。
VERSION="$(sed -nE "s/.*VERSION = _env\('KB_VERSION', '([0-9]+\.[0-9]+\.[0-9]+)'\).*/\1/p" "$ROOT/config.py" | head -1)"
[ -n "$VERSION" ] || VERSION="1.0.0"
WITH_NODE=0
WITH_MODELS=1
WITH_WEIGHTS=0
NODE_SRC="${KB_NODE_SRC:-/vol2/@appcenter/nodejs_v22/bin/node}"

while [ $# -gt 0 ]; do
    case "$1" in
        --version)  VERSION="$2"; shift 2 ;;
        --out)      DIST="$2"; shift 2 ;;
        --no-node)  WITH_NODE=0; shift ;;
        --with-node) WITH_NODE=1; shift ;;
        --no-models) WITH_MODELS=0; shift ;;
        --with-weights) WITH_WEIGHTS=1; shift ;;
        -h|--help)  sed -n '2,20p' "$0"; exit 0 ;;
        *) echo "未知参数: $1" >&2; exit 1 ;;
    esac
done

# sed -i 在 macOS(BSD) 上必须带空后缀，Linux(GNU) 上带后缀会生成 .bak。
# 主线在 Mac 上，打包有时在 NAS 上，两边都要能跑。
if sed --version >/dev/null 2>&1; then SEDI=(sed -i); else SEDI=(sed -i ''); fi

echo "[build] 版本 ${VERSION}  root=${ROOT}"
[ -f "$FPK/manifest" ] || { echo "缺少 $FPK/manifest" >&2; exit 1; }
bash "$ROOT/deploy/check_release_integrity.sh" "$ROOT" source \
    || { echo "[build] 发版完整性检查未通过，停止构建" >&2; exit 1; }

rm -rf "$BUILD"
mkdir -p "$BUILD/stage/cmd" "$BUILD/payload"

# ---- 1. 应用中心骨架 ----
cp "$FPK/manifest" "$BUILD/stage/manifest"
"${SEDI[@]}" "s/__VERSION__/${VERSION}/; s/__PORT__/8765/" "$BUILD/stage/manifest"
cp -r "$FPK/cmd" "$FPK/config" "$FPK/ui" "$FPK/wizard" "$BUILD/stage/"
# 生命周期脚本里的 __VERSION__ 也要替换（env 文件里会写 KB_VERSION）
"${SEDI[@]}" "s/__VERSION__/${VERSION}/g" "$BUILD/stage/cmd/package"
cp "$FPK/ICON.PNG" "$FPK/ICON_256.PNG" "$BUILD/stage/"
chmod +x "$BUILD/stage/cmd/"*
[ -f "$BUILD/stage/ui/index.cgi" ] && chmod +x "$BUILD/stage/ui/index.cgi"

# ---- 2. 程序载荷 ----
# 只带程序：不带数据（data/sources/logs/…）、不带开发内部台账
# （AUDIT/TASK/PHASE 报告、交接说明、原始会话存档），也不带本机部署产物。
echo "[build] 复制程序文件"
rsync -a --delete \
    --exclude='.git' --exclude='venv' --exclude='/data' --exclude='/logs' \
    --exclude='.venv' --exclude='kb-next/docs' --exclude='kb-next/tests' \
    --exclude='/sources' --exclude='/inbox' --exclude='/backups' --exclude='/exports' \
    --exclude='/shots' --exclude='/attic' --exclude='/run' --exclude='/wiki' \
    --exclude='/models' --exclude='/dist' --exclude='/runtime' \
    --exclude='__pycache__' --exclude='*.pyc' \
    --exclude='*.bak.*' --exclude='.env' --exclude='.build' \
    --exclude='deploy/fpk' --exclude='deploy/.build' \
    --exclude='_nas-deploy' --exclude='_case-collisions' --exclude='.[d]sh*' \
    --exclude='node_modules' --exclude='.DS_Store' --exclude='._*' \
    --exclude='docs/会话存档' \
    --exclude='/docs/evidence' --exclude='/docs/design' \
    --exclude='/kb-next-dev' --exclude='.pytest_cache' --exclude='.ruff_cache' \
    --exclude='/docs/shots' \
    --exclude='/AUDIT_REPORT.md' --exclude='/AUDIT_TASK.md' --exclude='/IMPROVEMENT_REPORT.md' \
    --exclude='/PHASE*_REPORT.md' --exclude='/VERIFY_REPORT.md' --exclude='/TASK_*.md' \
    --exclude='/复制说明-*.md' \
    --exclude='/docs/交接-*.md' --exclude='/docs/接手说明-*.md' --exclude='/docs/交付-*.md' \
    "$ROOT/" "$BUILD/payload/"

# 可打印版用户手册（dist 被 rsync 排除，单独带上；装了包的人不用再跑 chromium）
if [ -f "$ROOT/dist/用户手册.pdf" ]; then
    mkdir -p "$BUILD/payload/docs"
    cp "$ROOT/dist/用户手册.pdf" "$BUILD/payload/docs/用户手册.pdf"
    echo "[build] 已带可打印手册 $(du -h "$BUILD/payload/docs/用户手册.pdf" | cut -f1)"
fi

cp "$FPK/payload/run.sh" "$BUILD/payload/run.sh"
chmod +x "$BUILD/payload/run.sh"
bash "$ROOT/deploy/check_release_integrity.sh" "$BUILD/payload" fpk \
    || { echo "[build] 打出的载荷缺旧站/新智能体/网关，停止出包" >&2; exit 1; }
printf '%s\n' "$VERSION" > "$BUILD/payload/VERSION"
printf 'built_at=%s\nnode=%s\nmodels=%s\n' \
    "$(date '+%Y-%m-%d %H:%M:%S')" "$WITH_NODE" "$WITH_MODELS" \
    > "$BUILD/payload/BUILD_INFO"

# Node 运行时：飞牛应用中心里有 nodejs_v22，但用户不一定装，直接带上
if [ "$WITH_NODE" = 1 ]; then
    if [ -x "$NODE_SRC" ]; then
        mkdir -p "$BUILD/payload/node"
        cp "$NODE_SRC" "$BUILD/payload/node/node"
        chmod +x "$BUILD/payload/node/node"
        echo "[build] 已内置 Node: $("$BUILD/payload/node/node" --version 2>/dev/null || echo '?')"
    else
        echo "[build] 警告：找不到 ${NODE_SRC}，通道服务需要目标机自带 Node 20+" >&2
    fi
fi

# 嵌入模型：BGE 中文（ONNX FP32 是主路径；torch 权重只在 ONNX 不可用时兜底，
# 默认不带，包小一半、构建快一倍。要完整兜底加 --with-weights）
if [ "$WITH_MODELS" = 1 ]; then
    MODEL_DIR="models/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master"
    ONNX_DIR="models/onnx"
    if [ -d "$ROOT/$MODEL_DIR" ]; then
        mkdir -p "$BUILD/payload/$MODEL_DIR"
        if [ "$WITH_WEIGHTS" = 1 ]; then
            cp -r "$ROOT/$MODEL_DIR/." "$BUILD/payload/$MODEL_DIR/"
        else
            # 只带 tokenizer/config（ONNX 编码器要用），不带 92MB×2 的权重
            for f in config.json tokenizer.json tokenizer_config.json special_tokens_map.json \
                     vocab.txt modules.json sentence_bert_config.json README.md; do
                [ -f "$ROOT/$MODEL_DIR/$f" ] && cp "$ROOT/$MODEL_DIR/$f" "$BUILD/payload/$MODEL_DIR/"
            done
            [ -d "$ROOT/$MODEL_DIR/1_Pooling" ] && cp -r "$ROOT/$MODEL_DIR/1_Pooling" "$BUILD/payload/$MODEL_DIR/"
        fi
    else
        echo "[build] 警告：缺少 $MODEL_DIR，打包后需联网下载模型" >&2
    fi
    if [ -f "$ROOT/$ONNX_DIR/bge-small-zh-v1.5.onnx" ]; then
        mkdir -p "$BUILD/payload/$ONNX_DIR"
        cp "$ROOT/$ONNX_DIR/bge-small-zh-v1.5.onnx" "$BUILD/payload/$ONNX_DIR/"
    elif [ -d "$ROOT/$ONNX_DIR" ]; then
        mkdir -p "$BUILD/payload/$ONNX_DIR"
        cp -r "$ROOT/$ONNX_DIR/." "$BUILD/payload/$ONNX_DIR/"
    fi
    echo "[build] 已内置嵌入模型 $(du -sh "$BUILD/payload/models" 2>/dev/null | cut -f1)"
fi

# ---- 3. 压载荷，拼 fpk ----
# 用 pigz -1：300MB 级载荷用 gzip -9 要几分钟且吃内存，-1 体积只差几个百分点。
pack() {  # pack <源目录> <输出文件>
    local src="$1" out="$2"
    if command -v pigz >/dev/null 2>&1; then
        nice -n 5 bash -c "tar cf - -C '$src' . | pigz -1 -p 4 > '$out'" || return 1
    else
        tar -C "$src" -czf "$out" . || return 1
    fi
    gzip -t "$out" 2>/dev/null || { echo "[build] 压缩包校验失败: $out" >&2; return 1; }
}

# 应用中心的 app.tgz 是解到 ${TRIM_APPDEST} 根下的（2026-12-13 真机确认），
# 不是解到 target/。为了让程序整体落在一个子目录里、不和包自带的
# cmd/config/ui 混在一起，载荷统一放到 kb/ 下 → 解包后是 <app>/kb/。
echo "[build] 打包 app.tgz（载荷在 kb/ 下）"
mkdir -p "$BUILD/app"
mv "$BUILD/payload" "$BUILD/app/kb"
# 新版 fnOS 从 app.tgz 解出的 target 目录读 desktop_uidir/config 来注册桌面入口
# （app_service）。入口配置必须和 kb/ 一起进 app.tgz；只放 FPK 外层时
# 应用能装能启动，但桌面不出现图标、手机飞牛 App 也看不到应用。
# FPK 外层 ui 继续保留，兼容旧版 fnOS。
cp -r "$FPK/ui" "$BUILD/app/ui"
# 悬空软链会让应用中心设置目录权限时 acl_get_file 失败（10234），
# 打包前拦下来，不要等装到真机才发现。
DANGLING="$(find "$BUILD/app" -type l 2>/dev/null | while IFS= read -r l; do [ -e "$l" ] || printf '%s\n' "$l"; done)"
if [ -n "$DANGLING" ]; then
    echo "[build] ✗ 载荷里有悬空软链，飞牛安装会报 10234：" >&2
    printf '%s\n' "$DANGLING" >&2
    exit 1
fi
pack "$BUILD/app" "$BUILD/stage/app.tgz" || exit 1
tar tzf "$BUILD/stage/app.tgz" | grep -qx './ui/config' \
    || { echo "[build] ✗ app.tgz 里缺 ui/config，桌面图标不会注册" >&2; exit 1; }
tar tzf "$BUILD/stage/app.tgz" | grep -qx './ui/images/icon_256.png' \
    || { echo "[build] ✗ app.tgz 里缺 ui/images/icon_256.png" >&2; exit 1; }

# ---- 3.5 载荷自检：MCP 路由必须在包里（S-131，2026-12-13）----
# 起因：0.0.57 的「代码原地覆盖」式升级用一份没有 mcp_http 挂载块的 app.py
# 覆盖了线上，结果 /mcp 全 404，客户端只报 `SSE error: Non-200 status code (404)`，
# 排查了半天才发现是"文件在、没人挂载"。包里缺这两样 = 装上去必断，
# 所以在这里直接拦住，不让它出包（比装完再查便宜得多）。
if ! grep -q 'build_blueprint' "$BUILD/app/kb/app.py" 2>/dev/null; then
    echo "[build] ✗ 载荷里的 app.py 没有 MCP 挂载块（import mcp_http / register_blueprint）" >&2
    echo "[build]   装上去就是 /mcp 全 404。先修 app.py 再出包。" >&2
    exit 1
fi
if ! tar tzf "$BUILD/stage/app.tgz" | grep -q 'mcp_http\.py'; then
    echo "[build] ✗ 载荷里缺 mcp_http.py（MCP 的 HTTP 传输实现）" >&2
    exit 1
fi
echo "[build] 载荷自检：MCP 挂载块 + mcp_http.py 都在"

mkdir -p "$DIST"
OUT="$DIST/kb-agent_${VERSION}_all.fpk"
echo "[build] 生成 ${OUT}"
pack "$BUILD/stage" "$OUT" || exit 1

SIZE="$(du -h "$OUT" | cut -f1)"
echo "[build] 完成：${OUT}（${SIZE}）"
tar tzf "$OUT" | head -20
echo "[build] 载荷文件数：$(tar tzf "${BUILD}/stage/app.tgz" | wc -l)"
