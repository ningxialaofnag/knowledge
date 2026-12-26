#!/bin/bash
# mac/install.sh — 知识中枢 macOS 版安装器
#
# 设计前提（用户 2026-12-13 明确要求）：
#   我们的发行包**只装自己的代码**，不捆绑 Python、不捆绑依赖、不捆绑模型。
#   凡是第三方的东西，安装时现下现装，并且要给得出链接、说得清失败原因。
#
# 为什么不用 uv / Homebrew 装 Python：
#   实测 2026-12-13 本机，`uv python install` 走 GitHub releases 拉
#   python-build-standalone 是 **60 秒 0 字节**（curl 超时），而南大镜像同一份
#   文件 22.9MB / 2.7 秒。所以这里直接下 python-build-standalone 官方构建的
#   镜像副本，解压即用 —— 不需要 root、不污染系统、不依赖 Homebrew。
#
# 三个第三方来源（每个都实测过，见 mac/安装说明.md）：
#   1. Python 3.12 运行时  南大镜像 python-build-standalone   22.9MB
#   2. Python 依赖（全部）  清华 PyPI                         约 235MB
#   3. 向量模型 ONNX       魔搭 ModelScope Xenova 导出        90.5MB + 0.4MB
#
# 幂等：每一步先检查是否已完成，已完成就跳过；可反复运行，也可只跑某一步。
#
# 用法：
#   ./mac/install.sh                一键全装（缺什么装什么）
#   ./mac/install.sh --step python  只装 Python 运行时
#   ./mac/install.sh --step deps    只装依赖
#   ./mac/install.sh --step model   只下模型
#   ./mac/install.sh --check        只体检，不安装
#   ./mac/install.sh --check --json 体检并输出 JSON（给应用内「运行环境」页用）
#   ./mac/install.sh --yes          不问问题，全部按推荐走（自动化用）
#
# 退出码：0 全部就绪 / 1 有步骤失败 / 2 参数错误

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 2

# ---------- 目录约定 ----------
# 开发期（仓库里直接跑）：运行时放仓库内，模型放 models/，依赖 venv/ —— 和现有环境一致。
# 正式安装（.app 里跑）：KB_RUNTIME_DIR 由启动器指到
#   ~/Library/Application Support/知识中枢/runtime，写不到 /Applications 里去。
# 三者的解析顺序必须和 mac/env.mac.sh 完全一致，否则会出现"命令行说有、界面说没有"：
# 2026-12-13 实测——安装器被应用进程调起时（环境里已有 KB_RUNTIME_DIR），若只认
# KB_RUNTIME_DIR/venv，就会看不到开发机 $ROOT/venv 里那套装好的环境。
#
# 2026-12-13 第二次实测修了一个真 bug：原来的兜底是「都没有 → $ROOT/venv」，
# 于是全新安装（代码目录里本来就没有 venv）把 venv 和模型装进了**代码目录**，
# 而安装报告的头两行写着「运行时目录 …/runtime」——界面在说假话。
# 现在：已有的优先（runtime 先、代码目录后），都不存在就一律建在 runtime 下。
# 开发机不受影响：仓库里本来就有 venv/ 和 models/，走「已有的」两枝。
RUNTIME="${KB_RUNTIME_DIR:-$ROOT/runtime}"
AGENT_VENV="${KB_AGENT_VENV:-$RUNTIME/agent-venv}"
AGENT_ROOT="$ROOT/kb-next"
AGENT_REQ="$ROOT/deploy/requirements-agent.txt"

if [ -n "${KB_VENV_DIR:-}" ]; then
  VENV="$KB_VENV_DIR"
elif [ -x "$RUNTIME/venv/bin/python" ]; then
  VENV="$RUNTIME/venv"
elif [ -x "$ROOT/venv/bin/python" ]; then
  VENV="$ROOT/venv"          # 开发仓库，或旧版安装器留下的位置
else
  VENV="$RUNTIME/venv"       # 全新安装：建在 runtime 下
fi

# 模型目录：同理，哪个已经装着就用哪个；都没有就建在 runtime 下
if [ -n "${KB_MODELS_DIR:-}" ]; then
  MODEL_ROOT="$KB_MODELS_DIR"
