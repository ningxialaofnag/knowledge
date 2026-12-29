#!/bin/bash
# env.sh — 知识中枢的【唯一配置源】
# 所有守护/启动脚本都必须 source 这个文件，禁止在别处硬编码参数。
# 改参数只改这里，然后 ./kb restart 生效。
#
# 历史教训：DPI 在程序里写 200、守护里写 120；paddle 缓存目录两处不一致，
# 导致 344 份文件被引擎半初始化拖死。归根到底是"没有单一配置源"。
#
# 2026-12-05（T4.1 预演）：.env 与这里的端口以前各说各的 —— install.sh --port 8080
# 把 8080 写进 .env 并导出给子进程，服务确实是 8080；但 cron 里的 start.sh /
# health_guard.sh 不读 .env，重启后按 8765 去探活、按 8766 去拉起 API，
# 表现为「重启后网页打不开、守护每 2 分钟重启一次永远好不了」。
# 现在：.env 在这里统一读入并导出，其余脚本一律 source env.sh、只认这些变量。

# 自己在哪里：bash 下用 BASH_SOURCE；被 cron 用 /bin/sh(dash) 调用时退化为 PWD
# （调用方都会先 cd 进安装目录，cron 那行就是这么写的）。
# 不用 ${BASH_SOURCE[0]}：dash 会把它当 ${BASH_SOURCE}+"[0]" 展开，得到错目录。
case "${BASH_SOURCE:-}" in
  "") KB_ROOT="$(cd "${KB_ROOT:-$PWD}" && pwd)" ;;
  *)  KB_ROOT="$(cd "$(dirname "$BASH_SOURCE")" && pwd)" ;;
esac
export KB_ROOT

