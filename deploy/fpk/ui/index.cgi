#!/bin/bash
# 桌面图标入口：本应用的界面由 own Flask 服务提供，不在静态目录里，
# 所以这里做一次 302，把 iframe 引到服务端口（默认 8765）。
PORT="${KB_AGENT_PORT:-$(sed -n 's/^RAG_PORT=//p' /var/apps/kb-agent/etc/kb-agent.env 2>/dev/null | head -1)}"
PORT="${PORT:-8765}"
HOST="${HTTP_HOST%%:*}"
[ -n "$HOST" ] || HOST="127.0.0.1"
printf 'Status: 302 Found\r\nLocation: http://%s:%s/agent\r\n\r\n' "$HOST" "$PORT"