elif [ -d "$RUNTIME/models/onnx" ]; then
  MODEL_ROOT="$RUNTIME/models"
elif [ -d "$ROOT/models/onnx" ]; then
  MODEL_ROOT="$ROOT/models"
else
  MODEL_ROOT="$RUNTIME/models"
fi
CACHE="$RUNTIME/cache"
PYDIR="$RUNTIME/python"
osdir="$MODEL_ROOT/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master"
ONNX="$MODEL_ROOT/onnx/bge-small-zh-v1.5.onnx"
mkdir -p "$RUNTIME" "$CACHE" "$MODEL_ROOT" 2>/dev/null

# ---------- 第三方来源（改这里就能换源）----------
PY_VER="3.12.16"
PY_REL="20261211"
PY_MIRROR="https://mirror.nju.edu.cn/github-release/astral-sh/python-build-standalone/$PY_REL"
PY_FALLBACK="https://github.com/astral-sh/python-build-standalone/releases/download/$PY_REL"

MS_BASE="https://modelscope.cn/api/v1/models/Xenova/bge-small-zh-v1.5/repo?Revision=master&FilePath="
# 校验值来自实测下载：本机算出的 onnx 与历史 models/onnx/ 里那份**向量逐位相同**
# （6 条样本余弦 1.0000000000，检索排序一致），所以可以放心换成公开来源。
SHA_ONNX="69a0b846f4f116b5e6aabf9546ea6754d02264f3211a13a1bd69b31b8040749a"
SHA_TOKENIZER="48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"
ONNX_SIZE_MB=91

PYPI_MIRRORS=(
  "https://pypi.tuna.tsinghua.edu.cn/simple"
  "https://mirrors.aliyun.com/pypi/simple"
  "https://pypi.org/simple"
)

# ---------- 输出 ----------
if [ -t 1 ]; then
  B=$'\033[1m'; DIM=$'\033[2m'; R=$'\033[31m'; G=$'\033[32m'; Y=$'\033[33m'; N=$'\033[0m'
else
  B=''; DIM=''; R=''; G=''; Y=''; N=''
fi
say()  { printf '%s\n' "$*"; }
head1() { printf '\n%s%s%s\n' "$B" "$*" "$N"; }
ok()   { printf '  %s✓%s %s\n' "$G" "$N" "$*"; }
skip() { printf '  %s·%s %s\n' "$DIM" "$N" "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$*"; }
bad()  { printf '  %s✗%s %s\n' "$R" "$N" "$*"; }
die()  { printf '\n%s安装中断：%s%s\n' "$R" "$*" "$N" >&2; exit 1; }

# 进度条开关：终端里自动开；被 .app 调起时 stderr 是管道，curl 会静默 ——
# 那样用户面对 235MB 的依赖安装只会看到一片不动，以为卡死了。
# 安装器会带 KB_FORCE_PROGRESS=1，强制出进度。
tty_progress() {
  if [ -t 2 ] || [ "${KB_FORCE_PROGRESS:-0}" = "1" ]; then printf -- '--progress-bar'
  else printf -- '-sS'; fi
}
PROG="$(tty_progress)"

# 同一个 curl，但在非强制进度时把进度噪声丢掉（保持 --check 的输出干净）
curl_q() { if [ "${KB_FORCE_PROGRESS:-0}" = "1" ]; then curl "$@"; else curl "$@" 2>/dev/null; fi; }

ASSUME_YES=0
ONLY_STEP=""
MODE="install"

while [ $# -gt 0 ]; do
  case "$1" in
    --yes|-y) ASSUME_YES=1 ;;
    --step) shift; ONLY_STEP="${1:-}" ;;
    --check) MODE="check" ;;
    --json) MODE="json" ;;
    -h|--help) sed -n '2,40p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "不认识的参数：$1（用 --help 看用法）" ;;
  esac
  shift
done

confirm() {  # $1=问题
  [ "$ASSUME_YES" = "1" ] && return 0
  printf '%s [Y/n] ' "$1"
  read -r a
  case "${a:-y}" in y|Y|yes|"") return 0 ;; *) return 1 ;; esac
}

