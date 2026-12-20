#!/bin/bash
# 隔离验证 FPK 启动器：完整交付四组件，临时端口/临时数据根，不创建 venv 符号链接。
set -u
REPO=<REPO>
TMP="$(mktemp -d /tmp/kb-runsh-check2.XXXXXX)"
ACTIVE="$TMP/active"
ROOT="$ACTIVE/kb"
VAR="$ACTIVE/var"
ETC="$ACTIVE/etc"
OUT="$TMP/out"
mkdir -p "$ROOT" "$VAR/logs" "$VAR/data/product/im_inbox" "$VAR/sources" "$ETC" "$OUT"
git -C "$REPO" archive HEAD | tar -x -C "$ROOT"
cp "$REPO/deploy/fpk/payload/run.sh" "$ROOT/run.sh"
chmod +x "$ROOT/run.sh"
cat > "$ETC/kb-agent.env" <<ENV
KB_VERSION=0.0.110
KB_HTTP_PORT=18765
RAG_HOST=127.0.0.1
RAG_PORT=18770
RAG_API_PORT=18766
RAG_DATA_DIR=$VAR/data
RAG_SOURCES_DIR=$VAR/sources
RAG_INBOX_DIR=$VAR/data/inbox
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
KB_OLD_PY=$REPO/venv/bin/python
KB_AGENT_PORT=18771
KB_AGENT_VENV=/vol2/@appdata/trim.knowledgehub/kb-next/.venv
KB_AGENT_PY=/vol2/@appdata/trim.knowledgehub/kb-next/.venv/bin/python
KB_GATEWAY_PREFIX=/app/kb-agent
KB_GATEWAY_TCP_HOST=127.0.0.1
KB_GATEWAY_TCP_PORT=18765
PLUGIN__ENABLE=false
SYSTEM__ENABLE_ACCESS_CONTROL=false
BOX__ENABLED=false
ENV
export TRIM_APPDEST="$ACTIVE" TRIM_PKGVAR="$VAR" TRIM_PKGETC="$ETC"
echo "TMP=$TMP"
"$ROOT/run.sh" start
rc=$?
echo "START_RC=$rc"
if [ "$rc" -eq 0 ]; then
  for u in / /api/about /api/conversations?limit=1 /api/stats /writing '/agent-settings?embed=1&only=agent' /api/chat/models; do
    code="$(curl -sS --max-time 10 --noproxy '*' -o /dev/null -w '%{http_code}' "http://127.0.0.1:18765$u" || true)"
    echo "$code $u"
  done
  "$ROOT/run.sh" status
  echo "STATUS_RC=$?"
else
  for f in api app agent gateway; do echo "### $f"; tail -30 "$VAR/logs/$f.log" 2>/dev/null; done
fi
"$ROOT/run.sh" stop
sleep 2
for p in 18765 18770 18766 18771; do
  ss -ltn 2>/dev/null | grep -q ":$p " && echo "STILL $p" || echo "CLOSED $p"
done
echo "KEEP=$TMP"
