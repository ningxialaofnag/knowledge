# 由 scripts/extract_kb_core.py 从 rag-stack/ingest_progress.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""入库进度全景（首页进度条 / 外部监控共用）。

为什么单独一个模块：
    - 首页要一条「入库进度」，但它需要三类数据源拼起来：
        1) 文档总量与各状态 → stats.inventory()（自带 30s 缓存，3~4s 冷算）
        2) 后台 bulk_ingest 分片的运行态 → data/bulk_ingest_state.shard*.json
        3) 待办堆 → data/ocr_queue.json、data/failed_docs.json
    - 任何一个直接塞进 /api/stats 都会让那个已经 3s 的接口更重；这里做
      10s 级别的独立缓存，首页轮询不会反复扫 17G 目录。

口径：
    - total / completed / pending 全部取 stats.inventory()，和「文档管理」页
      完全一致，避免首页与 doc 页两个数字打架。
    - failed / ocr_queue 取队列文件里的 count 字段（bulk_ingest 自己维护）。
"""
import glob
import json
import os
import threading
import time

from kb_core import config
from kb_core import rag_utils as ru

DATA_DIR = config.KB_DATA_ROOT
LOG_DIR = config.KB_LOG_DIR

_TTL = 15.0                     # 秒；首页 10s 轮询一次，缓存比它略长才不会每次都重算
_lock = threading.Lock()
_cache = {'ts': 0.0, 'data': None, 'busy': False}


# ---------------------------------------------------------------- 小工具
def _read_json(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _pid_alive(pid):
    """进程还在不在（跨平台；僵尸进程也算死了 —— 它不能再产出进度）。"""
    return ru.pid_alive(pid, reap=True)


def _queue_count(path, field='count', key='items'):
    """队列文件里的条目数。优先读 count 字段，退化为 list 长度。"""
    d = _read_json(path, {})
    if not isinstance(d, dict):
        return 0
    try:
        n = int(d.get(field) or 0)
    except (TypeError, ValueError):
        n = 0
    if n:
        return n
    v = d.get(key)
    if isinstance(v, (list, dict)):
        return len(v)
    return 0


def _find_ingest_procs():
    """扫 /proc 找出真正在跑的 bulk_ingest 进程。

    为什么不能只信状态文件：进程启动后要先预热模型（1~3 分钟），这段时间
    状态文件还是上一次运行留下的（pid 已死），照它显示会误报「已暂停」——
    用户看到的正是「明明在跑却说停了」。这里以真实进程为准。
    """
    out = []
    for d in glob.glob('/proc/[0-9]*'):
        try:
            with open(os.path.join(d, 'cmdline'), 'rb') as f:
                cmd = f.read().replace(b'\x00', b' ').decode('utf-8', 'replace')
        except OSError:
            continue
        if 'bulk_ingest.py' not in cmd:
            continue
        try:
            pid = int(d.rsplit('/', 1)[-1])
        except ValueError:
            continue
        if _pid_alive(pid):
            out.append(pid)
    if out:
        return out
    # macOS/Windows 没有 /proc：用 psutil 做同样的扫描，否则批量入库预热期间
    # 状态文件还没写时会被误报「未运行」。排除自己，避免 -c 探测命令误命中。
    try:
        import psutil
        for proc in psutil.process_iter(['pid', 'cmdline']):
            try:
                if proc.pid == os.getpid():
                    continue
                cmd = ' '.join(proc.info.get('cmdline') or [])
                if 'bulk_ingest.py' in cmd and _pid_alive(proc.pid):
                    out.append(proc.pid)
            except Exception:  # noqa: BLE001 - 单个进程读不到不影响其它
                continue
    except Exception:  # noqa: BLE001
        pass
    return out


# ---------------------------------------------------------------- 运行态
def _shard_states():
    """读所有 bulk_ingest 分片状态文件，过滤掉已经死掉(含僵尸)的进程。"""
    out = []
    # 两种命名都要收：
    #   多分片 → bulk_ingest_state.shard{N}.json
    #   单分片 → bulk_ingest_state.json（无后缀）
    # 曾经只匹配 .shard*，结果单分片跑的进度一条也读不到，页面永远显示「启动中」。
    files = [p for p in glob.glob(os.path.join(DATA_DIR, 'bulk_ingest_state*.json'))
             if not os.path.basename(p).endswith(('.bak', '.tmp'))]
    files.sort()
    for p in files:
        st = _read_json(p, None)
        if not isinstance(st, dict):
            continue
        alive = _pid_alive(st.get('pid'))
        # 进程没了但状态还写着 running：标记成 stale，前端好区分「真在跑」与「残留」
        status = st.get('status') or ''
        if status == 'running' and not alive:
            status = 'stale'
        out.append({
            'shard': st.get('shard'),
            'shards': st.get('shards'),
            'pid': st.get('pid'),
            'alive': alive,
            'status': status,
            'current_file': st.get('current_file') or '',
            'run_done': st.get('run_done') or 0,
            'run_ok': st.get('run_ok') or 0,
            'run_fail': st.get('run_fail') or 0,
            'total_todo': st.get('total_todo') or 0,
            'ocr_pages': st.get('ocr_pages') or 0,
            'temp_c': st.get('temp_c'),
            'cpu_norm_pct': st.get('cpu_norm_pct_last10s'),
            'started_at': st.get('started_at'),
            'updated_at': st.get('updated_at'),
        })
    return out


def _recent_rate(limit_min=90):
    """近 N 分钟入库速度（份/小时）。

    数据源是 bulk_ingest 每 2 分钟写一行的 samples jsonl，里面带 db_sources
    （向量库真实来源数）。取窗口内首尾两点的差除以时间。
    只统计真的在跑的分片，避免拿几天前的残留文件算出假速度。
    """
    files = sorted(glob.glob(os.path.join(LOG_DIR, 'bulk_ingest_samples.shard*.jsonl')))
    if not files:
        single = os.path.join(LOG_DIR, 'bulk_ingest_samples.jsonl')
        files = [single] if os.path.exists(single) else []
    now = time.time()
    first = None          # (ts, sources) 窗口内最早
    last = None           # (ts, sources) 窗口内最新
    n_points = 0          # 窗口内有效采样点数（太少时不报速度，宁缺毋滥）
    for p in files:
        try:
            # 文件可能很大（几 MB），只读尾部 200 行足够覆盖 90 分钟(2min/行)
            with open(p, 'rb') as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                back = min(size, 400 * 1024)
                f.seek(size - back)
                chunk = f.read().decode('utf-8', 'replace')
            lines = [ln for ln in chunk.splitlines() if ln.strip().startswith('{')]
        except OSError:
            continue
        for ln in lines:
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            ts = rec.get('time')
            src = rec.get('db_sources')
            if not ts or not isinstance(src, (int, float)):
                continue
            try:
                t = time.mktime(time.strptime(ts, '%Y-%m-%d %H:%M:%S'))
            except ValueError:
                continue
            if now - t > limit_min * 60:
                continue
            n_points += 1
            if first is None or t < first[0]:
                first = (t, src)
            if last is None or t > last[0]:
                last = (t, src)
    if not first or not last or n_points < 3:
        return None, None
    dt_min = (last[0] - first[0]) / 60.0
    ds = last[1] - first[1]
    if dt_min < 10 or ds <= 0:
        return None, None
    return round(ds / dt_min * 60.0, 1), round(dt_min, 0)


def _compile_state(inv=None):
    """知识编译（文档 → 图谱节点/边）的进度。

    2026-12-11 用户看首页「入库 100% 完成」以为全干完了，实际 `night_state.backlog`
    还有 2064 份没编（图谱只覆盖 3486/5547 ≈ 63%）—— 因为此前全局只有「向量入库」
    一条进度条，编译进度只躺在 night_state.json 里没人看。这里把它一并吐给前端，
    让两条线各自显示，别再让 100% 骗人。

    S-641：fast_compile 旧版只写 compiled、不写 backlog，第一次跑完后 state 里
    没有 backlog 字段，旧 `s.get('backlog') or 0` 把 7/7 算成 100%「已全部编完」。
    现在缺 backlog 时从已算好的 inventory.docs 按 fast_compile 同口径推导剩余候选。
    """
    s = _read_json(os.path.join(DATA_DIR, 'night_state.json'), {}) or {}
    compiled = len(s.get('compiled') or [])
    if 'backlog' not in s and inv is not None:
        # 口径对齐 fast_compile.candidates：.docx/.pdf/.xlsx/.pptx、非 0 字节、
        # 未编译、失败次数 < 3。用 inventory 已扫描好的 docs，不再二次 walk。
        try:
            from kb_core.knowledge import docroots
            att = s.get('failed_attempts') or {}
            exts = ('.docx', '.doc', '.pdf', '.pptx', '.ppt', '.xlsx', '.xls',
                    '.wps', '.md', '.markdown', '.txt', '.csv', '.html', '.htm')
            n = 0
            for d in inv.get('docs') or []:
                if ('.' + str(d.get('ext') or '').lower()) not in exts:
                    continue
                if not d.get('size') or d.get('compiled'):
                    continue
                p = docroots.abs_of(d.get('path') or '')
                if int(att.get(p, 0) or 0) >= 3:
                    continue
                n += 1
            backlog = n
        except Exception:  # noqa: BLE001 - 进度推不出来不能拖垮首页
            backlog = 0
    else:
        backlog = int(s.get('backlog') or 0)
    dead = int(s.get('dead') or 0)
    total = compiled + backlog + dead
    running, current, ok_n, fail_n = False, '', 0, 0
    done_now = total_now = 0
    try:
        with open(os.path.join(DATA_DIR, '.night.heartbeat'), encoding='utf-8') as f:
            raw = f.read().strip()
        _ts, msg = (raw.split(' ', 1) + [''])[:2]
        if time.time() - float(_ts) < 300:      # 5 分钟内有心跳才算在跑
            running = True
            current = msg.strip()
            # 心跳格式："3/30 ok=0 fail=3" —— 第一段是本批进度，解析成人话再给前端，
            # 直接把 ok=0 fail=3 甩给用户，等于让他读日志。
            parts = msg.split()
            if parts and '/' in parts[0]:
                a, b = parts[0].split('/', 1)
                if a.isdigit() and b.isdigit():
                    done_now, total_now = int(a), int(b)
            for tok, dst in (('ok=', 'ok_n'), ('fail=', 'fail_n')):
                if tok in msg:
                    try:
                        v = int(msg.split(tok, 1)[1].split(' ', 1)[0])
                    except (ValueError, IndexError):
                        v = 0
                    if dst == 'ok_n':
                        ok_n = v
                    else:
                        fail_n = v
    except (OSError, ValueError):
        pass
    pct = round(compiled / total * 100.0, 2) if total else 100.0
    if backlog and pct >= 100.0:               # 还有积压就绝不给 100%，四舍五入会骗人
        pct = 99.9                              # 前端 toFixed(1)：99.99 会显示成 100.0
    return {
        'compiled': compiled,
        'backlog': backlog,
        'dead': dead,
        'total': total,
        'percent': pct,
        'running': running,
        'current': current,
        'done_now': done_now,
        'total_now': total_now,
        'ok_now': ok_n,
        'fail_now': fail_n,
        'last_ok_at': s.get('last_ok_at') or '',
        'last_run_at': s.get('last_run_at') or '',
    }


def _eta_min(remaining, rate_per_hour):
    if not remaining or not rate_per_hour or rate_per_hour <= 0:
        return None
    return int(round(remaining / rate_per_hour * 60.0))


def _rate_from_live(live):
    """运行中分片本轮的平均速度（份/小时）。

    优先用这个而不是采样文件的 db_sources 差分：后者在进程重启/切换分片时
    会跳变（实测算出过 111 份/小时这种明显不合理的数），而 run_ok 是进程
    自己数的已完成份数，配合 started_at 就是真实吞吐。
    """
    ok = 0
    earliest = None
    for s in live:
        ok += int(s.get('run_ok') or 0)
        st = s.get('started_at')
        if not st:
            continue
        try:
            t = time.mktime(time.strptime(st, '%Y-%m-%dT%H:%M:%S'))
        except (ValueError, TypeError):
            continue
        if earliest is None or t < earliest:
            earliest = t
    if ok <= 0 or earliest is None:
        return None
    hours = (time.time() - earliest) / 3600.0
    if hours < 0.1:          # 不到 6 分钟不报速度，避免刚启动就给出离谱值
        return None
    return round(ok / hours, 1)


# ---------------------------------------------------------------- 主入口
def snapshot(force=False):
    """入库进度快照（带缓存，线程安全）。

    返回 dict；异常时返回 {'ok': False, 'error': ...}，前端降级显示为「进度不可用」，
    绝不因为进度条挂了把首页带崩。
    """
    now = time.time()
    with _lock:
        if not force and _cache['data'] is not None and now - _cache['ts'] < _TTL:
            return _cache['data']

    try:
        from kb_core import stats
        inv = stats.inventory(force=force)
        counts = dict(inv.get('counts') or {})
        total = int(inv.get('total') or 0)
        completed = int(counts.get('completed') or 0)
        pending = int(counts.get('pending') or 0)
        processing = int(counts.get('processing') or 0)

        failed = _queue_count(os.path.join(DATA_DIR, 'failed_docs.json'),
                              field='count', key='failed')
        ocrq = _queue_count(os.path.join(DATA_DIR, 'ocr_queue.json'),
                            field='count', key='items')

        shards = _shard_states()
        live = [s for s in shards if s['alive'] and s['status'] == 'running']
        # 状态文件会落后于真实进程：进程刚起时要预热模型（1~3 分钟）才写 state，
        # 这期间不能显示「已暂停」—— 用户会以为没跑。以真实进程为准。
        procs = _find_ingest_procs() if not live else []
        running = bool(live) or bool(procs)
        starting = bool(procs) and not live

        # 正在处理的文件：优先取活着的、最近更新的那个分片
        cur, cur_shard = '', None
        for s in sorted(live, key=lambda x: x.get('updated_at') or '', reverse=True):
            if s.get('current_file'):
                cur, cur_shard = s['current_file'], s.get('shard')
                break
        temps = [s['temp_c'] for s in live if isinstance(s.get('temp_c'), (int, float))]
        cpus = [s['cpu_norm_pct'] for s in live
                if isinstance(s.get('cpu_norm_pct'), (int, float))]

        # 只信进程自报的 run_ok/运行时长。
        # 不退回采样文件的 db_sources 差分：重启、分片切换都会让它跳变，
        # 实测给出过 111 份/小时（真实约 3 份/小时）—— 宁可显示「启动中」也不给假数。
        rate = _rate_from_live(live)
        rate_window = None
        # 剩余 = 待编译 + OCR 队列里还没入的（OCR 队列可能和 pending 有重叠，
        # 所以取两者较大值，宁可 eta 保守一点）
        remaining = max(pending, ocrq) + processing
        percent = round(completed / total * 100.0, 2) if total else 0.0
        # 还有没处理完的就不许显示 100%：前端 toFixed(1) 会把 99.98 四舍五入成 "100.0"，
        # 用户看到的就是「明明没动却说 100%」（2026-12-11 的实际投诉）。
        if (pending or processing) and percent >= 100.0:
            percent = 99.9
        cs = _compile_state(inv)

        data = {
            'ok': True,
            'total': total,
            'completed': completed,
            'pending': pending,
            'processing': processing,
            'finished': (not running) and pending == 0 and processing == 0,
            'failed': failed,
            'ocr_queue': ocrq,
            'percent': percent,
            'running': running,
            'starting': starting,
            'current_file': cur,
            'current_shard': cur_shard,
            'shards': shards,
            'temp_c': max(temps) if temps else None,
            'cpu_norm_pct': round(sum(cpus), 1) if cpus else None,
            'rate_per_hour': rate,
            'rate_window_min': rate_window,
            'eta_min': _eta_min(remaining, rate),
            'remaining': remaining,
            'compile': cs,
            'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'age_s': 0,
        }
        with _lock:
            _cache.update({'ts': now, 'data': data})
        return data
    except Exception as e:                     # 进度条永远不能把首页带崩
        try:
            from kb_core import rag_utils as ru
            ru.log.exception('入库进度计算失败')
        except Exception:
            pass
        return {'ok': False, 'error': str(e)[:200],
                'generated_at': time.strftime('%Y-%m-%d %H:%M:%S')}


def summary_line():
    """一行文字版进度，给 doctor / CLI 用。"""
    s = snapshot()
    if not s.get('ok'):
        return f"入库进度不可用: {s.get('error')}"
    eta = s.get('eta_min')
    eta_txt = f"，预计还需 {eta//60} 小时 {eta%60} 分" if eta else ""
    run_txt = '正在入库' if s['running'] else ('已完成' if s['finished'] else '已暂停')
    return (f"{run_txt} {s['completed']}/{s['total']} ({s['percent']}%)，"
            f"待处理 {s['pending']}，OCR 队列 {s['ocr_queue']}，失败 {s['failed']}{eta_txt}")


if __name__ == '__main__':
    print(json.dumps(snapshot(force=True), ensure_ascii=False, indent=1))
    print()
    print(summary_line())