# ---------- 环境探测 ----------
ARCH="$(uname -m)"
case "$ARCH" in
  # 注意：uname 给的是 arm64，而 python-build-standalone 的文件名用的是 aarch64。
  # 这里写错一个字母就是 404，而且 curl -f 会立刻失败、看起来像"下不动"。
  arm64)  PY_ARCH="aarch64"; PY_SHA="d23c2f686408b109ed02e3ad3aa23cbd7dcc2da2cc98b52a7992f1b368a74d97"; PY_SIZE=22866976 ;;
  x86_64) PY_ARCH="x86_64";  PY_SHA="d642d077d284f2cb95c9ddef23f186257f3383ea6a8d249c54cb4129f6f0a88e"; PY_SIZE=22387998 ;;
  *) die "不支持的 CPU 架构：${ARCH}（本安装器只处理 Apple 芯片 arm64 与 Intel x86_64）" ;;
esac
PY_PKG="cpython-$PY_VER+$PY_REL-$PY_ARCH-apple-darwin-install_only.tar.gz"
PY_URL_MAIN="$PY_MIRROR/$(printf '%s' "$PY_PKG" | sed 's/+/%2B/')"
PY_URL_ALT="$PY_FALLBACK/$PY_PKG"

MACOS_VER="$(sw_vers -productVersion 2>/dev/null)"
MACOS_MAJOR="${MACOS_VER%%.*}"

free_mb() { df -k "$1" 2>/dev/null | awk 'NR==2{printf "%d", $4/1024}'; }

net_ok() {  # $1=url  —— 只判可达，不下全文
  curl -fsS -o /dev/null --max-time 12 -r 0-1023 "$1" 2>/dev/null
}

sha_of() { shasum -a 256 "$1" 2>/dev/null | awk '{print $1}'; }

have_python() { [ -x "$PYDIR/bin/python3" ] && "$PYDIR/bin/python3" -c 'import sys;sys.exit(0 if sys.version_info[:2]>=(3,12) else 1)' 2>/dev/null; }
have_venv()   { [ -x "$VENV/bin/python" ]; }
have_agent_venv() { [ -x "$AGENT_VENV/bin/python" ]; }
have_old_deps() { have_venv && "$VENV/bin/python" - "$@" <<'PY' >/dev/null 2>&1
import importlib, sys
mods = ["flask","flask_cors","lancedb","pyarrow","numpy","scipy","pandas","onnxruntime",
        "tokenizers","jieba","rank_bm25","requests","psutil","fitz","Vision",
        "docx","openpyxl","pptx","mammoth","qrcode","olefile","xlrd","markdown",
        "pdfplumber","pypdf","reportlab","PIL"]
missing = []
for m in mods:
    try: importlib.import_module(m)
    except Exception: missing.append(m)
sys.exit(0 if not missing else 1)
PY
}
have_agent_deps() {
  have_agent_venv && PYTHONPATH="$AGENT_ROOT/src:$AGENT_ROOT/sdk/src${PYTHONPATH:+:$PYTHONPATH}" \
    "$AGENT_VENV/bin/python" - <<'PY' >/dev/null 2>&1
import importlib, sys
mods = ["pydantic","sqlalchemy","aiohttp","quart","hypercorn","lancedb","pyarrow",
        "numpy","pandas","onnxruntime","tokenizers","openai","litellm",
        "markdown","PIL","langbot_plugin","langbot",
        "bs4","nacl","lark_oapi","dingtalk_stream","discord","nio","linebot","Crypto",
        "telegram","slack_sdk","Vision","Quartz"]
missing = []
for m in mods:
    try: importlib.import_module(m)
    except Exception: missing.append(m)
sys.exit(0 if not missing else 1)
PY
}
have_deps() { have_old_deps && have_agent_deps; }
missing_old_deps() { have_venv && "$VENV/bin/python" - <<'PY' 2>/dev/null
import importlib, importlib.util
mods = ["flask","flask_cors","lancedb","pyarrow","numpy","scipy","pandas","onnxruntime",
        "tokenizers","jieba","rank_bm25","requests","psutil","fitz","Vision",
        "docx","openpyxl","pptx","mammoth","qrcode","olefile","xlrd","markdown",
        "pdfplumber","pypdf","reportlab","PIL"]
print(",".join(m for m in mods if not importlib.util.find_spec(m)))
PY
}
missing_agent_deps() {
  have_agent_venv && PYTHONPATH="$AGENT_ROOT/src:$AGENT_ROOT/sdk/src${PYTHONPATH:+:$PYTHONPATH}" \
    "$AGENT_VENV/bin/python" - <<'PY' 2>/dev/null
import importlib.util
mods = ["pydantic","sqlalchemy","aiohttp","quart","hypercorn","lancedb","pyarrow",
        "numpy","pandas","onnxruntime","tokenizers","openai","litellm",
        "markdown","PIL","langbot_plugin","langbot",
        "bs4","nacl","lark_oapi","dingtalk_stream","discord","nio","linebot","Crypto",
        "telegram","slack_sdk","Vision","Quartz"]
print(",".join("智能体:" + m for m in mods if not importlib.util.find_spec(m)))
PY
}
missing_deps() {
  local old agent
  old="$(missing_old_deps)"
  agent="$(missing_agent_deps)"
  if [ -z "$old" ] && [ -z "$agent" ] && ! have_agent_deps; then
    [ -n "$agent" ] || agent="智能体:运行环境"
  fi
  [ -n "$old" ] && [ -n "$agent" ] && { echo "${old},${agent}"; return; }
  [ -n "$old" ] && echo "$old" && return
  [ -n "$agent" ] && echo "$agent"
}
have_model() { [ -f "$ONNX" ] && [ -f "$osdir/tokenizer.json" ]; }

