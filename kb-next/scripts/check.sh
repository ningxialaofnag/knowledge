#!/usr/bin/env bash
# V1：静态检查 + 产品/原生 Agent 测试（第 2 步；kb_core 测试第 3 步加入）。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"
UV="${UV:-$(command -v uv || true)}"
if [ -z "${UV}" ] && [ -x /vol2/@appdata/trim.knowledgehub/tools/uv-venv/bin/uv ]; then
  UV=/vol2/@appdata/trim.knowledgehub/tools/uv-venv/bin/uv
fi
[ -n "${UV}" ] || { echo "找不到 uv" >&2; exit 1; }
if [ ! -x .venv/bin/python ]; then
  "${UV}" sync --frozen --directory "${ROOT}"
fi

"${UV}" run --frozen python -m compileall -q \
  src/langbot/pkg/product src/native_probe src/kb_core gateway \
  tests tools main.py
"${UV}" run --frozen ruff check src/langbot/pkg/agent src/langbot/pkg/product src/langbot/pkg/provider/tools src/kb_core gateway \
  tests tools
"${UV}" run --frozen python tools/check_no_flask.py
"${UV}" run --frozen python tools/check_no_cloud.py
"${UV}" run --frozen pytest tests/product tests/native_agent -q
"${UV}" run --frozen pytest tests/kb_core tests/legacy -q
