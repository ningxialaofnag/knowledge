#!/bin/bash
# 用干净安装的两套 venv 启动四组件；临时数据根/端口，不碰生产。
set -u
T="${KB_CLEAN_TMP:-/tmp/kb-release-clean}"
REPO="${KB_REPO:?请先设置 KB_REPO 为发布树根目录}"
ROOT="$T/src"
ACTIVE="$T/active"
VAR="$T/var"
ETC="$T/etc"
OUT="$T/out"
mkdir -p "$ROOT/run" "$VAR/logs" "$VAR/data/product/im_inbox" "$VAR/data/config" "$VAR/sources" "$VAR/inbox" "$ETC" "$OUT"
cp "$REPO/deploy/fpk/payload/run.sh" "$ROOT/run.sh"
chmod +x "$ROOT/run.sh"
cat > "$ETC/kb-agent.env" <<ENV
KB_VERSION=0.0.111
KB_HTTP_PORT=19765
RAG_HOST=127.0.0.1
RAG_PORT=19770
RAG_API_PORT=19766
RAG_DATA_DIR=$VAR/data
RAG_SOURCES_DIR=$VAR/sources
RAG_INBOX_DIR=$VAR/inbox
RAG_LOG_DIR=$VAR/logs
RAG_AGENT_HOME=$VAR/data/agent
RAG_MODEL_PATH=$REPO/models/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master
RAG_ONNX_MODEL=$REPO/models/onnx/bge-small-zh-v1.5.onnx
RAG_QUERY_ENCODER=onnx
RAG_OUTPUT_DIR=$OUT
KB_PROFILE=prod
KB_ROOT=$ROOT
KB_DATA_DIR=$VAR/data
KB_SOURCES_DIR=$VAR/sources
KB_LOG_DIR=$VAR/logs
KB_AGENT_HOME=$VAR/data/agent
LANGBOT_DATA_ROOT=$VAR/data/product
KB_AGENT_IM_INBOX=$VAR/data/product/im_inbox
KB_MODEL_PATH=$REPO/models/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master
KB_ONNX_MODEL=$REPO/models/onnx/bge-small-zh-v1.5.onnx
KB_OUTPUT_DIR=$OUT
KB_OLD_PY=$T/old-venv/bin/python
KB_AGENT_PORT=19771
KB_AGENT_VENV=$T/agent-venv
KB_AGENT_PY=$T/agent-venv/bin/python
KB_GATEWAY_PREFIX=/app/kb-agent
KB_GATEWAY_TCP_HOST=127.0.0.1
KB_GATEWAY_TCP_PORT=19765
PLUGIN__ENABLE=false
SYSTEM__ENABLE_ACCESS_CONTROL=false
BOX__ENABLED=false
ENV
export TRIM_APPDEST="$ACTIVE" TRIM_PKGVAR="$VAR" TRIM_PKGETC="$ETC"
"$ROOT/run.sh" start
rc=$?
echo "START_RC=$rc"
if [ "$rc" -eq 0 ]; then
  for u in / /api/about /api/conversations?limit=1 /api/stats /writing '/agent-settings?embed=1&only=agent' /api/chat/models; do
    code="$(env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy curl -sS --max-time 15 --noproxy '*' -o /dev/null -w '%{http_code}' "http://127.0.0.1:19765$u" || true)"
    echo "$code $u"
  done
  echo '=== /api/about version ==='
  env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy curl -sS --noproxy '*' http://127.0.0.1:19765/api/about | python3 -c 'import json,sys; d=json.load(sys.stdin); print(json.dumps({"version": d.get("version"), "copyright_line": d.get("copyright_line")}, ensure_ascii=False))'
  echo '=== /api/product/status version ==='
  env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy curl -sS --noproxy '*' http://127.0.0.1:19765/api/product/status | python3 -c 'import json,sys; d=json.load(sys.stdin); print(json.dumps({"version": d.get("version"), "ok": d.get("ok"), "capabilities": d.get("capabilities")}, ensure_ascii=False))'
  "$ROOT/run.sh" status
  echo "STATUS_RC=$?"
else
  for f in api app agent gateway; do echo "### $f"; tail -40 "$VAR/logs/$f.log" 2>/dev/null; done
fi