version_of() { "$VENV/bin/python" -V 2>&1 | awk '{print $2}'; }
agent_version_of() { "$AGENT_VENV/bin/python" -V 2>&1 | awk '{print $2}'; }

# =====================================================================
# 步骤 0：体检
# =====================================================================
step_pretty() {
  head1 "第 0 步 · 环境体检"
  say "  系统      macOS ${MACOS_VER}（${ARCH}）"
  say "  安装位置  $ROOT"
  say "  运行时    $RUNTIME"
  if [ "$MACOS_MAJOR" -lt 11 ] 2>/dev/null; then
    die "macOS $MACOS_VER 太旧。依赖的 wheel 要求 macOS 11 以上，请先升级系统。"
  fi
  ok "系统版本可用"
  local fm; fm="$(free_mb "$RUNTIME")"
  say "  可用空间  ${fm}MB（首次安装建议至少 3000MB）"
  if [ "${fm:-0}" -lt 3000 ]; then
    warn "空间可能不够。装完约占用：Python 90MB + 旧站依赖 865MB + 新智能体依赖约 1.4GB + 模型 91MB"
    confirm "仍然继续吗？" || die "空间不足，已取消"
  else
    ok "磁盘空间充足"
  fi
}

# =====================================================================
# 步骤 1：Python 3.12 运行时（22.9MB）
# =====================================================================
step_python() {
  head1 "第 1 步 · Python 3.12 运行时（约 23MB）"
  if have_python; then
    ok "已就绪：$PYDIR/bin/python3 → $("$PYDIR/bin/python3" -V 2>&1)"
    return 0
  fi
  if have_venv && "$VENV/bin/python" -c 'import sys;sys.exit(0 if sys.version_info[:2]>=(3,12) else 1)' 2>/dev/null; then
    ok "已有可用虚拟环境（Python $(version_of)），不需要再下独立运行时"
    return 0
  fi
  say "  系统自带的是 $(/usr/bin/python3 -V 2>&1 | awk '{print $2}')，版本太低，装不了本项目依赖。"
  say "  这里下载一个独立的 Python ${PY_VER}，只给知识中枢用，不动系统 Python。"
  say "  ${DIM}来源：python-build-standalone 官方构建 · 南大镜像加速${N}"

  local tgz="$CACHE/$PY_PKG" url=""
  if [ -f "$tgz" ] && [ "$(sha_of "$tgz")" = "$PY_SHA" ]; then
    ok "安装包已在缓存里，校验通过"
  else
    rm -f "$tgz"
    for url in "$PY_URL_MAIN" "$PY_URL_ALT"; do
      say "  下载：$url"
      if curl_q -fL $PROG --max-time 600 --retry 2 --retry-delay 2 -o "$tgz" "$url"; then
        [ "$(sha_of "$tgz")" = "$PY_SHA" ] && break
        bad "校验值不对，换下一个源"
        rm -f "$tgz"
      else
        bad "下不动，换下一个源"
      fi
    done
    [ -f "$tgz" ] || die "Python 运行时下载失败。
     手工办法：浏览器打开下面地址下载后，把文件放到 $CACHE/ 再重跑本安装器
       $PY_URL_MAIN
     或者直接安装官方 Python 3.12：https://www.python.org/downloads/macos/"
    ok "下载完成，校验通过（$(sha_of "$tgz" | cut -c1-16)…）"
  fi

  say "  解压到 $PYDIR"
  rm -rf "$PYDIR.tmp" && mkdir -p "$PYDIR.tmp"
  tar xzf "$tgz" -C "$PYDIR.tmp" 2>/dev/null || die "解压失败，安装包可能损坏：${tgz}（删掉它重跑）"
  rm -rf "$PYDIR" && mv "$PYDIR.tmp/python" "$PYDIR" && rmdir "$PYDIR.tmp" 2>/dev/null
  have_python || die "解压后找不到可用的 python3：$PYDIR/bin/python3"
  ok "Python 运行时就绪 → $("$PYDIR/bin/python3" -V 2>&1)"
  rm -f "$tgz"
}

