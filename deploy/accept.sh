#!/usr/bin/env bash
# deploy/accept.sh — 装完就跑的验收（T4.1「装完不改代码能跑」）
#
# 给谁用：拿到安装包的人。装完敲这一条，全绿就说明装好了；
# 有红的照着提示修，修不好把输出发回来。
#
#   ./deploy/accept.sh          # 快检，约 30 秒（不花模型钱）
#   ./deploy/accept.sh --full   # 加真跑一次问答 + 生成一份 Word，3-6 分钟
#
# 退出码：0 全通过 / 1 有失败
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE" || exit 1

# 端口/数据目录跟运行时同源（env.sh 会读入 .env）：install.sh --port 8080 装的，
# 验收也必须查 8080，否则「验的」和「跑的」不是同一套。
[ -f env.sh ] && . ./env.sh 2>/dev/null || true

PORT="${RAG_PORT:-8765}"
API_PORT="${RAG_API_PORT:-8766}"
CH_HEALTH="${KB_CHANNEL_HEALTH_PORT:-8767}"
FULL=0
[ "${1:-}" = "--full" ] && FULL=1

if [ -x venv/bin/python ]; then
  PY=venv/bin/python
elif command -v python3 >/dev/null 2>&1; then
  PY=python3
else
  echo "找不到 python3，这不是知识中枢的目录？" >&2
  exit 1
fi

PASS=0; FAILS=0; SKIPS=0; ERROR_HINT=(); HINTS=()
hint() { HINTS+=("$*"); }   # 跳过但需要人做一步的事，结尾统一列出来
ok()   { PASS=$((PASS+1));   printf '  \033[32m[✓]\033[0m %s\n' "$*"; }
bad()  { FAILS=$((FAILS+1)); ERROR_HINT+=("$*"); printf '  \033[31m[✗]\033[0m %s\n' "$*"; }
skip() { SKIPS=$((SKIPS+1)); printf '  \033[33m[-]\033[0m %s\n' "$*"; }

# jget <json> <python 表达式，用 d 代表解析后的对象>
jget() {
  "$PY" -c 'import json, sys
try:
    d = json.loads(sys.argv[1])
except Exception:
    d = {}
try:
    print(eval(sys.argv[2], {"d": d}))
except Exception:
    print("")' "$1" "$2" 2>/dev/null
}

echo "知识中枢 验收（T4.1）  $(date '+%Y-%m-%d %H:%M')"
echo "目录 $HERE  端口 $PORT/$API_PORT$([ "$FULL" = 1 ] && echo '  全量模式')"
echo

echo '【1】装机完整性'
[ -x venv/bin/python ] && ok '虚拟环境在（venv/bin/python）' \
  || bad '虚拟环境缺失：先跑 ./deploy/install.sh'
[ -d data ] && ok '数据目录在（data/）' || bad '数据目录缺失：data/'
if [ -f models/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master/config.json ] \
   || [ -f "${RAG_MODEL_PATH:-/nonexistent}/config.json" ]; then
  ok '嵌入模型在'
else
  bad '嵌入模型缺失：models/.../snapshots/master/config.json（见 deploy/README.md 一、模型目录要求）'
fi
[ -f .env ] && ok '配置文件在（.env）' || skip '.env 不存在（应用中心版用 etc/kb-agent.env）'

echo '【2】服务活着'
H="$(curl -s -m 8 --noproxy '*' "http://127.0.0.1:$PORT/health" 2>/dev/null)"
WEB_OK=0
if [ -n "$H" ] && [ "$(jget "$H" "d.get('status')")" = "ok" ]; then
  WEB_OK=1
  ok "主站在（:$PORT，rss $(jget "$H" "d.get('rss_mb')")MB）"
else
  bad "主站没起来（:$PORT）：看 logs/app.log，或跑 ./deploy/install.sh --check"