# ---------- 站点配置（.env，deploy/install.sh 生成）----------
# .env 里的键都是 KEY=VALUE 形式；用 set -a 读入才能传给 python 子进程
# （config.py 只读环境变量，自己不解析 .env）。
if [ -f "$KB_ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$KB_ROOT/.env" 2>/dev/null || true
  set +a
fi

# ---------- 应用中心版：配置在 $ACTIVE/etc/kb-agent.env ----------
# 代码在 target/、数据在 var/、配置在 etc/（run.sh 才读它）。可是用户直接敲
# ./kb_backup.sh 时没人替他读，于是数据目录又退回 target/data —— 应用中心版
# 「备份出来是空的」正是这么来的。这里补上：有这个文件就读，后读的覆盖先读的。
KB_ENV_CAND="${KB_ENV_FILE:-}"
[ -n "$KB_ENV_CAND" ] || KB_ENV_CAND="$(dirname "$KB_ROOT")/etc/kb-agent.env"
[ -n "$KB_ENV_CAND" ] || { [ -n "${TRIM_PKGETC:-}" ] && KB_ENV_CAND="${TRIM_PKGETC}/kb-agent.env"; }
if [ -f "$KB_ENV_CAND" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$KB_ENV_CAND" 2>/dev/null || true
  set +a
  export KB_ENV_FILE="$KB_ENV_CAND"
fi

# ---------- 服务端口（默认值与 config.py 保持一致）----------
export RAG_HOST="${RAG_HOST:-0.0.0.0}"
export RAG_PORT="${RAG_PORT:-8765}"                     # 网页端 app.py
export RAG_API_PORT="${RAG_API_PORT:-8766}"             # 检索 API api_server.py
export RAG_CHANNEL_HEALTH_PORT="${RAG_CHANNEL_HEALTH_PORT:-8767}"  # 通道健康口
export KB_WEB_URL="${KB_WEB_URL:-http://127.0.0.1:${RAG_PORT}/health}"
export KB_API_URL="${KB_API_URL:-http://127.0.0.1:${RAG_API_PORT}}"

# ---------- 并发与限时 ----------
export KB_SHARDS="${KB_SHARDS:-1}"          # 分片数：单进程（原因见下）
# 为什么从 2 改回 1（2026-12-06 晚，推翻当天早些时候的 Q-52 决定）：
#   两分片并跑确实让入库翻倍，但代价是**整机长期 99% CPU、load 18~23、网页卡死**。
#   实测证据：单个分片进程 36 线程里有 8 个在 R 状态抢 3 个核，
#   nonvoluntary_ctxt_switches 累计 1.27 亿次 —— 线程数远超绑定核数，纯属互相踩踏。
#   而且每多一个分片就多一份 PaddleOCR + BGE + LanceDB 常驻内存（实测 3.4GB/分片），
#   在 4~8GB 的小机器（Mac mini）上直接不可行。
#   现在改成：单进程 + 4 核 + CPU 水位闸（KB_CPU_WATERMARK），慢一点但机器不卡。
export OCR_THREADS="${OCR_THREADS:-3}"      # 每分片 OCR 线程
export KB_RUN_MINUTES="${KB_RUN_MINUTES:-540}"  # 单次运行时长（到点自己退，cron 接力）
# 整机 CPU 水位：超过就让出 CPU（温度闸管「会不会烧」，这道闸管「会不会卡」）。
# 65% ≈ 8 核里用 5 核多一点，留足余量给网页/SSH/DSH；0 = 不限速。
export KB_CPU_WATERMARK="${KB_CPU_WATERMARK:-65}"

# ---------- OCR ----------
export RAG_OCR_DPI="${RAG_OCR_DPI:-120}"       # 渲染分辨率：120 与 150 字数几乎一致
export RAG_OCR_TIMEOUT="${RAG_OCR_TIMEOUT:-1800}"  # 单文件总超时，300s 会截断 5 页以上文件
export RAG_OCR_MAX_PAGES="${RAG_OCR_MAX_PAGES:-10}"  # 单文件最多识别页数
export RAG_USE_MINERU="${RAG_USE_MINERU:-0}"   # MinerU 走 CLI，常驻服务默认不用（白烧 1 核）

# ---------- 嵌入推理设备（iGPU / CPU）----------
# 实测 2026-12-07（i3-N305 UHD / bge-small-zh / 1×128token）：
#   CPU 2 线程 56~64ms，iGPU(OpenVINO) 19~21ms —— 约 3 倍，且不占 CPU。
# 前提：onnxruntime-openvino 放在独立目录（不污染 venv）+ 服务账号在 render 组。
# 切回 cpu 只改这一个变量：注意**所有**编码方（入库/查询/mnemon）必须同一设备，
# GPU 与 CPU 浮点累加顺序不同，半边一半会让向量口径不一致。
# 默认 CPU：常驻服务（app/api/mnemon）每次查询都要编码，而 GPU 会话会让
# 进程多占 300~600MB（实测 app.py 1.5GB→2.1GB）。内存是这台机器的稀缺资源，
# 常驻服务就让它们走 CPU；只有**入库热路径**（bulk_ingest，短命进程）单独开 GPU，
# 详见 bulk_ingest.py 顶部的 RAG_INGEST_GPU。
export RAG_EMBED_DEVICE="${RAG_EMBED_DEVICE:-cpu}"
# OpenVINO 运行时目录：默认在 DSH 安装目录的 opt/ov-rt（换了机器/换了家目录就对不上）。
# 所以按候选位置现找，找不到就留空——设备是 cpu 时这段本来就不生效，不必写死本机路径。
if [ -z "${KB_OV_RT_DIR:-}" ]; then
  for _d in "${KB_DSH_ROOT:-/nonexistent}/opt/ov-rt" \
            "${HOME:-/nonexistent}/.dsh/opt/ov-rt" \
            "$KB_ROOT/../../trim.dsh/opt/ov-rt" \
            "$KB_ROOT/../trim.dsh/opt/ov-rt" \
            "$KB_ROOT/extlib/ov-rt"; do
    [ -d "$_d/onnxruntime" ] && { KB_OV_RT_DIR="$(cd "$_d" && pwd)"; break; }
  done
  unset _d
fi
export KB_OV_RT_DIR="${KB_OV_RT_DIR:-}"
if [ "$RAG_EMBED_DEVICE" != "cpu" ] && [ -d "$KB_OV_RT_DIR/onnxruntime" ]; then
  export PYTHONPATH="$KB_OV_RT_DIR${PYTHONPATH:+:$PYTHONPATH}"
fi

# ---------- 温度保护 ----------
export KB_COOL_TEMP="${KB_COOL_TEMP:-75}"        # 到这个温度暂停
export KB_RESUME_TEMP="${KB_RESUME_TEMP:-72}"    # 降到这个温度恢复
export KB_TEMP_LIMIT="${KB_TEMP_LIMIT:-79}"      # 硬上限
export KB_TEMP_RAW_ABORT="${KB_TEMP_RAW_ABORT:-88}"  # 峰值强制中止

# ---------- 路径 ----------
# 统一知识存储根（S-616）：设了 KB_KNOWLEDGE_ROOT/KB_STORAGE_ROOT 或应用目录
# 指针文件后，知识数据全部跟根走，必须与 config.py / kb_core.config 同一套口径。
# 以前这里只认 RAG_DATA_DIR，导致脚本的 .maintenance / 日志 与 Python 的配置
# 分属两个目录（飞牛上就是 @appdata 与「知识中枢资料」各一套），任务互相看不见。
_KB_KNOW="${KB_KNOWLEDGE_ROOT:-${KB_STORAGE_ROOT:-}}"
if [ -z "$_KB_KNOW" ] && [ -f "$KB_ROOT/知识存储位置.txt" ]; then
  _KB_KNOW="$(sed -n '/^[[:space:]]*#/d;/^[[:space:]]*$/d;s/^[[:space:]]*//;s/[[:space:]]*$//;p' "$KB_ROOT/知识存储位置.txt" 2>/dev/null | head -n 1)"
fi
if [ -n "$_KB_KNOW" ] && [ -d "$_KB_KNOW" ]; then
  export KB_LOG_DIR="$_KB_KNOW/日志"
  export KB_DATA_DIR="$_KB_KNOW/系统数据"
  export KB_SOURCES_DIR="$_KB_KNOW/原件库"
  export KB_WORKDOCS_DIR="${KB_WORKDOCS_DIR:-$_KB_KNOW/原件库/我的文档}"
  export KB_INBOX_DIR="${KB_INBOX_DIR:-$_KB_KNOW/收件箱}"
  export KB_OUTPUT_DIR="${KB_OUTPUT_DIR:-$_KB_KNOW/导出}"
else
  export KB_LOG_DIR="${RAG_LOG_DIR:-$KB_ROOT/logs}"
  export KB_DATA_DIR="${RAG_DATA_DIR:-$KB_ROOT/data}"
  export KB_SOURCES_DIR="${RAG_SOURCES_DIR:-$KB_ROOT/sources}"
fi
# 应用中心版：代码在 @appcenter/<app>/kb，venv 在 @appdata/<app>/venv，
# 数据在 @appdata/<app>/data。venv 不能写死成 $KB_ROOT/venv（旧裸机布局）。
# 优先用数据目录的同级 venv；找不到再退回代码目录/runtime venv，最后系统 python3。
_kb_py="${KB_PY:-${KB_OLD_PY:-}}"
if [ -z "$_kb_py" ] || [ ! -x "$_kb_py" ]; then
  for _c in "${TRIM_PKGVAR:+$TRIM_PKGVAR/venv/bin/python}" \
            "${RAG_DATA_DIR:+$(dirname "$RAG_DATA_DIR")/venv/bin/python}" \
            "$KB_ROOT/venv/bin/python" "$KB_ROOT/runtime/venv/bin/python"; do
    [ -n "$_c" ] && [ -x "$_c" ] && { _kb_py="$_c"; break; }
  done
fi
[ -n "$_kb_py" ] || _kb_py="$(command -v python3 || true)"
export KB_VENV="$_kb_py"
unset _kb_py _c
mkdir -p "$KB_LOG_DIR" 2>/dev/null

# ---------- 资料目录与备份目录（备份/恢复/手册共用这一处口径）----------
# 备份目录优先级：KB_BACKUP_ROOT（.env 或环境变量）> <数据目录>/.backup_root > <数据目录同级>/kb-backups
# 为什么不默认放脚本旁边：应用中心版代码在 target/（升级整个替换），数据在 var/，
# 备份只能落在 var/ 那边，否则升级一次备份就跟着代码一起没了。
kb_backup_root() {
  local r="${KB_BACKUP_ROOT:-}"
  if [ -z "$r" ] && [ -f "$KB_DATA_DIR/.backup_root" ]; then
    r="$(head -n 1 "$KB_DATA_DIR/.backup_root" 2>/dev/null | tr -d '\r' | sed 's/[[:space:]]*$//')"
  fi
  [ -n "$r" ] || r="$(dirname "$KB_DATA_DIR")/kb-backups"
  printf '%s' "$r"
}

# ---------- 服务账号的 HOME（paddle 会往 $HOME/.cache/paddle 写东西）----------
# paddle 的 paddle/dataset/common.py 根本不看 PADDLE_HOME：它取 $HOME，
# HOME 不可写就退回 tempfile.gettempdir()=/tmp，再去建 /tmp/.cache/paddle
# （root 建的空壳，服务账号写不进去）→ import paddle 直接失败，
# 且半初始化的状态清不掉，整条 OCR 队列永久全灭（ADR-64）。
# cron 给的 HOME 取自 passwd，本机 /home/trim.openclaw 这个目录并不存在。
# 所以：HOME 不可写时换到数据目录下的 home/（不写死任何本机路径）。
if [ -z "${HOME:-}" ] || [ ! -d "${HOME:-/nonexistent}" ] || [ ! -w "${HOME:-/nonexistent}" ]; then
  HOME="$KB_DATA_DIR/home"
  mkdir -p "$HOME" 2>/dev/null
  export HOME
fi

# ---------- paddle 模型缓存（必须可写且唯一）----------
export PADDLE_HOME="$KB_DATA_DIR/paddle-cache"
export XDG_CACHE_HOME="$PADDLE_HOME"
# paddlex 3.x 的模型缓存不认 PADDLE_HOME，认 $HOME/.paddlex 或这个变量。
# 钉在 models/ 下：那里本来就有模型文件，且不进 data/ 的备份（133MB 不该进快照）。
if [ -z "${PADDLE_PDX_CACHE_HOME:-}" ]; then
  PADDLE_PDX_CACHE_HOME="$KB_ROOT/models/paddlex-cache"
fi
export PADDLE_PDX_CACHE_HOME
export FLAGS_use_mkldnn=0
mkdir -p "$PADDLE_HOME" "$PADDLE_PDX_CACHE_HOME" 2>/dev/null

# ---------- 只杀「本目录这份」的服务进程 ----------
# 按 `pkill -f "venv/bin/python app.py"` 杀进程，在同一台机器上装了两份
# （预演目录 / 应用中心版 / 用户自己的第二份）时会连别人那份一起杀掉：
# 命令行里都是 ./venv/bin/python app.py，肉眼分不出。改成按 cwd 认领：
# /proc/<pid>/cwd 等于本目录的才算自己的。
kb_kill_local() {   # $1=脚本名，如 app.py / api_server.py；$2=信号(默认 TERM)
  local name="${1:-}" sig="${2:-TERM}" p cwd killed=0
  [ -n "$name" ] || return 0
  for p in $(pgrep -f "venv/bin/python ${name}" 2>/dev/null || true); do
    [ "$p" = "$$" ] && continue
    cwd="$(readlink -f "/proc/$p/cwd" 2>/dev/null || true)"
    [ "${cwd:-}" = "$KB_ROOT" ] || continue
    kill "-$sig" "$p" 2>/dev/null && killed=$((killed + 1))
  done
  echo "$killed"
}