# =====================================================================
# 步骤 2：建虚拟环境
# =====================================================================
step_venv() {
  head1 "第 2 步 · 虚拟环境（旧站 + 新智能体）"
  if have_venv && have_agent_venv; then
    ok "已存在：${VENV} + ${AGENT_VENV}（Python $(version_of)）"
    return 0
  fi
  local pysrc=""
  if have_python; then
    pysrc="$PYDIR/bin/python3"
  elif have_venv && "$VENV/bin/python" -c 'import sys;sys.exit(0 if sys.version_info[:2]>=(3,12) else 1)' 2>/dev/null; then
    pysrc="$VENV/bin/python"
  elif have_agent_venv && "$AGENT_VENV/bin/python" -c 'import sys;sys.exit(0 if sys.version_info[:2]>=(3,12) else 1)' 2>/dev/null; then
    pysrc="$AGENT_VENV/bin/python"
  else
    die "还没装 Python 3.12 运行时，先跑：./mac/install.sh --step python"
  fi
  if ! have_venv; then
    rm -rf "$VENV"
    "$pysrc" -m venv "$VENV" 2>/dev/null || die "创建旧站虚拟环境失败：$VENV"
  fi
  if ! have_agent_venv; then
    rm -rf "$AGENT_VENV"
    "$pysrc" -m venv "$AGENT_VENV" 2>/dev/null || die "创建新智能体虚拟环境失败：$AGENT_VENV"
  fi
  have_venv && have_agent_venv || die "虚拟环境创建后不可用：$VENV / $AGENT_VENV"
  ok "已创建 $VENV + $AGENT_VENV"
}

