#!/usr/bin/env bash
# 知识中枢 裸机安装/升级脚本（Linux，Python 3.10+）—— T3.9 安装向导
#
#   ./deploy/install.sh                 # 交互式向导（端口/数据目录/认证/模型检查）
#   ./deploy/install.sh --yes           # 全默认，不提问（适合脚本/远程执行）
#   ./deploy/install.sh --check         # 只体检，不安装
#   ./deploy/install.sh --port 8080 --data-dir /vol2/kb/data
#   ./deploy/install.sh --no-start      # 只装依赖，不启动
#   ./deploy/install.sh --systemd       # 另装 systemd 单元（需 root）
#   ./deploy/install.sh --no-cron       # 不登记定时任务（默认会登记自愈/台账/开机自启）
#   ./deploy/install.sh --skip-model-download  # 不自动下载嵌入模型（离线机/自己放好模型）
#
# 幂等：可重复执行；已有 venv/、.env 不会被覆盖。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"

WITH_SYSTEMD=0
START=1
CHECK=0
ASSUME_YES=0
SKIP_DEPS=0
WITH_CRON=1
AUTO_MODEL=1
PORT_SET=""
DATA_DIR_SET=""
SOURCES_SET=""
while [ $# -gt 0 ]; do
  case "$1" in
    --systemd)     WITH_SYSTEMD=1 ;;
    --no-start)    START=0 ;;
    --check)       CHECK=1 ;;
    --yes|-y)      ASSUME_YES=1 ;;
    --skip-deps)   SKIP_DEPS=1 ;;
    --no-cron)     WITH_CRON=0 ;;
    --skip-model-download|--skip-model) AUTO_MODEL=0 ;;
    --port)        PORT_SET="${2:-}"; shift ;;
    --data-dir)    DATA_DIR_SET="${2:-}"; shift ;;
    --sources)     SOURCES_SET="${2:-}"; shift ;;
    -h|--help)     sed -n '2,13p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 1 ;;
  esac
  shift
done

say() { echo "[install] $*"; }
ask() {  # ask <变量名> <提示> <默认值>
  local _var="$1" _prompt="$2" _def="$3" _ans=""
  if [ "$ASSUME_YES" = 1 ]; then eval "$_var=\"\$_def\""; return 0; fi
  if [ ! -t 0 ]; then eval "$_var=\"\$_def\""; return 0; fi
  read -r -p "$_prompt [$_def]: " _ans || true
  eval "$_var=\"\${_ans:-\$_def}\""
}

PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "找不到 $PY，请先安装 Python 3.10+" >&2; exit 1
fi
"$PY" - <<'PYEOF'
import sys
if sys.version_info < (3, 10):
    sys.exit("需要 Python 3.10+，当前 %s" % sys.version.split()[0])
PYEOF
say "Python: $($PY -V 2>&1)"

# ---- 只体检 ----
if [ "$CHECK" = 1 ]; then
  say "体检模式（不改任何文件）"
  if [ -x venv/bin/python ]; then
    ./venv/bin/python tools/diag.py || true
  else
    say "还没装（没有 venv/）"
  fi
  exit 0
fi

# ---- 1. 向导：基础目录与端口 ----
if [ -f .env ]; then
  set -a; . ./.env; set +a
fi
DEF_PORT="${RAG_PORT:-8765}"
DEF_DATA="${RAG_DATA_DIR:-$HERE/data}"
DEF_SRC="${RAG_SOURCES_DIR:-$HERE/sources}"
[ -n "$PORT_SET" ] && DEF_PORT="$PORT_SET"
[ -n "$DATA_DIR_SET" ] && DEF_DATA="$DATA_DIR_SET"
[ -n "$SOURCES_SET" ] && DEF_SRC="$SOURCES_SET"

if [ "$ASSUME_YES" = 0 ] && [ -t 0 ] && [ ! -f .env ]; then
  echo
  echo "—— 知识中枢安装向导（回车用默认值）——"
fi
ask WIZ_PORT   "网页端口"     "$DEF_PORT"
ask WIZ_DATA   "数据目录"     "$DEF_DATA"
ask WIZ_SRC    "资料目录"     "$DEF_SRC"
mkdir -p logs "$WIZ_DATA" "$WIZ_SRC" "$WIZ_SRC/workdocs"
say "端口=$WIZ_PORT  数据=$WIZ_DATA  资料=$WIZ_SRC"

# ---- 2. 依赖 ----
if [ "$SKIP_DEPS" = 0 ]; then
  if [ ! -x venv/bin/python ]; then
    say "创建虚拟环境 venv/"
    "$PY" -m venv venv
  fi
  say "安装依赖（首次约 5-10 分钟，torch 较重）"
  ./venv/bin/python -m pip install -q -U pip wheel
  ./venv/bin/python -m pip install -q -r deploy/requirements-server.txt
else
  say "--skip-deps：跳过依赖安装"
fi

# ---- 3. 配置 ----
if [ ! -f .env ]; then
  PASS="$($PY -c 'import secrets;print(secrets.token_urlsafe(18))')"
  cat > .env <<EOF
