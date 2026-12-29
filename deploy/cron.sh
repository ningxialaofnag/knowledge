#!/usr/bin/env bash
# deploy/cron.sh — 把「自动恢复」的三条定时任务登记进当前用户的 crontab（T4.1/T4.2）
#
#   ./deploy/cron.sh install      # 登记（幂等；已有的手工条目会认出来，不重复登记）
#   ./deploy/cron.sh status       # 三条都在才算好；缺哪条说哪条（退出码 1）
#   ./deploy/cron.sh remove       # 只删本脚本登记的那一块，手工条目不动
#   ./deploy/cron.sh install --home /opt/kb --dry-run
#   ./deploy/cron.sh install --services start --boot-cmd './run.sh start'   # 应用中心版
#   ./deploy/cron.sh install --services start,sync,pipeline --env-file /vol1/@appconf/kb-agent/kb-agent.env
#   ./deploy/cron.sh install --user kbuser   # 写到别的用户的 crontab（应用中心版用，需 root）
#
# 为什么需要它：install.sh 只负责「把服务拉起来一次」。装到别人机器上以后，
# 进程崩了没人拉、机器重启后没人起、台账也没人采 —— 三条 crontab 缺一条，
# T4.2 的「断线 ≤2 次且自动恢复」就落不了地（2026-12-05 自查发现：本机这三条
# 是手工加进 crontab 的，install.sh / fpk 都没有装）。
#
# 只动带下面这对标记的一块，其余 crontab 原样保留；写回前把旧表备份到
# logs/crontab.bak.*。
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOME_DIR="$HERE"
ACTION="install"
DRY=0
BOOT_CMD="./start.sh"
SERVICES="start,guard,ledger"
SEEN_SERVICES=0
SEEN_BOOT=0
CRON_USER=""
ENV_FILE=""
BEGIN_MARK="# >>> kb-agent managed cron (T4.2) — deploy/cron.sh 生成，勿手改 >>>"
END_MARK="# <<< kb-agent managed cron <<<"

while [ $# -gt 0 ]; do
  case "$1" in
    install|remove|status) ACTION="$1" ;;
    --home) HOME_DIR="${2:-}"; shift ;;
    --boot-cmd) BOOT_CMD="${2:-}"; SEEN_BOOT=1; shift ;;
    --services) SERVICES="${2:-}"; SEEN_SERVICES=1; shift ;;
    --env-file) ENV_FILE="${2:-}"; shift ;;
    --user) CRON_USER="${2:-}"; shift ;;
    --dry-run|-n) DRY=1 ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "[cron] 未知参数: $1" >&2; exit 1 ;;
  esac
  shift
done

HOME_DIR="$(cd "$HOME_DIR" 2>/dev/null && pwd)" || { echo "[cron] 目录不存在: $HOME_DIR" >&2; exit 1; }
LOG_DIR="$HOME_DIR/logs"
mkdir -p "$LOG_DIR" 2>/dev/null || true

if [ -x "$HOME_DIR/venv/bin/python" ]; then
  PY="./venv/bin/python"
else
  PY="python3"
fi

