#!/bin/bash
# channels/channel.sh — 通道服务管理（启动/停止/重启/状态）
#
# 这台 NAS 上没有 systemd 托管业务进程的先例（主站是 run_app.sh + cron 守护），
# 所以这里做成一个可被 cron/health_guard 调用的脚本；同时也提供 systemd unit
# （deploy/kb-channel.service），换到标准 systemd 机器上直接 systemctl start 即可。
#
# 用法：
#   ./channels/channel.sh start [wechat|feishu|console]  启动（默认 wechat）
#   ./channels/channel.sh stop
#   ./channels/channel.sh restart [adapter]
#   ./channels/channel.sh status                   pid + 健康口
#   ./channels/channel.sh logs [行数]
#   ./channels/channel.sh once "一句话"             控制台模式跑一条（自测用）
#   ./channels/channel.sh feishu-config [app_id app_secret [encrypt_key [verification_token]]]
#                                                  配置飞书凭据（写 0600 的 feishu.json）
#   ./channels/channel.sh wecom-config [corp_id corp_secret agent_id token encoding_aes_key]
#                                                  配置企业微信应用凭据（写 0600 的 wecom.json）
#   ./channels/channel.sh selfcheck [wechat|feishu|wecom|--all]
#                                                  联调自检：凭据/端口/令牌/登录态，缺什么直接说
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
cd "$ROOT" || exit 1
# 端口从 env.sh（含 .env）取，与主站/守护同一口径
. "$ROOT/env.sh" 2>/dev/null || true

PIDFILE=logs/channel.pid
ADAPTERFILE=data/agent/channel/adapter
ENABLEDFILE=data/agent/channel/enabled
OUTLOG=logs/channel.out
HEALTH_PORT="${KB_CHANNEL_HEALTH_PORT:-8767}"
ADAPTER_DEFAULT="${KB_CHANNEL_ADAPTER:-wechat}"

mkdir -p logs data/agent/channel

ts() { date '+%Y-%m-%d %H:%M:%S'; }
say() { echo "$(ts) $*"; echo "$(ts) $*" >> "$OUTLOG"; }

find_py() {
  for n in "$ROOT/venv/bin/python" /usr/bin/python3; do
    [ -x "$n" ] && { echo "$n"; return 0; }
  done
  command -v python3 2>/dev/null
}

find_node() {
  for n in "${KB_NODE:-}" /usr/bin/node /vol2/@appcenter/nodejs_v22/bin/node /usr/local/bin/node; do
    [ -n "$n" ] && [ -x "$n" ] && { echo "$n"; return 0; }
  done
  command -v node 2>/dev/null
}

NODE="$(find_node)"
is_running() {
  local p
  p="$(cat "$PIDFILE" 2>/dev/null || true)"
  [ -n "${p:-}" ] && ps -p "$p" >/dev/null 2>&1
}

health() {
  curl -fsS --max-time 3 --noproxy '*' "http://127.0.0.1:${HEALTH_PORT}/health" 2>/dev/null
}

