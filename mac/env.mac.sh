#!/bin/bash
# mac/env.mac.sh — macOS 版的唯一环境出口（对应 NAS 版的 env.sh）
#
# 为什么不复用 env.sh：那份里全是 Linux 假设——systemd、/proc、flock、飞牛应用目录、
# OpenVINO 运行时、paddle 缓存。硬把它改成"双平台判断"会让 NAS 那边也承担 Mac 的风险。
# 所以 Mac 版单开一份：同样的变量名、同样的默认端口，改的就是"哪里不一样"。
#
# 用法：所有 mac/ 下的脚本 source 这一个文件；不在别处硬编码路径。

KB_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export KB_ROOT

# ---------- 站点 ----------
# NAS 上监听 '::' 是为了公网 IPv6 直连；Mac 版是桌面应用，只绑回环，不往网卡上暴露。
export RAG_HOST="${RAG_HOST:-127.0.0.1}"
export KB_HTTP_PORT="${KB_HTTP_PORT:-8765}"
export KB_LEGACY_PORT="${KB_LEGACY_PORT:-${RAG_PORT:-8770}}"
export RAG_PORT="$KB_LEGACY_PORT"
export RAG_API_PORT="${RAG_API_PORT:-8766}"
export KB_AGENT_PORT="${KB_AGENT_PORT:-8771}"
export KB_WEB_URL="${KB_WEB_URL:-http://127.0.0.1:${KB_HTTP_PORT}/health}"
export KB_API_URL="${KB_API_URL:-http://127.0.0.1:${RAG_API_PORT}}"

# ---------- 数据位置 ----------
# 开发期就放在项目里（和 NAS 一样，谁都能看懂）；打包成 .app 时由安装器设 RAG_DATA_DIR
# 指到 ~/Library/Application Support/知识中枢，代码不用改。
export RAG_DATA_DIR="${RAG_DATA_DIR:-$KB_ROOT/data}"
export RAG_SOURCES_DIR="${RAG_SOURCES_DIR:-$KB_ROOT/sources}"
export RAG_LOG_DIR="${RAG_LOG_DIR:-$KB_ROOT/logs}"
export KB_DATA_DIR="$RAG_DATA_DIR"
export KB_SOURCES_DIR="$RAG_SOURCES_DIR"
export KB_LOG_DIR="$RAG_LOG_DIR"
export KB_AGENT_HOME="${KB_AGENT_HOME:-$KB_DATA_DIR/agent}"
export LANGBOT_DATA_ROOT="${LANGBOT_DATA_ROOT:-$KB_DATA_DIR/product}"
export KB_AGENT_IM_INBOX="${KB_AGENT_IM_INBOX:-$KB_DATA_DIR/product/im_inbox}"
# 2026-12-26 用户纠偏（S-600）：资料目录只在用户点「立即同步」时才复制。
# 强制覆盖从旧进程继承的 1；NAS 的系统 cron 不受影响。
export KB_DIRSYNC_IN_APP=0
# 2026-12-26：WorkBuddy 对话在应用运行期间实时增量同步（app 进程内线程，
# 不新开端口/常驻服务；每 2 秒看 projects/*.jsonl 变化，稳定 1.5 秒后导出）。
export KB_WORKBUDDY_LIVE="${KB_WORKBUDDY_LIVE:-1}"
mkdir -p "$KB_LOG_DIR" "$KB_DATA_DIR" "$KB_SOURCES_DIR" 2>/dev/null
mkdir -p "${RAG_WORKDOCS_DIR:-$KB_SOURCES_DIR/workdocs}" 2>/dev/null