# ---- 三条保障：名称|cron 表达式|命令行 -------------------------------------
wants() {  # $1=start|guard|ledger
  case ",$SERVICES," in *",$1,"*) return 0 ;; esac
  return 1
}
entry_rows() {
  local envp=""
  if [ -n "$ENV_FILE" ]; then
    envp="KB_ENV_FILE='$ENV_FILE' "
  fi
  if wants guard; then
    echo "自愈守护|*/2 * * * *|cd $HOME_DIR && ./health_guard.sh >> $HOME_DIR/logs/cron.log 2>&1"
  fi
  if wants ledger; then
    echo "稳定性台账|*/10 * * * *|cd $HOME_DIR && . ./env.sh >/dev/null 2>&1; $PY stability.py --sample >> $HOME_DIR/logs/stability-sample.log 2>&1"
  fi
  if wants start; then
    echo "开机自启|@reboot|sleep 25 && cd $HOME_DIR && $BOOT_CMD >> $HOME_DIR/logs/cron.log 2>&1"
  fi
  if wants sync; then
    echo "对话自动同步|* * * * *|cd $HOME_DIR && ./deploy/conv_sync_cron.sh"
  fi
  # 应用中心版补齐的数据管线：旧版这些只在裸机 /etc/cron.d/trim-kb 模板里，
  # 打包成 FPK 后一条都没登记 → 装完看起来能用，实际入库/编译/采集全停。
  if wants pipeline; then
    echo "自动入库|*/15 * * * *|cd $HOME_DIR && ${envp}./deploy/cron_task.sh ingest"
    echo "知识编译|*/10 * * * *|cd $HOME_DIR && ${envp}./deploy/cron_task.sh compile"
    echo "知识页补生成|7 * * * *|cd $HOME_DIR && ${envp}./deploy/cron_task.sh kpage"
    echo "老格式重入库|23,43 * * * *|cd $HOME_DIR && ${envp}./deploy/cron_task.sh reingest"
    echo "资料目录同步|*/10 * * * *|cd $HOME_DIR && ${envp}./deploy/cron_task.sh dirsync"
    echo "资料采集|*/10 * * * *|cd $HOME_DIR && ${envp}./deploy/cron_task.sh collect"
    echo "外部采集|*/10 * * * *|cd $HOME_DIR && ${envp}./deploy/cron_task.sh extlib"
    echo "附件同步|*/10 * * * *|cd $HOME_DIR && ${envp}./deploy/cron_task.sh wbfiles"
    echo "向量库合并|15 * * * *|cd $HOME_DIR && ${envp}./deploy/cron_task.sh compact"
  fi
}
row_name() { printf '%s' "$1" | cut -d'|' -f1; }
row_cron() { printf '%s' "$1" | cut -d'|' -f2; }
row_cmd()  { printf '%s' "$1" | cut -d'|' -f3-; }
# 写进 crontab 的完整一行：调度 + 命令
row_line() { printf '%s %s' "$(row_cron "$1")" "$(row_cmd "$1")"; }

# 这条需求在跑哪个脚本（用来和已有的手工条目对账）
row_script() {
  case "$(row_cmd "$1")" in
    *health_guard.sh*) echo health_guard.sh ;;
    *stability.py*)    echo stability.py ;;
    *conv_sync_cron.sh*) echo deploy/conv_sync_cron.sh ;;
    *cron_task.sh*)
        printf 'deploy/cron_task.sh %s\n' "$(row_cmd "$1" | sed -E 's/.*cron_task\.sh[[:space:]]+([a-z_]+).*/\1/')" ;;
    *start.sh*)        echo start.sh ;;
    *run.sh*)          echo run.sh ;;
    *)                 echo "" ;;
  esac
}

# 已有 crontab 的一行是否已经覆盖了这条需求（同调度 + 跑的是我们的脚本）
covers() {
  local want="$1" line="$2" sched script
  case "$line" in ''|\#*) return 1 ;; esac
  case "$line" in
    '@'*) sched="$(printf '%s' "$line" | awk '{print $1}')" ;;
    *)    sched="$(printf '%s' "$line" | awk '{print $1" "$2" "$3" "$4" "$5}')" ;;
  esac
  [ "$sched" = "$(row_cron "$want")" ] || return 1
  script="$(row_script "$want")"
  [ -n "$script" ] || return 1
  # 台账必须是 --sample，换个参数就不是同一个活
  case "$script" in
    stability.py) case "$line" in *--sample*) ;; *) return 1 ;; esac ;;
  esac
  # 绝对路径（本机手工条目用这种）；或先 cd 到目录再跑相对路径
  case "$line" in
    *"$HOME_DIR/$script"*) return 0 ;;
  esac
  case "$line" in
    *"$HOME_DIR"*"$script"*) return 0 ;;
  esac
  case "$line" in
    *"cd $HOME_DIR"*) case "$line" in *"./$script"*) return 0 ;; esac ;;
  esac
  return 1
}

