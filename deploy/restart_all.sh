#!/bin/bash
# 自动升级专用：按依赖顺序重启 kb-api / kb-app / kb-gw，并等到它们可用。
#
# 与 restart_app.sh 的区别：restart_app.sh 只负责 8765 主站（日常改页面/接口用），
# 升级换了整份代码，检索 API(8766) 和飞牛入口网关也必须加载新代码。
# 任何一个必需服务起不来都以非 0 退出，由 deploy/self_update.py 回滚旧代码后
# 再调用本脚本恢复旧版。
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
REASON="${1:-auto-update}"
. ./env.sh 2>/dev/null || true
API_PORT="${RAG_API_PORT:-8766}"

say() { echo "[restart_all] $*"; }

have_systemd() {
    command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]
}

unit_present() {   # 只认已经启用/正在运行的 unit；没装就不碰
    local u="$1"
    sudo -n systemctl cat "$u" >/dev/null 2>&1 || return 1
    sudo -n systemctl is-enabled --quiet "$u" 2>/dev/null && return 0
    sudo -n systemctl is-active --quiet "$u" 2>/dev/null && return 0
    return 1
}

wait_api() {
    local i
    for i in $(seq 1 120); do
        if curl -fsS --max-time 3 --noproxy '*' "http://127.0.0.1:${API_PORT}/health" 2>/dev/null \
             | grep -q '"status": *"ok"'; then
            return 0
        fi
        sleep 2
    done
    return 1
}

wait_gw() {
    local i
    for i in $(seq 1 30); do
        if sudo -n systemctl is-active --quiet kb-gw.service 2>/dev/null \
           && [ -S "$ROOT/run/kb.sock" ] \
           && curl -fsS --max-time 3 --noproxy '*' --unix-socket "$ROOT/run/kb.sock" \
                http://localhost/api/version 2>/dev/null | grep -q '"version"'; then
            return 0
        fi
        sleep 1
    done
    return 1
}

if have_systemd && unit_present kb-api.service; then
    say "重启 kb-api.service"
    sudo -n systemctl restart kb-api.service || { say "kb-api 重启失败"; exit 1; }
    if ! wait_api; then
        say "kb-api 健康检查失败（127.0.0.1:${API_PORT}）"
        exit 1
    fi
    say "kb-api 正常"
fi

say "重启 kb-app.service（经 restart_app.sh：会先 pycheck 并记维护窗口）"
if ! bash "$ROOT/restart_app.sh" "$REASON"; then
    say "kb-app 重启失败"
    exit 1
fi

if have_systemd && unit_present kb-gw.service; then
    say "重启 kb-gw.service"
    sudo -n systemctl restart kb-gw.service || { say "kb-gw 重启失败"; exit 1; }
    if ! wait_gw; then
        say "kb-gw 没有保持 active"
        exit 1
    fi
    say "kb-gw 正常"
fi

say "完成（reason=${REASON}）"
exit 0
