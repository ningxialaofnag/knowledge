#!/bin/bash
# mac/ensure_agent_deps.sh — 启动新智能体前补齐 macOS 读图所需的依赖（S-597）
#
# 背景：S-588 的自升级依赖同步是在“正在运行的那一版”的 self_update.py 里执行的。
# 从 2.0.7 直接升到 2.0.9 时，跑升级的还是旧版 self_update.py（没有 S-588），
# 新代码重启后 agent-venv 仍可能缺 S-194 新增的 PyObjC Vision/Quartz。
# 这里由新版启动器 mac/kbctl 在启动新智能体前做一次很便宜的导入探针；
# 只有确实缺 Vision/Quartz 时才按 requirements-agent.txt 补装，正常启动不受影响。
set -u

ROOT="${KB_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
AGENT_PY="${KB_AGENT_PY:-${KB_AGENT_VENV:-${KB_RUNTIME_DIR:-$ROOT/runtime}/agent-venv}/bin/python}"
REQ="${KB_AGENT_REQ:-$ROOT/deploy/requirements-agent.txt}"
LOG="${KB_AGENT_DEPS_LOG:-${KB_LOG_DIR:-$ROOT/logs}/agent-deps.log}"

if [ ! -x "$AGENT_PY" ]; then
  echo "[agent-deps] 找不到新智能体 Python：$AGENT_PY" >&2
  exit 1
fi
if [ ! -f "$REQ" ]; then
  echo "[agent-deps] 找不到新智能体依赖清单：$REQ" >&2
  exit 1
fi
# 非 Darwin 环境不提供 PyObjC；正常路径也只有 macOS 会调用这份脚本。
if ! grep -qi "pyobjc-framework-vision" "$REQ"; then
  exit 0
fi

if "$AGENT_PY" -c 'import Vision, Quartz' >/dev/null 2>&1; then
  exit 0
fi

mkdir -p "$(dirname "$LOG")" 2>/dev/null || true
echo "[agent-deps] 新智能体缺少图像文字识别组件（Vision/Quartz），尝试按依赖清单补齐…"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] 缺少 Vision/Quartz，开始按 $REQ 补装" >>"$LOG"

export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_INPUT=1
MIRRORS=(
  "https://pypi.tuna.tsinghua.edu.cn/simple"
  "https://mirrors.aliyun.com/pypi/simple"
  "https://pypi.org/simple"
)
for mirror in "${MIRRORS[@]}"; do
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] pip install -i $mirror -r $REQ" >>"$LOG"
  if "$AGENT_PY" -m pip install -q --disable-pip-version-check --no-input \
      --timeout "${KB_AGENT_PIP_TIMEOUT:-20}" --retries "${KB_AGENT_PIP_RETRIES:-1}" \
      -i "$mirror" -r "$REQ" >>"$LOG" 2>&1; then
    if "$AGENT_PY" -c 'import Vision, Quartz' >/dev/null 2>&1; then
      echo "[agent-deps] 新智能体依赖补齐完成（${mirror}）"
      echo "[$(date '+%Y-%m-%d %H:%M:%S')] 补齐完成" >>"$LOG"
      exit 0
    fi
  fi
  echo "[agent-deps] 这个源没有装成功：$mirror"
done

echo "[agent-deps] 依赖仍未补齐；先照常启动，截图/扫描件读字暂不可用。详细日志：$LOG" >&2
exit 1