# =====================================================================
# 步骤 3：全部依赖（约 235MB 下载 / 865MB 落地）
# =====================================================================
step_deps() {
  head1 "第 3 步 · Python 依赖（旧站 + 新智能体）"
  local req="$ROOT/deploy/requirements-mac.txt"
  [ -f "$req" ] || die "缺依赖清单：$req"
  [ -f "$AGENT_REQ" ] || die "缺新智能体依赖清单：$AGENT_REQ"

  if have_deps; then
    ok "依赖都已装好"
    return 0
  fi
  have_venv || die "虚拟环境不存在，先跑：./mac/install.sh --step venv"
  have_agent_venv || die "新智能体虚拟环境不存在，先跑：./mac/install.sh --step venv"
  local miss; miss="$(missing_deps)"
  [ -n "$miss" ] && say "  缺：$miss"

  export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_INPUT=1 PIP_ROOT_USER_ACTION=ignore
  mkdir -p "$CACHE"
  pip_one() {
    local v="$1" rf="$2" label="$3"
    local m rc=1 st=1 plog="$CACHE/pip-${label}.log"
    for m in "${PYPI_MIRRORS[@]}"; do
      say "  用源：$m"
      # 原来写的是 `pip ... 2>&1 | tail -n 20`：管道退出码取的是 tail 的，永远是 0，
      # 于是「第一个源失败就换下一个」这条逻辑从来没生效过，失败还被当成成功。
      # 现在用 tee 保留完整日志，退出码取 PIPESTATUS[0]（pip 自己那个）。
      : > "$plog"
      "$v/bin/python" -m pip install --progress-bar on \
          --timeout 60 --retries 3 -i "$m" -r "$rf" 2>&1 | tee "$plog"
      st=${PIPESTATUS[0]}
      if [ "$st" = "0" ]; then rc=0; break; fi
      bad "这个源不行（pip 退出码 ${st}），换下一个。最后 5 行："
      tail -n 5 "$plog" 2>/dev/null | sed 's/^/     /'
    done
    return "$rc"
  }
  if ! have_old_deps; then
    say "  安装旧站运行依赖（下载约 235MB，装完约 865MB）"
    pip_one "$VENV" "$req" "old" || die "旧站依赖安装失败。可手工执行排查：
     $VENV/bin/python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r $req
     常见原因：网络代理（本机 shell 里的 HTTP_PROXY 会干扰）、磁盘满、Python 版本不是 3.12"
  fi
  if ! have_agent_deps; then
    say "  安装新智能体运行依赖（含 LangBot/本地 Agent）"
    pip_one "$AGENT_VENV" "$AGENT_REQ" "agent" || die "新智能体依赖安装失败。可手工执行排查：
     $AGENT_VENV/bin/python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r $AGENT_REQ
     常见原因：网络代理、磁盘满、Python 版本不是 3.12"
  fi
  have_deps || die "装完了但仍有包导入失败，请把上面的报错发给维护者"
  ok "依赖全部可导入"
}

# =====================================================================
# 步骤 4：向量模型（91MB）
# =====================================================================
dl_ms() {  # $1=仓库内路径 $2=落地文件
  local url="$MS_BASE$(printf '%s' "$1" | sed 's|/|%2F|g')"
  # 91MB 的模型如果静默下载，界面会一动不动 20 秒以上，用户会以为卡死 → 用 curl_q 保留进度
  curl_q -fL $PROG --max-time 900 --retry 3 --retry-delay 2 -o "$2.part" "$url" \
    && mv "$2.part" "$2"
}

step_model() {
  head1 "第 4 步 · 向量模型（约 $ONNX_SIZE_MB MB）"
  if have_model; then
    ok "已就绪：$ONNX"
    return 0
  fi
  say "  模型决定「能不能按意思搜」——没有它只能按关键词搜。"
  say "  ${DIM}来源：魔搭 ModelScope / Xenova/bge-small-zh-v1.5（ONNX 公开导出）${N}"
  mkdir -p "$osdir" "$(dirname "$ONNX")"

  say "  下载 ONNX 权重（$ONNX_SIZE_MB MB）"
  rm -f "$ONNX"
  if ! dl_ms "onnx/model.onnx" "$ONNX"; then
    die "模型下载失败。手工办法：浏览器打开
       https://modelscope.cn/models/Xenova/bge-small-zh-v1.5/files
     下载 onnx/model.onnx，重命名为 bge-small-zh-v1.5.onnx，放到：
       $ONNX"
  fi
  local got; got="$(sha_of "$ONNX")"
  if [ "$got" != "$SHA_ONNX" ]; then
    bad "校验值不一致：$got"
    die "模型文件不完整或被替换，已中止。删掉后重跑：rm -f $ONNX"
  fi
  ok "ONNX 权重校验通过"

  say "  下载分词器文件"
  dl_ms "tokenizer.json" "$osdir/tokenizer.json" || die "tokenizer.json 下载失败"
  local tgot; tgot="$(sha_of "$osdir/tokenizer.json")"
  [ "$tgot" = "$SHA_TOKENIZER" ] || die "tokenizer.json 校验失败（${tgot}）。删掉重跑。"
  # 这两个是可选的补充配置：缺了也能跑，只影响最大长度（回退 512）与特殊 token
  dl_ms "tokenizer_config.json" "$osdir/tokenizer_config.json" || warn "tokenizer_config.json 没下来，用默认长度 512"
  dl_ms "config.json" "$osdir/config.json" || true
  ok "分词器就绪"
}