fi
# 健康口必须秒回：它被守护/台账/看板每两分钟各打一次，慢到超过守护超时就会被
# 误判成「服务挂了」→ 被反复重启。见 PLAN 的 ADR-43。
T_H="$(curl -s -m 8 -o /dev/null -w '%{time_total}' --noproxy '*' "http://127.0.0.1:$PORT/health" 2>/dev/null)"
if [ -n "$T_H" ]; then
  MS_H=$(awk -v t="$T_H" 'BEGIN{printf "%d", t*1000}')
  if [ "${MS_H:-9999}" -lt 1000 ] 2>/dev/null; then
    ok "健康口秒回（${MS_H}ms）"
  else
    bad "健康口太慢（${MS_H}ms）：会被守护当成「挂了」反复重启，看 logs/app.log 有没有慢查询"
  fi
fi

# 自愈链路：守护锁不能被「顺手启动的守护进程」继承占住（ADR-44）。
# 那种情况下心跳照写、日志干净，但自愈已经静默失效几天都不会有人发现。
if [ -f logs/.guard.lock ]; then
  if "$PY" -c "import fcntl; f=open('logs/.guard.lock','a'); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)" 2>/dev/null; then
    ok '守护锁可加（自愈链路没被占住）'
  else
    GUARD_HOLDER="$("$PY" guard_lock_info.py logs/.guard.lock 2>/dev/null || true)"
    case "$GUARD_HOLDER" in
      *health_guard*) ok "守护正在跑（${GUARD_HOLDER}）" ;;
      *) bad "守护锁被非守护进程占住（${GUARD_HOLDER:-查不到}）→ 自愈会静默跳过，检查 fd 继承" ;;
    esac
  fi
else
  skip '还没有守护锁文件（health_guard 未跑过）'
fi

A="$(curl -s -m 8 --noproxy '*' "http://127.0.0.1:$API_PORT/health" 2>/dev/null)"
if [ -n "$A" ] && [ "$(jget "$A" "d.get('status')")" = "ok" ]; then
  ok "检索 API 在（:$API_PORT）"
else
  bad "检索 API 没起来（:$API_PORT）：看 logs/api.log"
fi

echo '【3】索引有料'
# 新装机器上 sources/ 本来就是空的，这时「索引为空」不是故障，是还没导资料。
# 以前不分这两种情况，一条新装的 NAS 跑验收会在这一项报红，用户以为装坏了
# （T4.1 预演时实测）。现在：没资料 → 跳过并给下一步；有资料却没索引 → 才是故障。
SRC="${RAG_SOURCES_DIR:-$HERE/sources}"
DOCS="$(jget "$H" "d.get('docs')")"; CHUNKS="$(jget "$H" "d.get('chunks')")"
if [ "$WEB_OK" = 0 ]; then
  skip '主站没起来，索引规模没法查（先修上面那条）'
elif [ "${DOCS:-0}" -gt 0 ] 2>/dev/null && [ "${CHUNKS:-0}" -gt 0 ] 2>/dev/null; then
  ok "索引非空：文档 $DOCS 份 / 分块 $CHUNKS 块"
  INDEX_OK=1
elif [ -d "$SRC" ] && [ -z "$(find "$SRC" -maxdepth 3 -type f ! -name '.*' -print -quit 2>/dev/null)" ]; then
  skip "还没导入资料（$SRC 是空的）：把文件放进去后跑 ./kb.sh resume，再回来验收"
  hint "把资料放进 $SRC，然后 ./kb.sh resume 建索引"
else
  bad "索引是空的（文档 ${DOCS:-0} / 分块 ${CHUNKS:-0}）：sources/ 里已有资料，跑 ./kb.sh resume 建索引"
fi
R="$(curl -s -m 30 --noproxy '*' --get --data-urlencode 'q=制度' --data-urlencode 'k=1' \
     "http://127.0.0.1:$API_PORT/api/search" 2>/dev/null)"
NRES="$(jget "$R" "len(d.get('results') or [])")"
if [ "${INDEX_OK:-0}" = 0 ]; then
  skip '没有索引，语义检索没法验（先导入资料）'
