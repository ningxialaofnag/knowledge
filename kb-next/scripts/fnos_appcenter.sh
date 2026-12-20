#!/usr/bin/env bash
# FnOS App Center 状态兜底（2026-12-20 S-398）。
#
# 事故：直接 `systemctl restart kb-next` 时，App Center 的 30 秒探活恰好看到
# `cmd/main status` 返回 3（服务正在重启），于是把 `trim.knowledgehub` 记成
# `start`（已安装但未运行）并停止继续探活；新开飞牛桌面/另一台电脑的会话
# 就看不到“知识中枢”图标，App Center 里也只显示“启用”。
# 已安装列表 17:26 实测：`appcenter-cli start` 幂等（进程 PID 不变，日志
# "already started"），能把状态恢复成 `running` 并让图标重新出现。
#
# 该函数只做 App Center 状态恢复；非 FnOS 环境没有 CLI 时返回 2（不适用）。

fnos_appcenter_ensure_running() {
  local cli="${KB_APPCENTER_CLI:-/usr/trim/bin/appcenter-cli}"
  local app="${KB_APPCENTER_APP:-trim.knowledgehub}"
  local run=""
  local state=""
  local i
  [ -x "$cli" ] || return 2
  if [ "$(id -u)" -ne 0 ]; then
    command -v sudo >/dev/null 2>&1 || return 2
    run="sudo -n"
  fi
  # 已是 running 就什么都不做，避免每两分钟刷 App Center 的 start 日志。
  state="$($run "$cli" status "$app" 2>/dev/null | tr -d '\r\n' || true)"
  [ "$state" = "running" ] && return 0
  # start 是幂等的；不能因为返回非零就中断重启/健康检查流程。
  $run "$cli" start "$app" >/dev/null 2>&1 || true
  for i in 1 2 3 4 5 6 7 8 9 10; do
    state="$($run "$cli" status "$app" 2>/dev/null | tr -d '\r\n' || true)"
    [ "$state" = "running" ] && return 0
    sleep 1
  done
  return 1
}