# =====================================================================
# 步骤 5：自检（装完必须真跑一次编码，不能只看"装上了"）
# =====================================================================
step_verify() {
  head1 "第 5 步 · 自检"
  have_venv || die "虚拟环境不存在"
  "$VENV/bin/python" - "$ROOT" "$ONNX" "$osdir" <<'PY'
import sys, os, json
root, onnx, osdir = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, root)
fail = []
# 1) 依赖能不能导入
for m in ["flask","flask_cors","lancedb","pyarrow","numpy","pandas","onnxruntime",
          "tokenizers","jieba","rank_bm25","requests","psutil","fitz","Vision",
          "docx","openpyxl","pptx","mammoth","qrcode","olefile","xlrd","markdown",
          "pdfplumber","pypdf","reportlab","PIL"]:
    try: __import__(m)
    except Exception as e: fail.append(f"导入 {m} 失败: {e}")
# 2) 编码器能不能真跑，输出是不是 512 维、归一化后范数≈1
try:
    os.environ["RAG_ONNX_MODEL"] = onnx
    os.environ["RAG_MODEL_PATH"] = osdir
    import embed_onnx
    enc = embed_onnx.make_encoder(osdir, onnx, threads=4)
    if enc is None: fail.append("make_encoder 返回 None（模型或 tokenizer 没找到）")
    else:
        v = enc.encode(["知识中枢自检：这一段用来确认向量模型能正常工作", "second check sentence"])
        import numpy as np
        n = np.linalg.norm(v, axis=1)
        if v.shape[1] != 512: fail.append(f"向量维度 {v.shape[1]}，应为 512")
        if not (0.99 <= float(n.min()) and float(n.max()) <= 1.01): fail.append(f"范数异常 {n}")
        # 语义能力抽查：同义句应比无关句更近
        w = enc.encode(["今天天气不错", "今日天气很好", "数据库索引优化"])
        import numpy as np
        same = float(w[0] @ w[1]); diff = float(w[0] @ w[2])
        if not same > diff: fail.append(f"语义检索不正常（近义 {same:.3f} 未高于无关 {diff:.3f}）")
        print(f"  语义抽查：近义={same:.4f} 无关={diff:.4f}  →  {'正常' if same>diff else '异常'}")
except Exception as e:
    fail.append(f"编码器自检异常: {e}")
if fail:
    for f in fail: print("  ✗ " + f)
    sys.exit(1)
print("  ✓ 依赖、模型、编码器全部可用")
PY
  [ $? -eq 0 ] || die "自检没过 —— 先别启动服务，把上面的报错发给维护者。"
  have_agent_venv || die "新智能体虚拟环境不存在"
  PYTHONPATH="$AGENT_ROOT/src:$AGENT_ROOT/sdk/src" "$AGENT_VENV/bin/python" - <<'PY'
import sys
fail = []
for m in ["langbot", "langbot_plugin", "quart", "hypercorn", "sqlalchemy", "pydantic", "lancedb"]:
    try:
        __import__(m)
    except Exception as e:
        fail.append(f"导入 {m} 失败: {e}")
if fail:
    for f in fail:
        print("  ✗ " + f)
    sys.exit(1)
from langbot.pkg.product.version import PRODUCT_VERSION
print(f"  ✓ 新智能体运行依赖可导入（{PRODUCT_VERSION}）")
PY
  [ $? -eq 0 ] || die "新智能体自检没过 —— 先别启动服务，把上面的报错发给维护者。"
  ok "自检通过（旧站 + 新智能体）"
}