# ---------- 运行时位置（Python / venv / 模型）----------
# 两种布局都支持，谁存在用谁，代码里不出现分支判断：
#   开发期：仓库内  $KB_ROOT/venv + $KB_ROOT/models      （和 NAS 一致的直觉）
#   正式安装：$KB_RUNTIME_DIR/venv + $KB_RUNTIME_DIR/models（指向 Application Support，
#            避免往 /Applications 里写东西）
export KB_RUNTIME_DIR="${KB_RUNTIME_DIR:-$KB_ROOT/runtime}"
export KB_AGENT_VENV="${KB_AGENT_VENV:-$KB_RUNTIME_DIR/agent-venv}"
export KB_AGENT_ROOT="${KB_AGENT_ROOT:-$KB_ROOT/kb-next}"
# 注意判的是"模型文件在不在"，不是"目录在不在"：runtime/models 可能只是一个空目录
# （安装中途失败/只建了目录），只看目录会让 RAG_ONNX_MODEL 指到一个不存在的文件，
# 入库在 warmup 阶段直接 NoSuchFile（2026-12-13 实测踩到）。
if [ -z "${KB_MODELS_DIR:-}" ]; then
  if [ -f "$KB_RUNTIME_DIR/models/onnx/bge-small-zh-v1.5.onnx" ]; then KB_MODELS_DIR="$KB_RUNTIME_DIR/models"
  else KB_MODELS_DIR="$KB_ROOT/models"; fi
fi
export KB_MODELS_DIR

# 模型是随程序走的运行时资产，不跟着数据目录跑
export RAG_MODEL_PATH="${RAG_MODEL_PATH:-$KB_MODELS_DIR/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master}"
export RAG_ONNX_MODEL="${RAG_ONNX_MODEL:-$KB_MODELS_DIR/onnx/bge-small-zh-v1.5.onnx}"
export KB_MODEL_PATH="${KB_MODEL_PATH:-$RAG_MODEL_PATH}"
export KB_ONNX_MODEL="${KB_ONNX_MODEL:-$RAG_ONNX_MODEL}"

# ---------- 推理 ----------
# Apple 芯片上 OpenVINO 那套不存在，一律 CPU（onnxruntime 的 arm64 轮子自带 NEON 加速）。
export RAG_EMBED_DEVICE="${RAG_EMBED_DEVICE:-cpu}"
# 查询编码器固定走 ONNX：Mac 版不装 torch（省 626MB），ONNX 是唯一路径。
# 与入库侧同一个 ONNX 模型、同一个设备，向量口径一致（见 embed_onnx 头注释）。
export RAG_QUERY_ENCODER="${RAG_QUERY_ENCODER:-onnx}"
unset KB_OV_RT_DIR
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-4}"
export HF_HUB_OFFLINE=1
export PYTHONUNBUFFERED=1
export TOKENIZERS_PARALLELISM=false

# 温度闸是给无风扇小机器写的（读 Linux 的 /sys/class/thermal）。Mac 上读不到，
# 设 0 = 关闭，避免守护脚本把"读不到温度"当成"过热"而反复中止。
export KB_TEMP_LIMIT="${KB_TEMP_LIMIT:-0}"
export KB_COOL_TEMP="${KB_COOL_TEMP:-0}"
export KB_RESUME_TEMP="${KB_RESUME_TEMP:-0}"
export KB_TEMP_RAW_ABORT="${KB_TEMP_RAW_ABORT:-0}"

# 服务必须直连：从带代理的 shell 里启动过，会表现为"模型返回空""本机 502"
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy
export no_proxy='*' NO_PROXY='*'

# Python 解释器：先找正式安装布局，再找仓库内的开发布局。
# 两边都没有时也给出预期路径，让 kbctl 报错时能直接说"缺什么、跑哪条命令"。
if [ -x "$KB_RUNTIME_DIR/venv/bin/python" ]; then
  KB_PY="$KB_RUNTIME_DIR/venv/bin/python"
elif [ -x "$KB_ROOT/venv/bin/python" ]; then
  KB_PY="$KB_ROOT/venv/bin/python"
else
  KB_PY="$KB_ROOT/venv/bin/python"
fi
export KB_PY
export KB_AGENT_PY="${KB_AGENT_PY:-$KB_AGENT_VENV/bin/python}"
export KB_PROFILE="${KB_PROFILE:-prod}"
