#!/usr/bin/env bash
# 根目录一键入口：等价于 ./deploy/install.sh，方便按 README 直接 ./install.sh。
# 参数原样透传（--yes / --check / --port / --systemd / --no-cron / --skip-model-download ...）。
set -euo pipefail
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/deploy/install.sh" "$@"