# =====================================================================
# 体检（不安装）
# =====================================================================
report_text() {
  head1 "知识中枢 · 运行环境体检"
  say "  安装位置  $ROOT"
  say "  运行时目录 $RUNTIME"
  say "  系统      macOS ${MACOS_VER}（${ARCH}）"
  echo
  if have_python; then ok "Python 运行时  $("$PYDIR/bin/python3" -V 2>&1)（独立安装）"
  elif have_venv; then ok "Python 运行时  $(version_of)（用现成 venv：${VENV}）"
  else bad "Python 运行时  未安装（约 23MB）"; fi
  if have_venv;   then ok "旧站虚拟环境  $VENV"; else bad "旧站虚拟环境  未创建"; fi
  if have_agent_venv; then ok "新智能体虚拟环境 $AGENT_VENV"; else bad "新智能体虚拟环境 未创建"; fi
  if have_deps;   then ok "Python 依赖   全部可用"; else
    if have_venv && have_agent_venv; then
      local miss; miss="$(missing_deps)"
      bad "Python 依赖   缺：${miss:-（未知）}"
    else
      bad "Python 依赖   未安装（旧站 + 新智能体）"
    fi
  fi
  if have_model;  then ok "向量模型      $ONNX"; else bad "向量模型      未下载（约 $ONNX_SIZE_MB MB）"; fi
  echo
  if env_ready; then
    printf '  %s可以启动：./mac/kbctl start%s\n' "$G" "$N"
  else
    printf '  %s还没装完，执行一键安装：./mac/install.sh --yes%s\n' "$Y" "$N"
  fi
}

env_ready() { have_venv && have_agent_venv && have_deps && have_model; }

report_json() {
  local pv="null" vtrue=false dtrue=false mtrue=false pyok=false
  have_python && pyok=true
  have_python && pv="\"$("$PYDIR/bin/python3" -V 2>&1 | awk '{print $2}')\""
  have_venv && have_agent_venv && vtrue=true
  have_deps && dtrue=true
  have_model && mtrue=true
  local miss="[]"
  if ! have_deps; then
    local m; m="$(missing_deps)"
    [ -n "$m" ] && miss="[\"$(printf '%s' "$m" | sed 's/,/","/g')\"]"
  fi
  cat <<EOF
{"arch":"$ARCH","macos":"$MACOS_VER","root":"$ROOT","runtime":"$RUNTIME",
 "python":{"ok":$pyok,"version":$pv,"path":"$PYDIR/bin/python3","size":23},
 "venv":{"ok":$vtrue,"path":"$VENV","agent_path":"$AGENT_VENV"},
 "deps":{"ok":$dtrue,"missing":$miss,"size":1400},
 "model":{"ok":$mtrue,"path":"$ONNX","size":$ONNX_SIZE_MB},
 "ready":$(env_ready && echo true || echo false),
 "links":{"python":"$PY_URL_MAIN","pypi":"${PYPI_MIRRORS[0]}","model":"https://modelscope.cn/models/Xenova/bge-small-zh-v1.5/files"}}
EOF
}

# =====================================================================
# 主流程
# =====================================================================
case "$MODE" in
  json) report_json; exit 0 ;;
  check) report_text; env_ready && exit 0 || exit 1 ;;
esac

if [ -n "$ONLY_STEP" ]; then
  case "$ONLY_STEP" in
    python) step_python ;;
    venv)   step_venv ;;
    deps)   step_deps ;;
    model)  step_model ;;
    verify) step_verify ;;
    *) die "不认识的步骤：${ONLY_STEP}（可选 python / venv / deps / model / verify）" ;;
  esac
  head1 "完成"
  report_text
  exit 0
fi

# 一键：从头到尾，缺什么装什么
head1 "知识中枢 · macOS 安装"
say "  只装第三方运行环境；我们的程序代码不在这里，它就在当前目录。"
say "  首次安装要下载约 350MB（Python 23MB + 依赖 235MB + 模型 91MB）。"
if ! env_ready; then
  confirm "现在开始吗？" || { say "已取消。需要时再运行：./mac/install.sh"; exit 0; }
fi

step_pretty
step_python
step_venv
step_deps
step_model
step_verify

head1 "装好了"
say "  下一步：./mac/kbctl start     然后浏览器打开 http://127.0.0.1:8765/"
say "  也可以双击项目根目录下的「启动知识中枢.command」"
