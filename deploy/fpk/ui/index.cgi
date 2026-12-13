#!/bin/bash
# 应用中心入口 CGI：把 /cgi/ThirdParty/kb-agent/index.cgi/<路径> 反代到本机 8765。
#
# 为什么不再直接读 static/：应用中心的网页是 Flask 动态渲染的（入口 /agent），
# static/ 下没有 index.html；而且安装目录可能是 /vol1 或 /vol2，写死路径必错。
# 这里统一转发给主服务，路径、端口都只认 kb-agent.env 里的配置。
PORT_FILE="${TRIM_PKGETC:-/var/apps/kb-agent/etc}/kb-agent.env"
PORT=8765
if [ -f "$PORT_FILE" ]; then
    p="$(sed -n 's/^RAG_PORT=//p' "$PORT_FILE" | head -1)"
    [ -n "$p" ] && PORT="$p"
fi

URI_NO_QUERY="${REQUEST_URI%%\?*}"
REL_PATH="/"
case "$URI_NO_QUERY" in
    *index.cgi*) REL_PATH="${URI_NO_QUERY#*index.cgi}" ;;
esac
[ -z "$REL_PATH" ] && REL_PATH="/"

printf 'Content-Type: text/html; charset=utf-8\r\n\r\n'
curl -fsS --max-time 30 --noproxy '*' "http://127.0.0.1:${PORT}${REL_PATH}" 2>/dev/null \
    || echo "<h1>知识中枢未启动</h1><p>请在应用中心启动「知识中枢·办公智能体」，或直接访问 http://$(hostname -I 2>/dev/null | awk '{print $1}'):${PORT}/agent</p>"
