#!/usr/bin/env python3
"""doctor.py — 知识中枢一键体检。

    ./venv/bin/python doctor.py           # 体检并给出结论（只读）
    ./venv/bin/python doctor.py --brief   # cron 用：只打异常行 + 写警告台账
    ./venv/bin/python doctor.py --json    # 机器可读

退出码: 0 = 全部正常 / 1 = 有 FAIL / 2 = 只有 WARN
设计原则：默认只读、不修改、无副作用，随时可跑。
唯一会写盘的是 `--brief`（cron 每 30 分钟跑的那条）：它要去重记警告台账，
否则同一条警告会在 cron.log 里重复几百遍，等于没有记录 —— 见 S-77。
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
import paddle_boot  # noqa: E402  （体检自己也要在可写 HOME/缓存下跑，ADR-64）
import kb_env  # noqa: E402  （配置口径与 env.sh 一致：换端口/换数据目录都认）
DATA = kb_env.data_dir()
LOGS = os.path.join(ROOT, 'logs')
KB_NEXT_ROOT = os.environ.get('KB_NEXT_ROOT') or os.path.join(os.path.dirname(ROOT), 'kb-next')
WEB = kb_env.web_base() + '/'
API = kb_env.api_base() + '/api/stats'

rows = []


def add(level, name, detail):
    rows.append((level, name, detail))


def get(url, timeout=5):
    req = urllib.request.Request(url, headers={'User-Agent': 'kb-doctor'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def load(p, default=None):
    try:
        with open(os.path.join(DATA, p), encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def age_min(path):
    try:
        return (time.time() - os.path.getmtime(path)) / 60.0
    except OSError:
        return None


# ---------- 1. 服务 ----------
_web_port = kb_env.get('RAG_PORT', '8765')
_api_port = kb_env.get('RAG_API_PORT', '8766')
for name, url, tmo in ((f'web:{_web_port}', WEB, 5), (f'api:{_api_port}', API, 8)):
    try:
        code, _ = get(url, tmo)
        add('OK' if code == 200 else 'WARN', name, f'HTTP {code}')
    except Exception as e:
        add('FAIL', name, f'连不上: {e.__class__.__name__}')

# ---------- 2. 索引规模 ----------
stats = {}
try:
    _, body = get(API, 8)
    stats = json.loads(body)
    src, chk = stats.get('sources'), stats.get('chunks')
    add('OK' if src else 'FAIL', '索引', f'{src} 份 / {chk} 块')
except Exception:
    add('FAIL', '索引', '取不到 /api/stats')

# ---------- 3. 入库队列 ----------
q = load('ocr_queue.json', {}) or {}
qn = q.get('count') or len(q.get('items') or {})
f = (load('failed_docs.json', {}) or {}).get('failed') or {}
add('OK' if qn == 0 else 'INFO', 'OCR队列', f'{qn} 份待识别')
if f:
    reasons = {}
    for v in f.values():
        key = str((v or {}).get('error', '?'))[:40]
        reasons[key] = reasons.get(key, 0) + 1
    top = sorted(reasons.items(), key=lambda x: -x[1])[:3]
    add('WARN' if len(f) > 50 else 'INFO', '失败清单',
        f'{len(f)} 条 | ' + '; '.join(f'{n}×{r}' for r, n in top))
else:
    add('OK', '失败清单', '0 条')

# OCR 引擎的缓存目录写不进去时，paddle 一次导入失败就把整条队列打哑（ADR-64）。
# 这两行专门盯「环境把功能打死」这一类：它不是文件问题，重跑 requeue 就能救。
_home = os.environ.get('HOME') or ''
if _home and os.path.isdir(_home) and os.access(_home, os.W_OK):
    add('OK', 'HOME 可写', _home)
else:
    add('WARN', 'HOME 可写', f'{_home or "(空)"} 不可写 → paddle 会退回 /tmp/.cache，OCR 全灭')
_cache = os.environ.get('PADDLE_HOME') or ''
if _cache and os.path.isdir(_cache) and os.access(_cache, os.W_OK):
    add('OK', 'paddle 缓存', _cache)
else:
    add('WARN', 'paddle 缓存', f'{_cache or "(未设置)"} 不可写')
_env_bad = [v for v in f.values()
            if 'Permission denied' in str((v or {}).get('error', ''))
            and ('cache' in str((v or {}).get('error', ''))
                 or 'paddle' in str((v or {}).get('error', '')))]
if _env_bad:
    add('WARN', '环境性失败', f'{len(_env_bad)} 份被误记成永久失败（缓存/HOME 不可写，不是文件问题）'
                              f' → ./venv/bin/python requeue_ocr.py 回收')

# ---------- 4. 进程 ----------
ps = subprocess.run(['ps', '-eo', 'args='], capture_output=True, text=True).stdout
shards = sum(1 for line in ps.splitlines()
             if line.startswith('./venv/bin/python bulk_ingest.py'))


def _want_shards() -> int:
    """期望分片数要和 env.sh 一致，否则会天天报「1/2 在跑」这种假警告。

    优先级：当前进程环境 > env.sh 里的默认值 > 1。
    2026-12-06 实测：env.sh 是 KB_SHARDS=1，doctor 却按默认 2 判，天天黄一条。
    """
    if os.environ.get('KB_SHARDS'):
        try:
            return max(1, int(os.environ['KB_SHARDS']))
        except ValueError:
            pass
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               'env.sh'), encoding='utf-8') as f:
            m = re.search(r'KB_SHARDS:-\s*(\d+)', f.read())
        if m:
            return max(1, int(m.group(1)))
    except Exception:
        pass
    return 1


want = _want_shards()


# 2026-12-08 审计：「办公时段按约定停跑」这一说去掉了（用户决定，入库守护改成只看设置页的夜间窗口：
# 窗口内全速、窗口外轻量）。两种时候都该有分片在跑，所以不再有「该停跑」的豁免；窗口外只要求 1 个分片。
try:
    import tools.kb_window as _kbw
    _in_night = bool(_kbw.now()[0])
except Exception:
    _in_night = False          # 读不到口径：按窗口外算，只要求 1 个分片
if not _in_night:
    want = 1
# 2026-12-07 18:45 修：入库队列已空时，分片每 15 分钟还是会照常拉起、空跑一圈就退出，
# 于是 18:00 之后体检天天报「分片进程 0/1 在跑」告警 —— 并不是卡住，是真没活干。
# 队列空就不该告警，否则真正的「该跑没跑」会被这条噪音淹掉。
_pending = 0
try:
    _pending = int((stats.get('doc_status') or {}).get('pending') or 0)
except (TypeError, ValueError, AttributeError):
    _pending = 0
if shards >= want:
    add('OK', '分片进程', f'{shards}/{want} 在跑')
elif _pending == 0:
    add('INFO', '分片进程', f'{shards}/{want} 在跑（入库队列已空，分片无事可做）')
else:
    add('WARN', '分片进程', f'{shards}/{want} 在跑')
for nm, pat in (('api_server', 'api_server.py'), ('app', 'python app.py')):
    add('OK' if pat in ps else 'FAIL', nm, '在跑' if pat in ps else '没在跑')

# ---------- 5. 调度心跳 ----------
# 2026-12-12 补：/etc/cron.d/trim-kb 里有 19 条链路，之前只查了 3 条
# （health_guard / ingest_daemon / conv_sync）。其余十几条挂了没人知道——
# 正是 5.1 节记的那个教训（文档编译断四天、日志无报错、体检全绿）。
# 现在逐条查，但**合并成一行**报：只有沉默的才单独列出来，免得体检越加越长没人读。
# 改 cron 或脚本内部的日志路径后，必须同步这张表（tests/test_audit_1212.py 会校）。
_CRON_WATCH = (
    # (名称, 心跳文件, 最大静默分钟, 该多久跑一次)
    # 2026-12-20 生产切换后由 kb-next/scripts/health_guard.sh 接管；心跳写在部署目录。
    ('health_guard', os.path.join(KB_NEXT_ROOT, 'logs', '.health_guard.heartbeat'), 15, '2 分钟'),
    ('ingest_daemon', os.path.join(LOGS, 'ingest_daemon.log'), 30, '15 分钟'),
    ('conv_sync', os.path.join(LOGS, '.conv_sync.heartbeat'), 20, '10 分钟'),
    ('dsh_guard', os.path.join(LOGS, '.dsh_guard.heartbeat'), 10, '2 分钟'),
    ('入口健康', os.path.join(LOGS, '.entry_health.heartbeat'), 40, '10 分钟'),
    ('知识页守护', os.path.join(LOGS, 'kpage_daemon.log'), 180, '1 小时'),
    ('老格式重灌', os.path.join(LOGS, 'reingest_doc.log'), 60, '20 分钟'),
    ('资料采集', os.path.join(LOGS, 'kb_collect_cron.log'), 45, '10 分钟'),
    ('外部采集', os.path.join(LOGS, 'extlib_cron.log'), 45, '10 分钟'),
    ('工作文档同步', os.path.join(LOGS, 'wb_files.log'), 45, '10 分钟'),
    ('稳定性采样', os.path.join(LOGS, 'stability-sample.log'), 40, '10 分钟'),
    ('向量库合并', os.path.join(LOGS, 'compact.log'), 240, '1 小时'),
    ('库优化', os.path.join(LOGS, 'optimize.log'), 2160, '每天 08:30'),
    ('BM25 重建', os.path.join(LOGS, 'bm25_rebuild.log'), 2160, '每天 05:30'),
    ('历史镜像', os.path.join(LOGS, 'git_mirror.log'), 2160, '每天 03:40'),
)
_silent = []
for _lbl, _path, _lim, _every in _CRON_WATCH:
    _a = age_min(_path)
    if _a is None:
        _silent.append('%s（%s一次，从没写过）' % (_lbl, _every))
    elif _a > _lim:
        _when = ('%.1f 小时' % (_a / 60)) if _a >= 120 else ('%.0f 分钟' % _a)
        _silent.append('%s（%s一次，%s没动静）' % (_lbl, _every, _when))
if _silent:
    add('WARN', '定时链路',
        '%d/%d 条没动静：%s' % (len(_silent), len(_CRON_WATCH), '；'.join(_silent)))
else:
    add('OK', '定时链路', '%d 条全部有心跳（每条按自己周期的 2~3 倍放宽）'
        % len(_CRON_WATCH))

# ---------- 5.2 看护清单 ←→ 实际调度 对账（2026-12-12） ----------
# 5. 那张心跳表只能判「跑挂了」，判不出「根本没排期」——两者症状一样：心跳不更新。
# 实测：scripts/dsh_guard.sh 在心跳表里要求 2 分钟一次，却从来不在 cron 里，
# 于是体检每 30 分钟报一次「dsh_guard 没动静」，报了两天没人动。S-75 修好的
# 自愈一次都没被调度过。这里把两张表对一次账，缺的那条单独报出来。
try:
    from tools import cron_watch as _CW
    _cw = _CW.check()
    if _cw['error']:
        add('WARN', '调度对账', '%s：%s' % (_cw['error'], _cw['source']))
    elif _cw['missing']:
        add('WARN', '调度对账', '清单里有、cron 里没有：%s —— 体检会一直报它们没心跳，'
            '其实是没人叫它们跑（改 deploy/reanchor.py 的 cron 模板，别再手改 cron.d）'
            % '、'.join(m['name'] for m in _cw['missing']))
    else:
        add('OK', '调度对账', '%d 条看护都能在 cron 里找到（%s）'
            % (_cw['total'], os.path.basename(_cw['source'])))
except Exception as _e:  # noqa: BLE001
    add('WARN', '调度对账', '对账没跑成：%s' % str(_e)[:120])

# ---------- 5.1 夜间编译链路（2026-12-07 补） ----------
# 教训：文档→图谱编译从 12-03 起就没跑过，日志无报错、进程无报错、体检全绿，
# 四天后才发现。链路停摆必须当天可见，所以这里查三样：
#   A 心跳文件是否新鲜（night_worker 每编译一份就写一次）
#   B 积压还有多少（state.backlog）
#   C 图是否还在长（graph.json 的 mtime）
def _night_window():
    try:
        import config_manager as cm
        s = str(cm.get('schedule.night_start', '18:00'))
        e = str(cm.get('schedule.night_end', '08:30'))
    except Exception:
        s, e = '18:00', '08:30'

    def _m(t):
        try:
            h, mi = t.split(':')
            return int(h) * 60 + int(mi)
        except Exception:
            return 0
    return _m(s), _m(e)


def _win_span(start, end):
    """返回 (是否在窗口内, 距离下次开窗分钟数)。"""
    lt = time.localtime()
    now = lt.tm_hour * 60 + lt.tm_min
    if start <= end:
        inside = start <= now <= end
    else:
        inside = now >= start or now <= end
    if inside:
        return True, 0
    if now < start:
        return False, start - now
    return False, (24 * 60 - now) + start


_ns = load('night_state.json', {}) or {}
_n_start, _n_end = _night_window()
_n_in, _n_wait = _win_span(_n_start, _n_end)
_n_backlog = _ns.get('backlog')
_n_hb = age_min(os.path.join(DATA, '.night.heartbeat'))
_n_dead = _ns.get('dead')
_n_ok_today = (_ns.get('day') or {}).get(time.strftime('%Y-%m-%d'), 0)
_win_txt = f'{_n_start // 60:02d}:{_n_start % 60:02d}'
_day_compile = os.environ.get('KB_DAY_COMPILE', '0') == '1'
if _n_backlog is None:
    add('INFO', '夜间编译', '状态文件里还没有积压数（等下一次运行写入）')
elif not _n_in:
    # 2026-12-16 起默认白天不编译；只有显式 KB_DAY_COMPILE=1 才按旧的白天增量报告。
    if _day_compile and _n_hb is not None and _n_hb <= 15:
        add('INFO', '夜间编译',
            f'白天增量编译在跑（不跑 OCR，扫描件等 {_win_txt} 开窗），积压 {_n_backlog} 份，今日成功 {_n_ok_today} 份')
    elif not _day_compile:
        add('INFO', '夜间编译',
            f'不在夜间窗口（白天不编译），积压 {_n_backlog} 份，'
            f'{_win_txt} 开窗' + (f'（{_n_wait / 60:.1f} 小时后）' if _n_wait else '')
            + f'；今日成功 {_n_ok_today} 份')
    else:
        add('INFO', '夜间编译',
            f'不在夜间窗口，白天增量编译当前没在动（只余扫描件或已空闲），积压 {_n_backlog} 份，'
            f'{_win_txt} 开窗' + (f'（{_n_wait / 60:.1f} 小时后）' if _n_wait else ''))
elif _n_backlog <= 0 and _n_dead:
    # 2026-12-07 审计：积压归零有两种原因 —— 真编完，或者剩下的全被「试满 3 次」判死。
    # 后者以前也打 ✓「积压已清零」，放弃数只在下面记一行 ·（隔离复现：4278 篇全死，体检全绿）。
    add('WARN', '夜间编译',
        f'积压为 0 不是因为编完：有 {_n_dead} 篇是试满次数被放弃的（今日成功 {_n_ok_today} 份）'
        f' → ./venv/bin/python tools/dead_report.py 看原因，--revive-all 放行重试')
elif _n_backlog <= 0:
    add('OK', '夜间编译', f'积压已清零（今日成功 {_n_ok_today} 份）')
elif _n_hb is None:
    add('WARN', '夜间编译', f'窗口内但没有任何心跳，积压 {_n_backlog} 份 → cron 可能没在拉起')
elif _n_hb > 100:
    add('WARN', '夜间编译', f'{_n_hb:.0f} 分钟没心跳（每小时应拉起一次），积压 {_n_backlog} 份')
else:
    # 有心跳只证明「进程活着」，不证明「在产出」。2026-12-07 实测：心跳每分钟都有，
    # 但积压 4296、当天成功 0，体检照样打 ✓ —— 这条假绿灯让链路死了四天没人发现。
    # 现在用「最近一次成功的时间」判定，没有产出就是 WARN。
    _ok_age = None
    _last_ok = _ns.get('last_ok_at')
    if _last_ok:
        try:
            from datetime import datetime as _dt
            _ok_age = (time.time() - _dt.fromisoformat(str(_last_ok)).timestamp()) / 60
        except (ValueError, TypeError):
            _ok_age = None
    if _ok_age is not None and _ok_age > 40 and _n_backlog > 0:
        add('WARN', '夜间编译',
            f'{_ok_age:.0f} 分钟没有一篇编译成功，积压 {_n_backlog} 份'
            f'（心跳还在，说明进程活着但不产出）→ tail -50 logs/night.log')
    elif _n_ok_today == 0 and _ok_age is None:
        add('WARN', '夜间编译',
            f'积压 {_n_backlog} 份，但状态里没有任何成功记录（今日成功计数也未落盘）'
            f'→ 进程可能一直在被打断，看 logs/night.log')
    else:
        add('OK', '夜间编译',
            f'{_n_hb:.0f} 分钟前在干活，积压 {_n_backlog} 份，今日成功 {_n_ok_today} 份')

# 图谱是否还在长：窗口内还有积压、图却 3 小时不动，说明写图那一步已经废了。
_g_age = age_min(os.path.join(DATA, 'graph.json'))
_G = load('graph.json', {}) or {}            # 10MB，只读一次，下面两项共用
if _g_age is not None and _n_in and (_n_backlog or 0) > 0 and _g_age > 180:
    add('WARN', '图谱新鲜度', f'{_g_age / 60:.1f} 小时没更新，但还有 {_n_backlog} 份没编译')
elif _g_age is not None:
    add('OK', '图谱新鲜度', f'{_g_age:.0f} 分钟前更新，节点 {len(_G.get("nodes", {}))}')

# ---------- 图谱里的文档节点是不是都对得上盘上的文件 ----------
# 「库跟盘一致」那条只看文件名在盘上还在不在：去重删掉的是某一份副本，同名文件别处还有，
# 于是带着抽取结果、却指向已删除副本的节点照样打 ✓（2026-12-07 审计实测 599 个）。
# 这里按路径看。night_worker 每批开始会自动对账（graph_tools.reconcile_sources），正常应是 0。
try:
    import graph_tools as _gt
    _gs = _gt.stale_stats({'nodes': _G.get('nodes') or {}, 'edges': _G.get('edges') or []})
    if _gs['pending']:
        add('WARN', '图谱文档节点',
            f"{_gs['total']} 个里有 {_gs['pending']} 个带着抽取结果却指向已不存在的文件"
            f"（另有 {_gs['undecided']} 个已判定定不了）→ 下一批编译会自动对账；"
            f'仍在就查 logs/night.log 的「图谱对账」一行')
    elif _gs['undecided']:
        add('INFO', '图谱文档节点',
            f"{_gs['total']} 个里有 {_gs['undecided']} 个盘上有多份同名副本、自动定不了哪一份"
            f'（知识在、点开原文找不到文件，属已知残留，每批对账会重判一次）')
    elif _gs['empty']:
        add('WARN', '图谱文档节点',
            f"{_gs['total']} 个里有 {_gs['empty']} 个是没有抽取结果的空点 → 下一批编译会自动清掉")
    else:
        add('OK', '图谱文档节点', f"{_gs['total']} 个都指向盘上的文件")
except Exception as e:
    add('WARN', '图谱文档节点', f'检查没跑成（{e.__class__.__name__}: {e}）')

# ---------- 版本库卫生：改完没提交，等于这段工作不存在于历史里 ----------
# 2026-12-08 建立提交机制后的配套检查。项目吃过亏：一个智能体连续改 11.5 小时，
# 结束时 0 个 commit、470 个文件裸在工作区，之后谁也无法回答「他改了什么、哪处能回滚」。
# 所以判据不是「有没有 git」，而是「有没有裸着的改动、裸了多久」。
try:
    _repo = subprocess.run(['git', '-C', ROOT, 'status', '--porcelain=v1', '-z'],
                           capture_output=True, text=True, timeout=20)
    if _repo.returncode != 0:
        add('INFO', '版本库', 'git 不可用（未初始化或命令缺失），本次不检查')
    else:
        _paths = [x for x in _repo.stdout.split('\0') if len(x) > 3 and x[2] == ' ']
        _n_dirty = len(_paths)
        _last = subprocess.run(['git', '-C', ROOT, 'log', '-1', '--format=%ct', 'HEAD'],
                               capture_output=True, text=True, timeout=20)
        _ago = ''
        _age_h = None
        if _last.returncode == 0 and _last.stdout.strip():
            _age_h = (time.time() - float(_last.stdout.strip())) / 3600.0
            _ago = f'最近提交 {_age_h * 60:.0f} 分钟前'
        if _n_dirty == 0:
            # 存档脚本挂了的时候工作区恰恰是「干净」的 —— 所以还要看「多久没提交」（S-81）
            from tools import repo_health
            _hb_age = age_min(os.path.join(DATA, '.kb_snapshot.lock'))
            if repo_health.stale(_age_h, heartbeat_age_min=_hb_age):
                add('WARN', '版本库', repo_health.describe(_age_h))
            else:
                _ok = '工作区干净' + (f'（{_ago}）' if _ago else '')
                if _hb_age is not None and _hb_age <= 90:
                    _ok += f'；自动存档 {_hb_age:.0f} 分钟前刚跑过'
                add('OK', '版本库', _ok)
        else:
            _oldest = 0.0
            for _x in _paths[:30]:
                try:
                    _oldest = max(_oldest, time.time() - os.path.getmtime(os.path.join(ROOT, _x[3:])))
                except OSError:
                    pass
            _hours = _oldest / 3600.0
            _detail = (f'{_n_dirty} 个文件改动未提交，最早 {_hours:.1f} 小时前'
                       + (f'；{_ago}' if _ago else '')
                       + ' → 用 ./scripts/kbc.sh "标题" 提交，或等 30 分钟自动存档')
            if _n_dirty > 5 or _hours > 2:
                add('WARN', '版本库', _detail)
            else:
                add('INFO', '版本库', _detail)
except Exception as e:  # noqa: BLE001
    add('INFO', '版本库', f'检查没跑成（{e.__class__.__name__}: {e}）')

if _n_dead:
    add('INFO', '放弃文档', f'{_n_dead} 篇试满次数已放弃 → ./venv/bin/python tools/dead_report.py')

# 大模型调不通是「服务故障」不是「文档失败」，night_worker 不再给它记失败次数；
# 这里就得把话说出来，否则只能等 40 分钟后那条笼统的「没有一篇编译成功」。
_lb = _ns.get('last_batch') or {}
_n_llm_fail = int(_lb.get('llm_fail') or 0)
if _n_in and _n_llm_fail:
    try:
        from datetime import datetime as _dt3
        _llm_recent = (time.time() - _dt3.fromisoformat(str(_ns.get('last_run_at'))).timestamp()) < 70 * 60
    except (TypeError, ValueError):
        _llm_recent = False
    if _llm_recent:
        add('WARN', '大模型连通',
            f'上一批有 {_n_llm_fail} 篇因调不通模型失败（未记失败次数）'
            f' → 查模型服务/网络/API Key：tail -30 logs/night.log')

# ---------- 5.5 自愈链路是否真的能自愈 ----------
# 心跳是在加锁「之前」写的，所以一个被锁挡住的守护照样有新鲜心跳 ——
# 2026-12-05 的事故就是这样：网关进程继承了守护锁的 fd，之后每一轮守护都在
# 加锁处静默 exit 0，心跳照写，doctor 一片 OK，实际自愈已经死了几十分钟。
lock = os.path.join(LOGS, '.guard.lock')


def _lock_free(path):
    """能不能立刻拿到守护锁。拿得到 = 下一轮守护不会被挡住。"""
    import fcntl
    try:
        with open(path, 'a') as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh, fcntl.LOCK_UN)
                return True
            except OSError:
                return False
    except OSError:
        return None


if not os.path.exists(lock):
    add('OK', '自愈锁', '还没有锁文件（下一轮守护会创建）')
else:
    free = _lock_free(lock)
    if free is None:
        add('WARN', '自愈锁', '读不到锁文件')
    elif free:
        add('OK', '自愈锁', '空闲（守护可正常加锁）')
    else:
        try:
            import guard_lock_info
            holder = guard_lock_info._holder(lock)
        except Exception:
            holder = None
        if holder and 'health_guard' in holder:
            add('OK', '自愈锁', f'守护正在跑：{holder}')
        elif holder and '持有者已退出' in holder:
            # 上一轮守护刚结束、或它的子进程刚退出：这是几十毫秒级的空档，
            # 不是自愈失效（2026-12-05 18:03 实测撞到过一次）。稍等再验。
            time.sleep(0.5)
            if _lock_free(lock):
                add('OK', '自愈锁', '空闲（刚有一轮守护结束）')
            else:
                add('FAIL', '自愈锁', f'锁被占且持有者已退出：{holder} → 自愈已失效')
        else:
            add('FAIL', '自愈锁',
                f'被非守护进程占住（{holder or "查不到"}）→ 每一轮守护都会静默跳过，自愈已失效')

# /health 必须「秒回」：它被守护、台账、看板每两分钟各打一次。
# 慢到超过守护超时，就会被当成「服务挂了」去重启（2026-12-05 误报 19 次）。
try:
    t0 = time.time()
    get(WEB + 'health', 8)
    ms = (time.time() - t0) * 1000
    add('OK' if ms < 500 else ('WARN' if ms < 3000 else 'FAIL'), '健康口耗时', f'{ms:.0f} ms')
except Exception as e:
    add('FAIL', '健康口耗时', f'取不到: {e.__class__.__name__}')

# ---------- 5b. 资料可读性（不可读 = 不入库、不进备份，静默丢失）----------
# 2026-12-05 实测：sources/ 里有 30 个文件属主是别的用户（0600），
# 入库时 Errno 13 被记为「失败」，备份时被 rsync 跳过 — 两头都没有人提醒。
# 用户的感受是「我明明放进去了，怎么搜不到」，而体检一切正常。
try:
    src_dir = kb_env.sources_dir()
    bad, seen = [], 0
    cap = 50000
    for dirpath, _dirnames, filenames in os.walk(src_dir):
        for fn in filenames:
            if seen >= cap:
                break
            seen += 1
            p2 = os.path.join(dirpath, fn)
            if not os.access(p2, os.R_OK):
                bad.append(os.path.relpath(p2, src_dir))
        if seen >= cap:
            break
    if bad:
        add('WARN', '资料可读性',
            f'{len(bad)}/{seen} 个文件服务读不了（不会入库、也不会进备份）：'
            + '、'.join(bad[:3]) + ('…' if len(bad) > 3 else '')
            + ' → 改成和服务同一个用户可读')
    else:
        add('OK', '资料可读性', f'{seen} 个文件都可读')
except Exception as e:
    add('INFO', '资料可读性', f'检查跳过: {e.__class__.__name__}')

# ---------- 6. 资源 ----------
try:
    st = os.statvfs(ROOT)
    free_gb = st.f_bavail * st.f_frsize / 1e9
    add('OK' if free_gb > 20 else 'WARN', '磁盘', f'剩余 {free_gb:.1f} GB')
except Exception:
    pass
try:
    with open('/sys/class/thermal/thermal_zone1/temp') as fh:
        t = int(fh.read().strip()) / 1000
    add('OK' if t < int(os.environ.get('KB_COOL_TEMP', 75)) else 'WARN', '温度', f'{t:.0f}°C')
except Exception:
    pass

# ---------- 7. 进度 ----------
st0 = load('bulk_ingest_state.shard0.json', {}) or {}
st1 = load('bulk_ingest_state.shard1.json', {}) or {}
if st0 or st1:
    last = max([x.get('updated_at', '') for x in (st0, st1) if x] or [''])
    ok = sum(int(x.get('run_ok') or 0) for x in (st0, st1) if x)
    # 这两个是「入库分片」的状态文件，不是夜间编译的。分片早就空闲时它们还是几天前的
    # 旧值，体检却照抄成「本轮进度 成功 0 份 | 状态更新 22:30:15」——一行既过时又
    # 容易误读成「夜跑今天一篇没成功」的信息。超过 2 小时没更新就明说它空闲。
    try:
        from datetime import datetime as _dt2
        _age = (time.time() - _dt2.fromisoformat(str(last)).timestamp()) / 60
    except (ValueError, TypeError):
        _age = None
    if _age is not None and _age > 120:
        add('INFO', '入库分片', f'已空闲 {_age / 60:.1f} 小时（最后一次统计共成功 {ok} 份）')
    else:
        add('INFO', '本轮进度', f'成功 {ok} 份 | 状态更新 {last[-8:]}')


# ---------- 7.0 分片心跳 ----------
# 队列要靠夜间无人值守地跑完，最怕「进程还在、其实卡死」：state 文件不再更新，
# 队列一动不动，等到早上才发现白等一夜。单个 10 页扫描件实测要 11 分钟，所以
# 25 分钟没有任何状态更新才算异常（阈值取两倍于最慢单文件，不误报）。
_STALL_MIN = 25
# 2026-12-07 修假警告：分片早就合并成 1 个（env.sh KB_SHARDS=1），
# shard1 的状态文件停在注销那一刻，体检却还在拿它判「卡死」，
# 于是 20 小时不动、天天黄一条。只查当前真正在跑的那几个分片。
for label, st in [('分片1', st0), ('分片2', st1)][:max(1, want)]:
    if not st or st.get('status') != 'running':
        continue
    try:
        from datetime import datetime
        idle_min = (datetime.now()
                    - datetime.fromisoformat(str(st.get('updated_at')))).total_seconds() / 60.0
    except Exception:
        continue
    if idle_min <= _STALL_MIN:
        continue
    if shards == 0:
        # 2026-12-07 11:10 修误报：进程早已退出（被 kill 或崩在 finally 之前），
        # state 文件却停在 status='running'，于是体检天天报「队列会停住」——
        # 而实际入库已 100%、pending 0。进程不在场时这是残留状态，不是卡死。
        add('INFO', label + '心跳',
            '%.0f 分钟前退出时没写终态（进程已不在，属残留状态，不是卡死）'
            % idle_min)
    else:
        add('WARN', label + '心跳',
            '%.0f 分钟没更新状态（卡在 %s），队列会停住'
            % (idle_min, os.path.basename(str(st.get('current_file') or ''))[:40]))


# ---------- 7.1 OCR 队列预计完成时间 ----------
# 为什么要有这一行：队列里几千页扫描件，单看「还剩 235 份」判断不了是今晚能跑完
# 还是要跑一周。按【页】外推而不是按份：1 页发票 65 秒、10 页扫描件 11 分钟，
# 按份外推会把 9 小时说成 4 小时（Q-52 实测）。算法在 tools/ocr_eta.py，这里只接线。
try:
    from tools import ocr_eta as _eta
    q_items = (load('ocr_queue.json', {}) or {}).get('items') or {}
    est = _eta.estimate([st0, st1], q_items,
                        max_pages=int(os.environ.get('RAG_OCR_MAX_PAGES', '10')))
    if est['pending_files'] or est['mode'] == 'empty':
        add('INFO', 'OCR 预计', _eta.describe(est))
except Exception:
    pass


# ---------- 7.2 向量库碎片 ----------
# 每写一份资料 LanceDB 就多一个 fragment 和一份版本；8000+ 份入库后实测攒到
# 118 个活跃碎片、17890 个历史版本，每次检索都打
#   "Table has N small fragments ... Run optimize() to compact fragments."
# ——查询计划要挨个扫小碎片。`./kb.sh compact` 合并一次（145k 行 84 秒）就干净，
# 但没人会主动来跑，所以体检里报出来，超阈值时直接给命令。
try:
    from tools import compact_db as _cdb
    _info = _cdb.measure()
    if _info['files'] or _info['versions']:
        if _cdb.needs_compact(_info):
            add('WARN', '向量库碎片', _info['text'] + '（建议 ./kb.sh compact）')
        else:
            add('OK', '向量库碎片', _info['text'])
except Exception:
    pass

# ---------- 7.3 库里指着已删文件的引用 ----------
# 盘上去重/清理后，向量库、知识页、图谱、夜间台账可能还记着已经不存在的路径，
# 表现是「检索能命中、点开说文档不存在」。这里抽查一遍，别等用户自己撞上。
try:
    import kb_orphans as _orph
    _rels, _names, _by = _orph.disk_index()
    _tbl, _srcs = _orph.vec_sources()
    _gv = [x for x in _srcs if not _orph.on_disk(x, _rels)]
    _kv = [(f, s) for f, s, _n in _orph.kpage_sources() if not _orph.on_disk(s, _rels)]
    _g, _sn = _orph.graph_sources()
    _gg = [k for k, v in _sn.items() if v.get('label') and v['label'] not in _names]
    _total = len(_gv) + len(_kv) + len(_gg)
    if _total:
        add('WARN', '库跟盘不一致',
            '向量库 %d 个来源 / 知识页 %d 页 / 图谱 %d 个节点指向已删文件（跑 ./kb_cleanup.sh --apply）'
            % (len(_gv), len(_kv), len(_gg)))
    else:
        add('OK', '库跟盘一致', f'向量 {len(_srcs)} 个来源、知识页、图谱都对得上盘上文件')
except Exception as e:
    # 以前只打类名就 INFO 跳过：用错解释器（系统 python 没装 lancedb）时这项检查
    # 整年没真正跑过，结论却还是「全部正常」。跑不起来就必须是 WARN 并写清原因。
    add('WARN', '库跟盘一致性',
        f'检查没跑成（{e.__class__.__name__}: {e}）→ 用 ./venv/bin/python doctor.py 重跑')


# ---------- 8. 备份 ----------
# 为什么要有这一行：这台机器只有一块盘（md0 单成员 RAID1），备份和数据在同一块盘上，
# 盘坏了两样一起没；而备份根目录还落在迁移前的旧应用目录（trim.openclaw）里，
# 旧目录一清，所有快照跟着消失。这两件事都不该靠人记得，交给体检一眼看见。
try:
    def _backup_root():
        r = (os.environ.get('KB_BACKUP_ROOT') or '').strip()
        if not r:
            try:
                with open(os.path.join(DATA, '.backup_root'), encoding='utf-8') as f:
                    r = (f.readline() or '').strip()
            except OSError:
                r = ''
        return r or os.path.join(os.path.dirname(DATA), 'kb-backups')

    _broot = _backup_root()
    _snapdir = os.path.join(_broot, 'snapshots')
    _snaps = sorted(n for n in os.listdir(_snapdir)) if os.path.isdir(_snapdir) else []
    if not _snaps:
        add('WARN', '备份', f'{_broot} 下没有快照 → ./kb_backup.sh 跑一次')
    else:
        _last = _snaps[-1]
        try:
            from datetime import datetime as _dtb
            _bh = (time.time() - _dtb.strptime(_last, '%Y%m%d_%H%M%S').timestamp()) / 3600
        except (ValueError, TypeError):
            _bh = None
        _samefs = False
        try:
            _samefs = os.stat(_broot).st_dev == os.stat(ROOT).st_dev
        except OSError:
            pass
        _detail = (f'{len(_snaps)} 份，最近 {_last}' +
                   (f'（{_bh:.0f} 小时前）' if _bh is not None else ''))
        if _bh is not None and _bh > 36:
            add('WARN', '备份', _detail + ' → 超过一天半没备份，查 logs/cron.log 的备份段')
        elif _samefs:
            add('INFO', '备份', _detail + '；⚠ 与数据同一块盘，盘坏了一起没（本机只有一块盘）')
        else:
            add('OK', '备份', _detail)
        if '/trim.openclaw/' in _broot:
            add('WARN', '备份位置', f'{_broot} 还是迁移前的旧应用目录 → 改 data/.backup_root')
except Exception as e:
    add('INFO', '备份', f'检查跳过: {e.__class__.__name__}')


# ---------- 8.1 知识页搁置 ----------
# 「生成不了知识页」的文档没有类别标签，图谱里点进去是空的。搁置现在是「等一周再复查」，
# 但搁置数量必须看得见，不然又会出现「84 篇悄悄躺了一个月」。
try:
    _ns = load('night_state.json', {}) or {}
    _pf_all = _ns.get('page_fail') or {}
    _poll = _ns.get('page_fail_at') or {}
    _cool = int(os.environ.get('RAG_PAGE_RETRY_DAYS', '7')) * 86400
    _held = [p for p, c in _pf_all.items()
             if int(c or 0) >= 2 and time.time() - float(_poll.get(p) or 0) < _cool]
    if _held:
        add('INFO', '知识页搁置', f'{len(_held)} 篇试过两次仍失败，等复查（自动排队，不用管）')
    elif _pf_all:
        add('OK', '知识页搁置', f'{len(_pf_all)} 篇有失败记录，本轮会重试')
    else:
        add('OK', '知识页搁置', '没有生成失败的文档')
except Exception as e:
    add('INFO', '知识页搁置', f'检查跳过: {e.__class__.__name__}')


# ---------- 8.2 分片状态文件残留 ----------
# 12-06 那次分片合并后，shard0/shard1 的 state 停在 status='running'、pid 早没了。
# 体检已经会说「属残留状态」，但文件本身一直不清理，任何人翻 data/ 都会被误导。
try:
    import glob as _g
    _stale = []
    for _f in _g.glob(os.path.join(DATA, 'bulk_ingest_state.shard*.json')):
        _d = load(os.path.basename(_f), {}) or {}
        if _d.get('status') != 'running':
            continue
        _pid = int(_d.get('pid') or 0)
        _alive = bool(_pid) and os.path.isdir('/proc/%d' % _pid)
        if not _alive:
            _stale.append(os.path.basename(_f))
    if _stale:
        add('INFO', '分片状态', f'{len(_stale)} 个状态文件停在 running 但进程已不在（残留，不影响入库）')
except Exception:
    pass


# ---------- 输出 ----------
BRIEF = '--brief' in sys.argv      # cron 用：只打异常行，不刷屏
# 环境变量只为一件事：测试要能指向临时目录，别把假警告写进真台账
WARN_LOG = os.environ.get('KB_DOCTOR_WARN_LOG') or os.path.join(LOGS, 'doctor-warn.log')
WARN_STATE = (os.environ.get('KB_DOCTOR_WARN_STATE')
              or os.path.join(DATA, 'doctor_warn_state.json'))
# 机器可读的「最近一轮结论」：网页的「系统体检」卡片读它（S-78）。
# 为什么不让网页直接跑体检：跑一轮要连十几次本地服务、几秒钟；页面每 30 秒刷一次，
# 而且是多端同时刷。体检由 cron 每 30 分钟跑，页面只读结果，谁也不打谁。
LAST_JSON = os.environ.get('KB_DOCTOR_LAST') or os.path.join(DATA, 'doctor_last.json')

if '--json' in sys.argv:
    print(json.dumps([{'level': lv, 'name': n, 'detail': d} for lv, n, d in rows],
                     ensure_ascii=False, indent=1))
else:
    icon = {'OK': '✓', 'INFO': '·', 'WARN': '!', 'FAIL': '✗'}
    for lv, n, d in rows:
        if BRIEF and lv in ('OK', 'INFO'):
            continue
        print(f'{icon.get(lv, "?")} {n:<14} {d}')
    if BRIEF:
        try:
            from tools import warn_ledger
            _n = len(warn_ledger.record(rows, WARN_LOG, WARN_STATE))
        except Exception as e:  # noqa: BLE001
            _n = 0
            print(f'! 警告台账 出错：{e.__class__.__name__}: {e}')
        if _n:
            print('· 警告台账 +%d 条 -> %s'
                  % (_n, os.path.relpath(WARN_LOG, ROOT) if WARN_LOG.startswith(ROOT)
                     else WARN_LOG))
        try:                    # 给网页看的最近一轮结论（只留非 OK/INFO 的条目）
            _cnt = {}
            for _lv, _, _ in rows:
                _cnt[_lv] = _cnt.get(_lv, 0) + 1
            _payload = {
                'at': int(time.time()),
                'ts': time.strftime('%Y-%m-%d %H:%M:%S'),
                'verdict': 'fail' if _cnt.get('FAIL') else ('warn' if _cnt.get('WARN') else 'ok'),
                'total': len(rows),
                'counts': _cnt,
                'items': [{'level': _lv, 'name': _n2, 'detail': _d}
                          for _lv, _n2, _d in rows if _lv in ('WARN', 'FAIL')],
                'host': os.uname().nodename if hasattr(os, 'uname') else '',
            }
            _tmp = LAST_JSON + '.tmp'
            with open(_tmp, 'w', encoding='utf-8') as _f:
                json.dump(_payload, _f, ensure_ascii=False, indent=1)
            os.replace(_tmp, LAST_JSON)
        except Exception as e:  # noqa: BLE001
            print(f'! 体检结论 写不进去 {LAST_JSON}：{e.__class__.__name__}: {e}')
    fails = [r for r in rows if r[0] == 'FAIL']
    warns = [r for r in rows if r[0] == 'WARN']
    if not BRIEF:
        print()
    if fails:
        print(f'结论: {len(fails)} 项故障需要处理 -> ' + ', '.join(r[1] for r in fails))
    elif warns:
        print(f'结论: 基本正常，{len(warns)} 项警告（不阻塞）')
    else:
        print('结论: 全部正常')

sys.exit(1 if any(r[0] == 'FAIL' for r in rows) else
         (2 if any(r[0] == 'WARN' for r in rows) else 0))