elif [ "${NRES:-0}" -ge 1 ] 2>/dev/null; then
  ok "语义检索能返回结果（耗时 $(jget "$R" "round(d.get('elapsed_ms') or 0)")ms）"
else
  bad "语义检索没有结果：索引可能没建好（./kb.sh stats 看分块数）"
fi

echo '【4】模型通道'
M="$(curl -s -m 20 --noproxy '*' "http://127.0.0.1:$PORT/api/model/status" 2>/dev/null)"
if [ "$WEB_OK" = 0 ]; then
  skip '主站没起来，模型状态没法查（先修上面那条）'
elif [ "$(jget "$M" "d.get('configured')")" = "True" ]; then
  if [ "$(jget "$M" "d.get('connected')")" = "True" ]; then
    ok "模型可用：$(jget "$M" "d.get('provider')") / $(jget "$M" "d.get('model')")（延迟 $(jget "$M" "d.get('latency_ms')")ms）"
  else
    bad "模型配了但连不上：检查 Key 和 NAS 出网（系统设置 → 模型服务）"
  fi
else
  # 新装机器上还没配 Key 是常态，不该报红：检索/文档照常能用，只是问答不可用。
  skip '模型还没配：检索和文档可用，问答/写作不可用'
  hint '网页「系统设置 → 模型服务」填一个模型 Key（或 .env 里的模型 Key 项）'
fi

echo '【5】容量'
Q="$(curl -s -m 10 --noproxy '*' "http://127.0.0.1:$PORT/api/chat/quota" 2>/dev/null)"
OVER="$(jget "$Q" "[k for k,v in (d.get('over') or {}).items() if v]")"
if [ "$WEB_OK" = 0 ]; then
  skip '主站没起来，配额没法查'
elif [ -n "$OVER" ] && [ "$OVER" != "[]" ]; then
  bad "配额已超：$OVER（删旧会话/旧原件，或调 .env 里 RAG_QUOTA_*）"
else
  ok "配额未超：数据 $(jget "$Q" "round((d.get('usage') or {}).get('data_mb') or 0)")MB / 会话 $(jget "$Q" "round((d.get('usage') or {}).get('sessions') or 0)") 个"
fi
FREE_MB=$(df -Pm "$HERE" 2>/dev/null | awk 'NR==2{print $4}')
if [ "${FREE_MB:-0}" -gt 2048 ] 2>/dev/null; then
  ok "磁盘余量 ${FREE_MB}MB"
else
  bad "磁盘只剩 ${FREE_MB:-?}MB（少于 2GB）：清 logs/ 或扩容"
fi

echo '【6】运维工具'
if "$PY" tools/diag.py --json >/dev/null 2>&1; then
  ok '诊断工具可用（tools/diag.py）'
else
  bad '诊断工具跑不通：tools/diag.py'
fi
if "$PY" -c 'import stability' >/dev/null 2>&1; then
  ok '稳定性台账可读（./kb.sh stability）'
else
  skip '稳定性台账脚本不在（stability.py）'
fi
CH="$(curl -s -m 3 --noproxy '*' "http://127.0.0.1:$CH_HEALTH/health" 2>/dev/null)"
if [ -n "$CH" ]; then
  ok "手机通道在（:$CH_HEALTH）"
else
  skip '手机通道未启用（不影响网页端）'
  hint '要用微信/飞书手机端：./channels/channel.sh start wechat（凭据见用户手册）'
fi

