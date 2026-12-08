#!/bin/bash
# 知识中枢 飞牛网关桥 守护启动（幂等）
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 1
# 端口从 env.sh（含 .env）取：换端口安装时桥接要打到同一个上游
. "$HERE/env.sh" 2>/dev/null || true
SOCK=run/kb.sock
if [ -S "$SOCK" ]; then
  # socket 存在且能连上就认为活着
  python3 - "$SOCK" <<'PY' && exit 0
import socket,sys
s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
try:
    s.connect(sys.argv[1]); s.close()
except Exception:
    sys.exit(1)
PY
fi
mkdir -p run logs
# 关掉继承来的 fd 9（守护锁）：否则网关活多久，health_guard 就被挡多久
nohup python3 kb_gateway.py < /dev/null >>logs/kb_gateway.log 2>&1 9>&- &
sleep 1
exit 0