CRON_BIN="$(command -v crontab 2>/dev/null || true)"
if [ -z "$CRON_BIN" ]; then
  case "$ACTION" in
    status) echo "[cron] 本机没有 crontab 命令，无法确认自动恢复链路（容器里请用 restart 策略）" >&2; exit 2 ;;
    *)      echo "[cron] 本机没有 crontab 命令：跳过登记。请改用 systemd 或容器 restart 策略保证自愈与开机自启" >&2; exit 0 ;;
  esac
fi

cron_exec() {  # 有 --user 就代那个用户操作（应用中心版：root 给应用用户登记）
  if [ -n "$CRON_USER" ]; then "$CRON_BIN" -u "$CRON_USER" "$@"; else "$CRON_BIN" "$@"; fi
}

read_crontab() { cron_exec -l 2>/dev/null || true; }

strip_block() {  # 去掉被标记包围的一块，其余原样
  awk -v b="$BEGIN_MARK" -v e="$END_MARK" '
    $0 == b {skip=1; next}
    $0 == e {skip=0; next}
    skip != 1 {print}
  '
}

# 块头第二行记着上次 install 用的参数：应用中心版只登记开机自启，
# status/install 得按同一套口径判，否则每次都误报「缺两条」
block_conf() {
  printf '%s\n' "$1" | awk -v b="$BEGIN_MARK" '$0==b {getline; print; exit}'
}

# 去掉末尾空行（crontab 文件末尾多空行会被 cron 忽略，但保持干净）
trim_tail() {
  awk 'NF{t=0; for(i=1;i<=n;i++) print buf[i]; n=0; print; next} {if(NF==0) buf[++n]=$0}'
}

write_crontab() {
  local tmp; tmp="$(mktemp "${TMPDIR:-/tmp}/kbcron.XXXXXX")" || exit 1
  cat > "$tmp"
  if [ "$DRY" = 1 ]; then
    echo "[cron] --dry-run，下面是写回后的 crontab（未写入）："
    cat "$tmp"
    rm -f "$tmp"
    return 0
  fi
  local bak="$LOG_DIR/crontab.bak.$(date '+%Y%m%d-%H%M%S')"
  cron_exec -l > "$bak" 2>/dev/null || true
  cron_exec "$tmp" || { echo "[cron] 写入 crontab 失败" >&2; rm -f "$tmp"; return 1; }
  rm -f "$tmp"
  return 0
}

# 当前表里这一条需求是否已被满足：本脚本块里的原样条目，或任何一条手工条目
covered_now() {
  local row="$1" cur="$2" line
  printf '%s\n' "$cur" | grep -qxF -- "$(row_line "$row")" && return 0
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    covers "$row" "$line" && return 0
  done < <(printf '%s\n' "$cur" | strip_block)
  return 1
}

do_status() {
  local cur missing=0 row
  cur="$(read_crontab)"
  while IFS= read -r row; do
    [ -n "$row" ] || continue
    if covered_now "$row" "$cur"; then
      if printf '%s\n' "$cur" | grep -qxF -- "$(row_line "$row")"; then
        echo "  [✓] $(row_name "$row")：已登记（deploy/cron.sh）"
      else
        echo "  [✓] $(row_name "$row")：已由手工条目承担"
      fi
    else
      missing=$((missing+1))
      echo "  [✗] $(row_name "$row")：没登记（$(row_cron "$row")）→ 跑 ./deploy/cron.sh install"
    fi
  done < <(entry_rows)
  if [ "$missing" = 0 ]; then
    echo "[cron] 自动恢复链路齐全（崩溃自愈 + 台账采样 + 开机自启）"
    return 0
  fi
  echo "[cron] 缺 $missing 条：自动恢复不完整，T4.2 的「自动恢复」无从谈起" >&2
  return 1
}