do_start() {
  local adapter="${1:-}"
  # 没指定就用上次用过的，避免「重启后偷偷换了适配器」
  if [ -z "$adapter" ]; then
    adapter="$(cat "$ADAPTERFILE" 2>/dev/null || echo "$ADAPTER_DEFAULT")"
  fi
  mkdir -p "$(dirname "$ADAPTERFILE")"
  echo "$adapter" > "$ADAPTERFILE"
  if is_running; then
    say "[SKIP] 通道服务已在运行 pid=$(cat "$PIDFILE")（适配器 $(health | sed -n 's/.*"adapter":"\([^"]*\)".*/\1/p')）"
    return 0
  fi
  if [ -z "${NODE:-}" ]; then
    say "[ERROR] 找不到 node，可设置 KB_NODE 指向 node 可执行文件"
    return 1
  fi
  say "[START] adapter=$adapter node=$NODE ($("$NODE" -v))"
  # 二维码由网页端（设置页 07）用 qrcode 库直接画成 PNG，不需要 chromium 去截
  # iLink 的扫码网页（截出来 760×860、二维码只占中间一块，还每次起浏览器进程）。
  export KB_QR_SCREENSHOT="${KB_QR_SCREENSHOT:-0}"
  setsid nohup "$NODE" "$HERE/node/src/index.mjs" \
    --adapter "$adapter" \
    --home "$ROOT/data/agent/channel" \
    --base "http://127.0.0.1:${RAG_PORT:-8765}" \
    >> "$OUTLOG" 2>&1 < /dev/null &
  echo $! > "$PIDFILE"
  for _ in $(seq 1 20); do
    sleep 1
    if health >/dev/null 2>&1; then
      touch "$ENABLEDFILE"   # 「应该运行」的标记：watchdog 只对已启用的通道做自愈
      say "[OK] 通道服务已启动 pid=$(cat "$PIDFILE") 健康口 :${HEALTH_PORT}"
      return 0
    fi
    is_running || break
  done
  say "[ERROR] 通道服务没能起来，看 logs/channel.out"
  tail -20 "$OUTLOG" 2>/dev/null
  return 1
}

do_stop() {
  rm -f "$ENABLEDFILE"   # 主动停掉就是「不希望它跑」，别再被 watchdog 拉起来
  if ! is_running; then
    rm -f "$PIDFILE"
    say "[SKIP] 通道服务未运行"
    return 0
  fi
  local p
  p="$(cat "$PIDFILE")"
  say "[STOP] pid=$p"
  kill -TERM "$p" 2>/dev/null || true
  for _ in $(seq 1 15); do
    ps -p "$p" >/dev/null 2>&1 || break
    sleep 1
  done
  if ps -p "$p" >/dev/null 2>&1; then
    say "[WARN] 优雅退出超时，强制结束"
    kill -9 "$p" 2>/dev/null || true
  fi
  rm -f "$PIDFILE"
  say "[OK] 已停止"
}

do_status() {
  if is_running; then
    echo "运行中  pid=$(cat "$PIDFILE")"
  else
    echo "未运行"
  fi
  local h
  h="$(health || true)"
  if [ -n "$h" ]; then
    echo "健康口 http://127.0.0.1:${HEALTH_PORT}/health"
    echo "$h"
  else
    echo "健康口无响应（:${HEALTH_PORT}）"
    return 1
  fi
}


FEISHU_CONF="$ROOT/data/agent/channel/feishu.json"

# 微信扫码登录：把二维码摆到能扫的地方。
# 以前二维码存的是「扫码网页」存下来的 HTML（打不开也没法扫），ADR-67 修了抓取，
# 这里再补一个「上哪儿看」的入口——手机在同一局域网时直接用浏览器打开下面的地址。
do_qr() {
  local dir="$ROOT/data/agent/channel/wechat/auth"
  local png="$dir/qrcode.png" txt="$dir/qrcode.txt"
  if [ ! -f "$png" ] && [ ! -f "$txt" ]; then
    say "[INFO] 还没有二维码。没有登录态时通道会自动生成：./channels/channel.sh start wechat"
    return 1
  fi
  [ -f "$txt" ] && say "扫码链接：$(cat "$txt")"
  [ ! -f "$png" ] && return 0
  say "二维码图片：$png"
  local ip=""
  ip=$(hostname -I 2>/dev/null | awk '{print $1}')
  if [ -n "${ip:-}" ] && [ -d "$ROOT/static" ]; then
    if cp -f "$png" "$ROOT/static/qr_login.png" 2>/dev/null; then
      say "手机浏览器打开：http://${ip}:${RAG_PORT:-8765}/static/qr_login.png（二维码 5 分钟有效）"
    fi
  fi
}

do_feishu_config() {
  mkdir -p "$(dirname "$FEISHU_CONF")"
  if [ $# -eq 0 ]; then
    if [ -f "$FEISHU_CONF" ]; then
      echo "配置文件：$FEISHU_CONF"
      echo "（app_secret 已打码；要改就重跑：./channels/channel.sh feishu-config <app_id> <app_secret> [encrypt_key] [verification_token]）"
      sed -E 's/("app_secret": *")[^"]*(")/\1***\2/' "$FEISHU_CONF"
    else
      echo "还没有配置飞书。"
      echo "用法：./channels/channel.sh feishu-config <app_id> <app_secret> [encrypt_key] [verification_token]"
      echo "凭据在飞书开放平台 → 你的应用 → 凭证与基础信息 / 事件与回调。"
    fi
    return 0
  fi
  if [ $# -lt 2 ]; then
    say "[ERROR] 至少要给 app_id 和 app_secret"
    return 2
  fi
  # 提醒：命令行参数会短暂出现在 ps 里。这是本机自用，可接受；
  # 更稳妥的做法是直接编辑 feishu.json（下面的输出里会给出路径）。
  python3 - "$FEISHU_CONF" "$@" <<'PY'
import json, os, sys
path = sys.argv[1]
vals = sys.argv[2:]
keys = ['app_id', 'app_secret', 'encrypt_key', 'verification_token']
old = {}
try:
    with open(path) as f:
        old = json.load(f)
except Exception:
    old = {}
for k, v in zip(keys, vals):
    if v:
        old[k] = v
old.setdefault('mode', 'webhook')
old.setdefault('webhook_host', '0.0.0.0')
old.setdefault('webhook_port', 8780)
old.setdefault('webhook_path', '/feishu/event')
with open(path, 'w') as f:
    json.dump(old, f, ensure_ascii=False, indent=2)
os.chmod(path, 0o600)
print('已写入', path)
print('回调地址：http://<本机可被飞书访问的地址>:' + str(old.get('webhook_port', 8780)) + str(old.get('webhook_path', '/feishu/event')))
print('下一步：./channels/channel.sh restart feishu')
PY
}

WECOM_CONF="$ROOT/data/agent/channel/wecom.json"

do_wecom_config() {
  mkdir -p "$(dirname "$WECOM_CONF")"
  if [ $# -eq 0 ]; then
    if [ -f "$WECOM_CONF" ]; then
      echo "配置文件：$WECOM_CONF"
      echo "（secret / aes key 已打码；要改就重跑：./channels/channel.sh wecom-config <corp_id> <corp_secret> <agent_id> <token> <encoding_aes_key>）"
      sed -E 's/("(corp_secret|encoding_aes_key)": *")[^"]*(")/\1***\3/' "$WECOM_CONF"
    else
      echo "还没有配置企业微信。"
      echo "用法：./channels/channel.sh wecom-config <corp_id> <corp_secret> <agent_id> <token> <encoding_aes_key>"
      echo "这五个值都在企业微信管理后台：「我的企业」拿 CorpID；「应用管理 → 你的应用」拿 AgentId/Secret；"
      echo "「接收消息 → 设置 API 接收」拿 Token 和 EncodingAESKey。"
    fi
    return 0
  fi
  if [ $# -lt 5 ]; then
    say "[ERROR] 五个值都要给：corp_id corp_secret agent_id token encoding_aes_key"
    return 2
  fi
  python3 - "$WECOM_CONF" "$@" <<'PYW'
import json, os, sys
path = sys.argv[1]
vals = sys.argv[2:]
keys = ['corp_id', 'corp_secret', 'agent_id', 'token', 'encoding_aes_key']
old = {}
try:
    with open(path) as f:
        old = json.load(f)
except Exception:
    old = {}
for k, v in zip(keys, vals):
    if v:
        old[k] = v
old.setdefault('webhook_host', '0.0.0.0')
old.setdefault('webhook_port', 8781)
old.setdefault('webhook_path', '/wecom/callback')
with open(path, 'w') as f:
    json.dump(old, f, ensure_ascii=False, indent=2)
os.chmod(path, 0o600)
print('已写入', path)
print('回调地址：http://<本机可被企业微信访问的地址>:' + str(old.get('webhook_port', 8781)) + str(old.get('webhook_path', '/wecom/callback')))
print('下一步：./channels/channel.sh restart wecom')
print('注意：企业微信要求回调是 http(s) 可达地址，且 5 秒内响应；本服务已做到秒回。')
PYW
}

case "${1:-status}" in
  start)   do_start "${2:-}" ;;
  stop)    do_stop ;;
  restart) do_stop; sleep 1; do_start "${2:-}" ;;
  status)  do_status ;;
  qr)      do_qr ;;
  logs)    tail -n "${2:-60}" "$OUTLOG" 2>/dev/null || tail -n 60 data/agent/channel/channel.log 2>/dev/null ;;
  feishu-config) shift; do_feishu_config "$@" ;;
  selfcheck) shift; exec "$(find_py)" "$HERE/selfcheck.py" "$@" ;;
  wecom-config) shift; do_wecom_config "$@" ;;
  once)
    shift
    exec "$NODE" "$HERE/node/src/index.mjs" --adapter console --once "${1:-你好}" \
      --home "$ROOT/data/agent/channel" --health-port 0
    ;;
  *)
    sed -n '2,20p' "$0"
    exit 2
    ;;
esac