# 由 deploy/install.sh 生成。改完重启生效（./restart_app.sh）
RAG_HOST=0.0.0.0
RAG_PORT=${WIZ_PORT}
RAG_AUTH_USER=kb
RAG_AUTH_PASS=${PASS}
RAG_DATA_DIR=${WIZ_DATA}
RAG_SOURCES_DIR=${WIZ_SRC}
RAG_MODEL_PATH=${HERE}/models/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master
RAG_ONNX_MODEL=${HERE}/models/onnx/bge-small-zh-v1.5.onnx
# 配额（T3.9）：装到别人机器上先兜住磁盘
# 2026-12-12 对齐代码默认值：config.py 的 RAG_MAX_FILE_MB 已在 12-11 从 100 改到 1024
# （用户报「文件夹上传全废」，整文件夹必然夹带大文件）。这里再写 100 会让新机器和本机不一样。
RAG_QUOTA_ATTACH_MB=1024
RAG_QUOTA_INBOX_MB=20480
RAG_QUOTA_DATA_MB=30720
RAG_QUOTA_MAX_SESSIONS=2000
# 模型服务 Key（也可在网页「系统设置 → 模型服务」里填）
DEEPSEEK_API_KEY=
EOF
  chmod 600 .env
  say "已生成 .env：账号 kb，密码在 .env 的 RAG_AUTH_PASS"
  say "（请把 DEEPSEEK_API_KEY 填进 .env，或在网页设置里填）"
else
  say "已有 .env，保留不动（需要的键请手动补）"
fi

set -a
# shellcheck disable=SC1091
. ./.env
set +a

# ---- 4. 模型检查 ----
MODEL_DIR="${RAG_MODEL_PATH:-$HERE/models/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master}"
if [ ! -f "$MODEL_DIR/config.json" ]; then
  if [ "$AUTO_MODEL" = 1 ]; then
    say "缺少嵌入模型，尝试从 HuggingFace 镜像自动下载（约 100MB，国内镜像）..."
    mkdir -p "$MODEL_DIR"
    if HF_ENDPOINT="${HF_ENDPOINT:-https://hf-mirror.com}" ./venv/bin/python - "$MODEL_DIR" <<'PYEOF'
import os, sys
try:
    from huggingface_hub import snapshot_download
except Exception as e:
    sys.exit("缺少 huggingface_hub：%s" % e)
target = sys.argv[1]
os.makedirs(target, exist_ok=True)
snapshot_download(repo_id="BAAI/bge-small-zh-v1.5", local_dir=target)
if not os.path.isfile(os.path.join(target, "config.json")):
    sys.exit("下载完成但没有 config.json")
PYEOF
    then
      say "嵌入模型已下载：$MODEL_DIR"
    else
      cat >&2 <<EOF
[install] 自动下载嵌入模型失败。请任选一种方式放好后重跑：
  # ModelScope（国内快）
  pip install modelscope
  modelscope download --model AI-ModelScope/bge-small-zh-v1.5 --local_dir "$MODEL_DIR"
  # 或 HuggingFace 镜像
  HF_ENDPOINT=https://hf-mirror.com huggingface-cli download BAAI/bge-small-zh-v1.5 --local-dir "$MODEL_DIR"
  # 或直接装官方 fpk（内置模型，见 deploy/build_fpk.sh）
  # 离线机器可用 --skip-model-download 跳过下载（模型需自己放到 $MODEL_DIR）
EOF
      exit 1
    fi
  else
    cat >&2 <<EOF
[install] 缺少嵌入模型：$MODEL_DIR
已按 --skip-model-download 跳过自动下载；请把模型放到该目录后重跑。
任选一种方式下载：
  # ModelScope（国内快）
  pip install modelscope
  modelscope download --model AI-ModelScope/bge-small-zh-v1.5 --local_dir "$MODEL_DIR"
  # 或 HuggingFace 镜像
  HF_ENDPOINT=https://hf-mirror.com huggingface-cli download BAAI/bge-small-zh-v1.5 --local-dir "$MODEL_DIR"
EOF
    exit 1
  fi
fi

# ---- 4.5 定时任务：崩溃自愈 / 台账采样 / 开机自启 ----
# 只装依赖和起一次服务，等于「装完能开到第一次崩溃」。这三条才是 T4.1 的
# 「装完不改代码能跑」与 T4.2 的「断线 ≤2 次且自动恢复」。
if [ "$WITH_CRON" = 1 ]; then
  if [ -x deploy/cron.sh ]; then
    if ! bash deploy/cron.sh install; then
      say "定时任务登记失败（不影响本次启动）：手动跑 ./deploy/cron.sh install"
    fi
  else
    say "deploy/cron.sh 不在，跳过定时任务登记"
  fi
else
  say "已按 --no-cron 跳过定时任务：进程崩了不会被自动拉起，重启也不会自启"
fi

# ---- 5. 启动 ----
if [ "$WITH_SYSTEMD" = 1 ]; then
  if [ "$(id -u)" != 0 ]; then
    echo "[install] --systemd 需要 root；跳过，改为前台方式启动" >&2
  else
    CUR="$(id -un)"
    sed "s#__KB_HOME__#$HERE#g" deploy/kb.service > /etc/systemd/system/kb-stack.service
    sed "s#__KB_HOME__#$HERE#g; s#__KB_USER__#$CUR#g" deploy/kb-channel.service \
        > /etc/systemd/system/kb-channel.service
    systemctl daemon-reload
    systemctl enable --now kb-stack
    echo "[install] systemd 服务 kb-stack 已启动（通道 kb-channel 需配好 IM 凭据再启用）"
    START=0
  fi
fi

if [ "$START" = 1 ]; then
  bash run_app.sh
fi

set +e
for _ in $(seq 1 120); do
  if curl -fsS --max-time 3 --noproxy '*' "http://127.0.0.1:${RAG_PORT:-8765}/health" >/dev/null 2>&1; then
    echo "[install] 健康检查通过：http://127.0.0.1:${RAG_PORT:-8765}/agent"
    echo "[install] 诊断： ./venv/bin/python tools/diag.py"
    exit 0
  fi
  sleep 1
done
echo "[install] 健康检查超时，查看 logs/app.log；或跑 ./deploy/install.sh --check" >&2
exit 1