echo '【7】数据安全（备份能用、资料读得到）'
# 备份这块以前在交付机上是假的：脚本按「自己旁边的 data/」备份，应用中心版数据在 var/，
# 备出来的快照是空的还报「可用」。现在这里是「装完就能发现」的那个检查点。
if [ -x kb_backup.sh ]; then
  BW="$(./kb_backup.sh --where 2>&1)"
  if printf '%s' "$BW" | grep -q '备份目录'; then
    BROOT="$(printf '%s\n' "$BW" | awk '/^备份目录/{print $2}')"
    ok "备份可用：${BROOT}"
    if mkdir -p "$BROOT" 2>/dev/null && [ -w "$BROOT" ]; then
      ok '备份目录可写'
    else
      bad "备份目录不可写：${BROOT}（改 KB_BACKUP_ROOT，或在数据目录写 .backup_root）"
    fi
    LAST="$(ls -1d "$BROOT"/snapshots/*/ 2>/dev/null | sort | tail -1)"
    if [ -n "$LAST" ]; then
      ok "已有一份快照：$(basename "$LAST")"
    else
      skip '还没做过备份（不影响使用，但硬盘坏了就找不回）'
      hint '做一次备份：./kb_backup.sh（之后每周一次，见用户手册 8.2）'
    fi
  else
    bad '备份脚本跑不通：./kb_backup.sh --where'
  fi
else
  skip '没有 kb_backup.sh（这版没带备份脚本）'
fi
# 资料文件读不到 = 不入库、不进备份，两头都静默 —— 装完就点出来
UNREAD="$("$PY" - <<'PYEOF' 2>/dev/null
import os
try:
    import kb_env
    d = kb_env.sources_dir()
except Exception:
    d = 'sources'
bad = seen = 0
for dp, _dn, fn in os.walk(d):
    for f in fn:
        seen += 1
        if not os.access(os.path.join(dp, f), os.R_OK):
            bad += 1
    if seen > 50000:
        break
print('%d %d' % (bad, seen))
PYEOF
)"
set -- $UNREAD
BADN="${1:-0}"; ALLN="${2:-0}"
if [ "$BADN" -gt 0 ] 2>/dev/null && [ "$ALLN" -gt 0 ] 2>/dev/null && [ $((BADN * 100 / ALLN)) -ge 5 ]; then
  # 超过 5% 读不了，多半是整个目录拷错了属主 —— 那是真故障，不是「几份零散文件」
  bad "资料目录里有 $BADN/$ALLN 个文件读不了（不会入库、也不进备份）：改成和服务同一个用户可读"
elif [ "$BADN" -gt 0 ] 2>/dev/null; then
  skip "资料目录有 $BADN/$ALLN 个文件读不了（零星，不影响装好与否）"
  hint "这 $BADN 份资料现在搜不到、也不进备份：把属主/权限改成和服务一致（见 ./kb.sh doctor 的资料可读性）"
else
  ok "资料目录可读（$ALLN 个文件）"
fi

echo '【8】自动恢复（崩了会不会自己回来）'
if [ -x deploy/cron.sh ]; then
  CRON_OUT="$(bash deploy/cron.sh status 2>&1)"; CRON_RC=$?
  case "$CRON_RC" in
    0) ok '三条定时任务齐全（崩溃自愈 / 台账采样 / 开机自启）' ;;
    2) skip '没有 crontab 命令（容器环境）：自愈与开机自启交给 restart 策略' ;;
    *) bad "自动恢复缺条目：$(printf '%s' "$CRON_OUT" | grep '✗' | tr '\n' ' ' | head -c 160)（修：./deploy/cron.sh install）" ;;
  esac
  if command -v crontab >/dev/null 2>&1; then
    if pgrep -x cron >/dev/null 2>&1 || pgrep -x crond >/dev/null 2>&1; then
      ok 'cron 守护在跑'
    else
      bad 'cron 守护没跑：上面登记的定时任务不会执行（systemctl enable --now cron）'
    fi
  fi
else
  skip 'deploy/cron.sh 不在（老包）：定时任务需手工登记'
fi

if [ "$FULL" = 1 ]; then
  echo '【7】真跑一次问答（会消耗一点模型额度）'
  ANS="$("$PY" - "$PORT" <<'PYEOF' 2>/dev/null