# install：把「块外条目没覆盖到」的那些补进自己的块，块按现状整块重建。
# 判断依据只有一条：块外（含别人的手工条目）已经有人干同样的活 → 不再登记。
do_install() {
  local cur base row hit added=0 kept=0 block="" line candidate
  cur="$(read_crontab)"
  base="$(printf '%s\n' "$cur" | strip_block)"

  while IFS= read -r row; do
    [ -n "$row" ] || continue
    hit=""
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      covers "$row" "$line" && { hit="$line"; break; }
    done < <(printf '%s\n' "$base")
    if [ -n "$hit" ]; then
      kept=$((kept+1))
      echo "  [=] $(row_name "$row")：已有条目承担，不重复登记 → $hit"
    else
      block="${block}$(row_line "$row")"$'\n'
      added=$((added+1))
      echo "  [+] $(row_name "$row")：登记（$(row_cron "$row")）"
    fi
  done < <(entry_rows)

  if [ "$added" = 0 ]; then
    if printf '%s\n' "$cur" | grep -qxF -- "$BEGIN_MARK"; then
      local candidate2
      candidate2="$( {
        printf '%s\n' "$base" | trim_tail
        printf '%s\n' "$BEGIN_MARK"
        printf '# kb-agent: services=%s boot=%s env=%s\n' "$SERVICES" "$BOOT_CMD" "$ENV_FILE"
        printf '%s\n' "$END_MARK"
      } )"
      if [ "$candidate2" = "$(printf '%s\n' "$cur" | trim_tail)" ]; then
        echo "[cron] 登记内容与现状一致，不写入"
        return 0
      fi
      printf '%s\n' "$candidate2" | write_crontab || return 1
      echo "[cron] 全部已由既有条目承担（$kept 条），已同步登记块元数据"
    else
      echo "[cron] 三条都已有着落（$kept 条既有条目），不写入"
    fi
    return 0
  fi

  candidate="$( {
    printf '%s\n' "$base" | trim_tail
    printf '%s\n' "$BEGIN_MARK"
    printf '# kb-agent: services=%s boot=%s env=%s\n' "$SERVICES" "$BOOT_CMD" "$ENV_FILE"
    printf '%s' "$block"
    printf '%s\n' "$END_MARK"
  } )"
  if [ "$candidate" = "$(printf '%s\n' "$cur" | trim_tail)" ]; then
    echo "[cron] 登记内容与现状一致，不写入"
    return 0
  fi
  printf '%s\n' "$candidate" | write_crontab || return 1
  echo "[cron] 已登记 $added 条（\($SERVICES\)）"
  return 0
}

do_remove() {
  local cur
  cur="$(read_crontab)"
  if ! printf '%s\n' "$cur" | grep -qxF -- "$BEGIN_MARK"; then
    echo "[cron] 表里没有本脚本登记的块，不动"
    return 0
  fi
  printf '%s\n' "$cur" | strip_block | trim_tail | write_crontab || return 1
  echo "[cron] 已移除本脚本登记的定时任务（手工条目保留）"
  return 0
}

# 没显式传参时，沿用本机登记块里记的口径
_cur="$(read_crontab)"
_conf="$(block_conf "$_cur")"
case "$_conf" in
  '# kb-agent:'*)
    _svc="${_conf#*services=}"; _svc="${_svc%% *}"
    _boot="${_conf#*boot=}"
    _env="${_conf#*env=}"
    [ "$SEEN_SERVICES" = 1 ] || [ -z "$_svc" ] || SERVICES="$_svc"
    [ "$SEEN_BOOT" = 1 ] || [ -z "$_boot" ] || BOOT_CMD="$_boot"
    [ -z "$ENV_FILE" ] && [ -n "${_env:-}" ] && ENV_FILE="$_env"
    ;;
esac
unset _cur _conf _svc _boot _env

case "$ACTION" in
  install) do_install; exit $? ;;
  remove)  do_remove;  exit $? ;;
  status)  do_status;  exit $? ;;
esac