import json, sys, urllib.request
port = sys.argv[1]
req = urllib.request.Request(
    'http://127.0.0.1:%s/api/chat/stream' % port,
    data=json.dumps({'text': '用一句话介绍你自己，不要用工具'}).encode(),
    headers={'Content-Type': 'application/json'})
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
text, status = [], ''
try:
    with opener.open(req, timeout=240) as r:
        for raw in r:
            line = raw.decode('utf-8', 'replace').strip()
            if not line.startswith('data:'):
                continue
            try:
                ev = json.loads(line[5:].strip())
            except ValueError:
                continue
            if ev.get('type') in ('text_delta', 'text') and ev.get('text'):
                text.append(ev['text'])
            elif ev.get('type') == 'run_end':
                status = ev.get('status') or ''
except Exception as e:
    print('ERROR:' + str(e)[:120]); sys.exit(0)
body = ''.join(text).strip()
if status in ('completed', 'ok') and body:
    print('OK:' + body[:80].replace('\n', ' '))
else:
    print('FAIL:run_end=%s text=%d' % (status or '未收到', len(body)))
PYEOF
)"
  case "$ANS" in
    OK:*)    ok "问答正常：${ANS#OK:}" ;;
    ERROR:*) bad "问答流中断：${ANS#ERROR:}" ;;
    FAIL:*)  bad "问答失败（${ANS#FAIL:}）：看 logs/app.log 和模型状态" ;;
    *)       bad '问答没有返回（流式接口无输出）' ;;
  esac

  echo '【9】生成一份 Word'
  BEFORE=$(find exports -maxdepth 1 -name '*.docx' -newermt '-10 minutes' 2>/dev/null | wc -l)
  RESP="$("$PY" - "$PORT" <<'PYEOF' 2>/dev/null
import json, sys, urllib.request
port = sys.argv[1]
req = urllib.request.Request(
    'http://127.0.0.1:%s/api/chat/stream' % port,
    data=json.dumps({'text': '写一份 120 字左右的会议通知，用 Word 保存并发我'}).encode(),
    headers={'Content-Type': 'application/json'})
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
status = ''
try:
    with opener.open(req, timeout=420) as r:
        for raw in r:
            line = raw.decode('utf-8', 'replace').strip()
            if line.startswith('data:') and '"run_end"' in line:
                try:
                    status = json.loads(line[5:].strip()).get('status') or ''
                except ValueError:
                    pass
except Exception as e:
    print('ERROR:' + str(e)[:120]); sys.exit(0)
print(status or 'FAIL')
PYEOF
)"
  AFTER=$(find exports -maxdepth 1 -name '*.docx' -newermt '-10 minutes' 2>/dev/null | wc -l)
  if [ "${AFTER:-0}" -gt "${BEFORE:-0}" ] 2>/dev/null; then
    NEWEST=$(find exports -maxdepth 1 -name '*.docx' -newermt '-10 minutes' -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | cut -d' ' -f2-)
    ok "Word 生成成功：${NEWEST:-exports/}"
  elif [ "$RESP" = "completed" ]; then
    skip '模型回话了但没落 Word 文件（可能它把正文直接写进对话，看 exports/ 确认）'
  else
    bad "Word 生成失败（run_end=$RESP）：看 logs/app.log"
  fi
fi

echo
if [ "$FAILS" -eq 0 ]; then
  printf '\033[32m结论：%d 项通过 / 0 失败 / %d 跳过 —— 装好了，可以用。\033[0m\n' "$PASS" "$SKIPS"
  if [ "${#HINTS[@]}" -gt 0 ]; then
    echo '还需要你做（不影响「装好了」的判断）：'
    for h in "${HINTS[@]}"; do echo "  · $h"; done
  fi
  [ "$FULL" = 0 ] && echo '（想更彻底：./deploy/accept.sh --full，会真跑一次问答和一份 Word）'
  echo "打开 http://$(hostname -I 2>/dev/null | awk '{print $1}'):$PORT/agent"
  exit 0
fi
printf '\033[31m结论：%d 项通过 / %d 失败 / %d 跳过\033[0m\n' "$PASS" "$FAILS" "$SKIPS"
echo '要修的地方：'
for h in "${ERROR_HINT[@]}"; do echo "  - $h"; done
echo '还搞不定就跑 ./venv/bin/python tools/diag.py，把 exports/diag-*.zip 发回来。'
exit 1
