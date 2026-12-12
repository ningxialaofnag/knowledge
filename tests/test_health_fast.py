#!/usr/bin/env python3
"""tests/test_health_fast.py — 健康口「不许变慢」与守护「不许误重启」的回归测试。

为什么单独立这一组：
  /health 被守护脚本、稳定性台账、看板每两分钟各打一次。它以前每次都走
  `tbl.to_pandas()`（13 万行、每行 1024 维向量），冷缓存实测 2-4.6 秒；
  守护的超时是 5 秒 → 2026-12-05 一天误报 19 次「主站无响应」，
  每次都白跑一遍 run_app.sh，真故障会被这些噪音淹没。

钉住四件事：
  1. wiki.stats() 只扫需要的列，绝不 materialize 整表
  2. count_rows 不可用时有兜底，结果不能错
  3. 索引统计再慢，/health 也必须秒回（读后台快照，不碰 LanceDB）
  4. health_guard 连续 2 次失败才重启；进程刚起 120s 内只告警不重启

跑法：./venv/bin/python tests/test_health_fast.py
"""
import io
import json
import os
import shutil
import re
import subprocess
import sys
import tempfile
import time

# 守护真重启时会抄一份故障现场（tools/incident.py）。测试里每次重启都往
# data/stability/incidents 写，会被报表当成「真故障现场」——所以进程级的默认
# 出口先指到临时目录，任何子进程（包括直接调 health_guard.sh 的那几个）都受影响。
os.environ.setdefault('RAG_INCIDENT_DIR',
                      os.path.join(tempfile.mkdtemp(prefix='guard-inc-'), 'inc'))
os.environ.setdefault('KB_HEALTH_URL', 'http://127.0.0.1:9/health')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PASS = FAIL = 0
FAILED = []


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ✓ %s' % name)
    else:
        FAIL += 1
        FAILED.append(name)
        print('  ✗ %s  %s' % (name, detail))


# --------------------------------------------------------------------------
# 假表：只实现 stats() 需要的接口，to_pandas 一被调用就炸
# --------------------------------------------------------------------------
class FakeCol:
    def __init__(self, vals):
        self.vals = vals

    def to_pylist(self):
        return list(self.vals)


class FakeArrow:
    def __init__(self, vals):
        self.vals = vals

    def column(self, name):
        assert name == 'source', name
        return FakeCol(self.vals)


class FakeSearch:
    def select(self, cols):
        self.cols = list(cols)
        return self

    def limit(self, n):
        return self

    def to_arrow(self):
        return FakeArrow(self.owner.sources)


class FakeTbl:
    def __init__(self, sources, explode_pandas=True, count_rows_ok=True):
        self.sources = sources
        self.explode_pandas = explode_pandas
        self.count_rows_ok = count_rows_ok
        self.calls = []

    def count_rows(self):
        self.calls.append('count_rows')
        if not self.count_rows_ok:
            raise RuntimeError('no count_rows')
        return len(self.sources)

    def search(self):
        self.calls.append('search')
        s = FakeSearch()
        s.owner = self
        return s

    def to_pandas(self):
        self.calls.append('to_pandas')
        if self.explode_pandas:
            raise AssertionError('stats() 不该 materialize 整表')
        import pandas as pd
        return pd.DataFrame({'source': self.sources})


class FakeDb:
    def __init__(self, tbl):
        self.tbl = tbl

    def table_names(self):
        return ['memory_wiki']

    def open_table(self, name):
        return self.tbl


def test_stats_cheap():
    print('\n[1] wiki.stats() 不 materialize 整表')
    import wiki_engine as wiki

    tbl = FakeTbl(['a.docx', 'b.docx', 'a.docx'])
    old_get_db, old_table_name = wiki.get_db, wiki.table_name
    wiki.get_db = lambda: FakeDb(tbl)
    wiki.table_name = lambda: 'memory_wiki'
    wiki._invalidate_stats()
    try:
        data = wiki.stats(fresh=True)
    finally:
        wiki.get_db, wiki.table_name = old_get_db, old_table_name
        wiki._invalidate_stats()
    check('走了 count_rows 而不是 to_pandas',
          'count_rows' in tbl.calls and 'to_pandas' not in tbl.calls, str(tbl.calls))
    check('chunks 正确', data['chunks'] == 3, str(data))
    check('sources 去重正确', data['sources'] == 2, str(data))
    check('source_list 保持旧形状', data['source_list'] == ['a.docx', 'b.docx'], str(data))


def test_stats_fallback():
    print('\n[2] count_rows 不可用时退回旧路径，结果仍正确')
    import wiki_engine as wiki

    tbl = FakeTbl(['x.pdf', 'y.pdf'], explode_pandas=False, count_rows_ok=False)
    old_get_db, old_table_name = wiki.get_db, wiki.table_name
    wiki.get_db = lambda: FakeDb(tbl)
    wiki.table_name = lambda: 'memory_wiki'
    wiki._invalidate_stats()
    try:
        data = wiki.stats(fresh=True)
    finally:
        wiki.get_db, wiki.table_name = old_get_db, old_table_name
        wiki._invalidate_stats()
    check('退回 to_pandas（只在不支持时）', 'to_pandas' in tbl.calls, str(tbl.calls))
    check('chunks 仍正确', data['chunks'] == 2, str(data))
    check('sources 仍正确', data['sources'] == 2, str(data))


def test_sources_match_real_table():
    print('\n[3] 只扫 source 一列的结果 = 整表去重（真表上对账）')
    import wiki_engine as wiki

    try:
        db = wiki.get_db()
        if wiki.table_name() not in db.table_names():
            print('  - 跳过：本机没有索引表')
            return
        tbl = db.open_table(wiki.table_name())
        fast = sorted(set(wiki._scan_sources(tbl)))
        df = tbl.to_pandas()
        slow = sorted(df['source'].dropna().unique().tolist())
        check('与整表去重完全一致（%d 个来源）' % len(slow), fast == slow,
              'fast=%d slow=%d' % (len(fast), len(slow)))
    except Exception as e:                              # noqa: BLE001
        check('真表对账可执行', False, repr(e))


def test_health_fast():
    print('\n[4] 索引统计再慢，/health 也秒回')
    import app as flask_app

    slow_called = {'n': 0}
    real_stats, real_graph = flask_app.wiki.stats, flask_app.get_graph

    def slow_stats(*a, **kw):
        slow_called['n'] += 1
        time.sleep(2.0)
        return {'sources': 7865, 'chunks': 129338, 'source_list': []}

    def slow_graph():
        time.sleep(1.0)
        return {'nodes': {'a': {}}, 'edges': []}

    flask_app.wiki.stats = slow_stats
    flask_app.get_graph = slow_graph
    try:
        # 预热一次快照（首次请求允许慢，之后就只读快照）
        with flask_app.app.test_client() as c:
            t0 = time.time()
            r = c.get('/health')
            first = time.time() - t0
            first_body = json.loads(r.data.decode())
            # ADR-66: 预热期不阻塞。第一次请求只回 warming（统计值为 null），
            # 真正的采集交给后台刷新线程；等它把 slow_stats(2s)+slow_graph(1s)
            # 跑完，第二份才有统计值可读。
            time.sleep(3.4)
            t0 = time.time()
            r2 = c.get('/health')
            second = time.time() - t0
        body = json.loads(r2.data.decode())
    finally:
        flask_app.wiki.stats, flask_app.get_graph = real_stats, real_graph

    check('/health 返回 200', r2.status_code == 200, str(r2.status_code))
    check('status=ok', body.get('status') == 'ok', str(body))
    check('预热期秒回 warming 而不是去查索引', first_body.get('warming') is True, str(first_body))
    check('热路径 < 100ms（实测 %.1fms）' % (second * 1000), second < 0.1, '%.3fs' % second)
    check('冷路径也在 5s 内（实测 %.2fs）' % first, first < 5.0, '%.3fs' % first)
    check('统计值来自快照', body.get('docs') == 7865 and body.get('chunks') == 129338, str(body))
    check('带 stats_age_s（可看出数据新旧）', isinstance(body.get('stats_age_s'), float), str(body))
    check('RSS 是现算的', isinstance(body.get('rss_mb'), int), str(body))
    # 旧版解析兼容：stability.py / health_guard.sh 用正则从 JSON 里抠这些字段
    raw = r2.data.decode()
    for key in ('docs', 'chunks', 'nodes', 'edges', 'rss_mb', 'uptime_s'):
        m = re.search(r'"%s":\s*(-?[0-9.]+)' % key, raw)
        check('正则能抠出 %s' % key, bool(m), raw[:160])


def _run_guard(env):
    """跑 health_guard.sh 的第 1 段（只验主站守护），返回 (stdout+log, 退出码)。"""
    log = env.pop('_LOG')
    # 现场目录指到临时目录：守护真重启时会抄一份 app.log/dmesg，
    # 测试绝不能写进 data/stability/incidents（那会被报表当成真故障现场）。
    env.setdefault('RAG_INCIDENT_DIR', os.path.join(tempfile.mkdtemp(prefix='guard-inc-'), 'inc'))
    # 数据目录也指到临时目录：守护会数 data/agent/.runs 里「正在跑的对话轮次」，
    # 真实环境里有人正在跑长文档时，这个测试就会误判成「守护没重启」。
    # 测试依赖线上状态＝随机失败，这条就是被一个 18:48 的残留标记咬出来的。
    tmpdata = os.path.join(tempfile.mkdtemp(prefix='guard-data-'), 'data')
    env.setdefault('KB_DATA_DIR', tmpdata)
    env.setdefault('RAG_DATA_DIR', tmpdata)
    e = dict(os.environ)
    e.update({k: str(v) for k, v in env.items()})
    e['RAG_GUARD_ONLY_WEB'] = '1'
    p = subprocess.run(['bash', os.path.join(ROOT, 'health_guard.sh')],
                       cwd=ROOT, env=e, capture_output=True, text=True, timeout=120)
    return p.returncode, (p.stdout + p.stderr), (open(log).read() if os.path.exists(log) else '')


def test_guard_two_strikes():
    print('\n[5] 守护：连续 2 次失败才重启，且「启动中」不重启')
    import atexit
    tmp = tempfile.mkdtemp(prefix='guard-')
    log = os.path.join(tmp, 'guard.log')
    fail_file = os.path.join(tmp, 'fail.count')
    pidfile = os.path.join(tmp, 'app.pid')
    # 指到一个没人监听的端口，构造「探活失败」；同时把重启命令换成 no-op，
    # 绝不能因为跑测试把真服务重启了。
    inc_root = os.path.join(tmp, 'incidents')
    fake_logs = os.path.join(tmp, 'logs')
    os.makedirs(fake_logs)
    open(os.path.join(fake_logs, 'app.log'), 'w').write('boom: Traceback (most recent call last)\n')
    base = {'RAG_WEB_URL': 'http://127.0.0.1:9/health', 'RAG_WEB_TIMEOUT': '1',
            'RAG_WEB_FAIL_FILE': fail_file, 'RAG_WEB_PIDFILE': pidfile,
            'RAG_WEB_RESTART_CMD': 'true', 'RAG_GUARD_LOG': log, '_LOG': log,
            'RAG_INCIDENT_DIR': inc_root, 'RAG_LOG_DIR': fake_logs,
            'RAG_STAB_DIR': os.path.join(tmp, 'stability'),
            'KB_HEALTH_URL': 'http://127.0.0.1:9/health'}

    # 第一次失败：只计数、不重启
    rc1, out1, log1 = _run_guard(dict(base))
    check('第 1 次失败退出码 0', rc1 == 0, out1[:120])
    check('第 1 次失败写了计数 1', open(fail_file).read().strip() == '1',
          open(fail_file).read() if os.path.exists(fail_file) else '缺失')
    check('第 1 次失败不重启', '重启 app.py' not in log1, log1[-200:])
    check('第 1 次失败说清「下一轮仍失败才重启」', '下一轮仍失败才重启' in log1, log1[-200:])

    # 第二次失败：重启（no-op）
    rc2, out2, log2 = _run_guard(dict(base))
    check('第 2 次失败触发重启', '连续 2 次无响应' in log2 and '重启 app.py' in log2, log2[-200:])
    check('重启成功后清掉计数', not os.path.exists(fail_file), '计数残留')
    dirs = sorted(os.listdir(inc_root)) if os.path.isdir(inc_root) else []
    check('重启前抄了一份故障现场', len(dirs) == 1, str(dirs))
    if dirs:
        meta = json.load(open(os.path.join(inc_root, dirs[0], 'meta.json')))
        check('现场记了原因与失败次数',
              meta.get('reason') == 'web-unresponsive' and meta.get('fails') == 2,
              str(meta)[:200])
        check('现场留了 app.log 尾部（traceback 就在这）',
              'Traceback' in open(os.path.join(inc_root, dirs[0], 'app.log.tail')).read())
    check('恢复日志带 pid 与已运行秒数', '已恢复 pid=' in log2, log2[-200:])

    # 进程刚起 120s 内：即使失败也不重启
    fifo = subprocess.Popen(['sleep', '300'])
    atexit.register(fifo.kill)
    open(pidfile, 'w').write(str(fifo.pid))
    log3_path = os.path.join(tmp, 'guard-starting.log')
    srv3 = dict(base)
    srv3['RAG_GUARD_LOG'] = log3_path
    srv3['_LOG'] = log3_path
    rc3, out3, log3 = _run_guard(srv3)
    check('启动中不算故障（日志有「判定为启动中」）', '判定为启动中' in log3, log3[-240:])
    check('启动中不重启', '重启 app.py' not in log3, log3[-240:])
    fifo.kill()

    # 探活正常：清掉残留计数
    open(fail_file, 'w').write('3')
    # 起一个真会回 ok 的假健康口
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ok_env = dict(base)
    ok_env['RAG_WEB_URL'] = 'http://127.0.0.1:%d/health' % srv.server_address[1]
    ok_env['_LOG'] = log
    rc4, out4, log4 = _run_guard(ok_env)
    srv.shutdown()
    check('探活成功就清计数', not os.path.exists(fail_file), '计数残留')


def test_lock_leak():
    print('\n[6] 守护锁不许被子进程继承（否则自愈会静默失效）')
    tmp = tempfile.mkdtemp(prefix='lock-')
    keep = []

    def spawn(pattern, lockf):
        """按 pattern 起一个会继承 fd 9 的后台进程，返回它的 pid。"""
        pidfile = os.path.join(tmp, 'pid')
        subprocess.run(['bash', '-c',
                        'exec 9>"%s"; flock -n 9; %s & echo $! > "%s"' % (lockf, pattern, pidfile)],
                       check=True)
        time.sleep(0.3)
        pid = int(open(pidfile).read().strip())
        keep.append(pid)
        return pid

    def lock_free(lockf):
        return subprocess.run(['bash', '-c', 'flock -n "%s" -c true' % lockf]).returncode == 0

    # 旧写法：sleep 继承了 fd 9，父 shell 退出后锁仍被占 —— 就是线上那次事故
    buggy = os.path.join(tmp, 'buggy.lock')
    spawn('sleep 30', buggy)
    check('旧写法确实会把锁留给子进程（复现事故）', not lock_free(buggy))

    import guard_lock_info
    holder = guard_lock_info._holder(buggy)
    check('能看出「是谁占着锁」', bool(holder) and ('已退出' in (holder or '') or 'sleep' in (holder or '')),
          str(holder))

    # 新写法：子进程启动时关掉 fd 9，锁立即释放
    fixed = os.path.join(tmp, 'fixed.lock')
    spawn('sleep 30 9>&-', fixed)
    check('关掉 fd 9 后锁立即释放', lock_free(fixed), '锁仍被占')

    # 锁被非守护进程占住时，守护要写 [ALERT] 而不是静默跳过
    log = os.path.join(tmp, 'guard.log')
    env = dict(os.environ)
    env.update({'RAG_GUARD_ONLY_WEB': '1', 'RAG_GUARD_LOG': log,
                'RAG_GUARD_LOCK': buggy, 'RAG_WEB_URL': 'http://127.0.0.1:9/health',
                'RAG_WEB_TIMEOUT': '1'})
    subprocess.run(['bash', os.path.join(ROOT, 'health_guard.sh')], cwd=ROOT, env=env,
                   capture_output=True, text=True, timeout=120)
    text = open(log).read() if os.path.exists(log) else ''
    check('锁被非守护进程占住时写 ALERT（可见，而不是静默）',
          '[ALERT] 守护锁被非守护进程占住' in text, text[-200:])
    check('ALERT 里带上持有者', ('锁被其子进程继承' in text) or ('sleep' in text), text[-200:])

    for pid in keep:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def test_lock_diagnosis():
    """锁被占时要能指名「还活着的那个人」，而不是只说「查不到」。

    2026-12-05 18:03 真实撞到过一次：doctor 报「3377016（已退出或不可读）」，
    可那个 pid 早就没了 —— 光看 /proc/locks 永远只能得到这个答案。
    真正占着锁的是继承了 fd 的子进程，必须按 fd 反查才找得到。
    """
    print('\n[7] 锁持有者诊断：能指名还活着的那个人')
    tmp = tempfile.mkdtemp(prefix='lockdiag-')
    lockf = os.path.join(tmp, 'x.lock')
    import guard_lock_info

    # B) 创建者已经退出、子进程继承着 fd（线上那次事故的形态）
    pidfile = os.path.join(tmp, 'pid')
    subprocess.run(['bash', '-c',
                    'exec 9>"%s"; flock -n 9; sleep 20 & echo $! > "%s"' % (lockf, pidfile)],
                   check=True)
    time.sleep(0.5)
    pid = int(open(pidfile).read().strip())
    h = guard_lock_info._holder(lockf)
    check('创建者已退出时，按 fd 找到真正的持有者', bool(h) and str(pid) in (h or ''), str(h))
    check('持有者信息里带命令行', 'sleep' in (h or ''), str(h))
    check('标明这是 fd 继承来的', 'fd 继承' in (h or ''), str(h))
    try:
        os.kill(pid, 9)
    except OSError:
        pass
    time.sleep(0.4)
    check('释放后查不到持有者', guard_lock_info._holder(lockf) is None,
          str(guard_lock_info._holder(lockf)))

    # A) 创建锁的进程还活着，而且它自己就是 /proc/locks 里记的那个人
    p2 = subprocess.Popen([sys.executable, '-c',
                           'import fcntl,time,sys\n'
                           'f=open(sys.argv[1],"a")\n'
                           'fcntl.flock(f, fcntl.LOCK_EX)\n'
                           'time.sleep(20)\n', lockf])
    time.sleep(0.6)
    h2 = guard_lock_info._holder(lockf)
    check('创建者还活着时直接报出它（不用绕 fd 反查）',
          bool(h2) and str(p2.pid) in (h2 or '') and 'fd 继承' not in (h2 or ''), str(h2))
    # 同一个文件被两个进程开着时必须指出主犯（创建者/真持有者优先）
    p3 = subprocess.Popen(['bash', '-c', 'exec 9>"%s"; flock -n 9 || true' % lockf])
    time.sleep(0.4)
    h3 = guard_lock_info._holder(lockf)
    check('多个进程开着同一把锁时仍能报出主犯', bool(h3), str(h3))
    for p in (p2, p3):
        p.kill()
        p.wait()
    time.sleep(0.3)

    # C) 守护脚本里任何「会起子进程」的调用都必须关掉 fd 9 ——
    #    这一条是给以后加代码的人上的保险：漏一个，自愈就会静默失效。
    src = open(os.path.join(ROOT, 'health_guard.sh')).read()
    long_lived = ('log_rotate.py', 'kb_gateway_start.sh', 'channels/watchdog.py',
                  'run_app.sh', 'restart_app.sh', 'api_server.py', 'kb_gateway.py',
                  'setsid ', 'nohup ')
    bad = []
    for i, line in enumerate(src.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        # 纯赋值（如 WEB_RESTART_CMD="...run_app.sh"）和 pkill 不是「起进程」
        if re.match(r'^[A-Za-z_][A-Za-z0-9_]*=', s) or s.startswith('pkill'):
            continue
        if any(m in s for m in long_lived) and '9>&-' not in s:
            bad.append('%d: %s' % (i, s))
    check('起子进程的每一行都关了 fd 9（漏一个锁就会被继承）', not bad, '; '.join(bad))


def _run_guard_full(env):
    """跑完整的 health_guard.sh（不设 ONLY_WEB），用于验第 5 段的采样日志。"""
    e = {k: str(v) for k, v in env.items() if k != '_LOG'}
    p = subprocess.run(['bash', os.path.join(ROOT, 'health_guard.sh')],
                       cwd=ROOT, env={**os.environ, **e},
                       capture_output=True, text=True, timeout=120)
    return p.returncode, (p.stdout + p.stderr)


def test_sample_log_semantics():
    """采样日志是 T4.2「断线原因」的材料：启动中写成 [DOWN] 会把每次升级算成断线。"""
    print('\n[8] 采样日志：启动中记 [START]，真失败才记 [DOWN]')
    tmp = tempfile.mkdtemp(prefix='samplelog-')
    stab = os.path.join(tmp, 'stability.log')
    log = os.path.join(tmp, 'guard.log')
    pidfile = os.path.join(tmp, 'app.pid')
    base = {'RAG_WEB_URL': 'http://127.0.0.1:9/health', 'RAG_WEB_TIMEOUT': '1',
            'RAG_WEB_FAIL_FILE': os.path.join(tmp, 'f.count'),
            'RAG_WEB_PIDFILE': pidfile, 'RAG_WEB_RESTART_CMD': 'true',
            'RAG_GUARD_LOG': log, 'RAG_STAB_LOG': stab,
            'RAG_GUARD_SKIP_DAEMONS': '1'}

    young = subprocess.Popen(['sleep', '120'])
    try:
        open(pidfile, 'w').write(str(young.pid))
        rc, out = _run_guard_full(dict(base))
        text = open(stab).read() if os.path.exists(stab) else ''
        check('进程刚起时记 [START]', '[START]' in text, out[-200:] + ' | ' + text[-200:])
        check('进程刚起时绝不记 [DOWN]', '[DOWN]' not in text, text[-200:])

        # 进程跑了很久才失联 → 真断线，必须记 [DOWN]
        if os.path.exists(stab):
            os.remove(stab)
        open(pidfile, 'w').write('1')          # PID 1 一定「跑很久了」
        rc, out = _run_guard_full(dict(base))
        text = open(stab).read() if os.path.exists(stab) else ''
        check('真断线才记 [DOWN]', '[DOWN]' in text, out[-200:] + ' | ' + text[-200:])
        check('真断线时不记 [START]', '[START]' not in text, text[-200:])
    finally:
        young.kill()


def test_ledger_stale_alert():
    """量具自检：台账停更时守护要喊，恢复后要闭嘴。

    T4.2 的 14 天结论全押在 data/stability 的采样点上。cron 里那条 --sample
    一旦失效，它不写日志、不报错，报表还照样说「漏采 0 次」—— 所以由守护
    每轮看一眼最新样本文件的 mtime，停更 30 分钟就写 [ALERT]。
    """
    print('\n[9] 台账停更：守护要写 [ALERT]，且 30 分钟内只写一条')
    tmp = tempfile.mkdtemp(prefix='ledger-')
    stabdir = os.path.join(tmp, 'stability')
    os.makedirs(stabdir)
    ledger = os.path.join(stabdir, '2026-12.jsonl')
    open(ledger, 'w').write('{}\n')
    old = time.time() - 3 * 3600
    os.utime(ledger, (old, old))
    stab = os.path.join(tmp, 'stability.log')
    base = {'RAG_WEB_URL': 'http://127.0.0.1:9/health', 'RAG_WEB_TIMEOUT': '1',
            'RAG_WEB_FAIL_FILE': os.path.join(tmp, 'f.count'),
            'RAG_WEB_PIDFILE': os.path.join(tmp, 'none.pid'),
            'RAG_WEB_RESTART_CMD': 'true',
            'RAG_GUARD_LOG': os.path.join(tmp, 'guard.log'),
            'RAG_STAB_LOG': stab, 'RAG_STAB_DIR': stabdir,
            'RAG_STAB_STALE_WARN': os.path.join(tmp, '.stale.warn'),
            'RAG_INCIDENT_DIR': os.path.join(stabdir, 'incidents'),
            'RAG_GUARD_SKIP_DAEMONS': '1'}

    def stab_text():
        return open(stab).read() if os.path.exists(stab) else ''

    try:
        _run_guard_full(dict(base))
        text = stab_text()
        alerts = [l for l in text.splitlines() if '采样台账停更' in l]
        check('停更 3 小时：写一条告警', len(alerts) == 1, text[-300:])
        check('告警写明停更时长', '180 分钟' in text, text[-300:])
        check('告警指向 cron', 'crontab' in text, text[-300:])

        # 现场功能的上线标记：守护第一次跑就写下，报表靠它区分
        # 「上线前没现场是必然」和「上线后没现场要查」。
        since_f = os.path.join(stabdir, 'incidents', '.enabled_since')
        check('守护写下现场功能上线标记', os.path.exists(since_f), since_f)
        first = open(since_f).read().strip() if os.path.exists(since_f) else ''
        check('标记是数字时间戳', first.isdigit() and abs(int(first or 0) - time.time()) < 300,
              first)

        _run_guard_full(dict(base))
        check('再跑一轮不会改写上线标记',
              open(since_f).read().strip() == first, open(since_f).read().strip())
        check('再跑一轮：节流，不重复刷',
              len([l for l in stab_text().splitlines() if '采样台账停更' in l]) == 1,
              stab_text()[-300:])

        # 恢复进点：不再告警，节流标记也清掉
        os.utime(ledger, None)
        _run_guard_full(dict(base))
        check('恢复进点后不再告警',
              len([l for l in stab_text().splitlines() if '采样台账停更' in l]) == 1,
              stab_text()[-300:])
        check('恢复后清掉节流标记',
              not os.path.exists(os.path.join(tmp, '.stale.warn')))

        # 根本没有台账目录：也要喊（这时 T4.2 压根没在采）
        empty = os.path.join(tmp, 'nodir')
        env2 = dict(base, RAG_STAB_DIR=empty, RAG_STAB_LOG=os.path.join(tmp, 'stab2.log'),
                    RAG_STAB_STALE_WARN=os.path.join(tmp, '.stale2.warn'))
        _run_guard_full(env2)
        t2 = open(env2['RAG_STAB_LOG']).read() if os.path.exists(env2['RAG_STAB_LOG']) else ''
        check('台账不存在也告警', '采样台账不存在' in t2, t2[-300:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)



def test_run_mark_cleanup():
    """「有活在跑」的标记：客户端中途断开也得删，否则守护不敢重启真挂掉的进程。"""
    print('\n[11] 对话轮次标记：正常结束与中途断开都要删')
    from agent import runtime as R
    tmp = tempfile.mkdtemp(prefix='runmark-')
    old_dir, old_run = R.RUN_DIR, R._run

    def fake_run(session_id, user_text, **kw):
        # 两段就够：一段给「中途断开」，一段给「正常结束」
        yield {'type': 'run_start'}
        yield {'type': 'text_delta', 'text': 'x'}

    try:
        R.RUN_DIR = tmp
        R._run = fake_run
        g = R.run('sid', 'text')
        next(g); next(g)          # 只取两段，不取完＝客户端中途断开
        check('起轮时写了标记', len(os.listdir(tmp)) == 1, str(os.listdir(tmp)))
        g.close()                      # 客户端断开（SSE 关流 / 手机切网）
        check('中途断开后标记被删', os.listdir(tmp) == [], str(os.listdir(tmp)))

        g2 = R.run('sid', 'text')
        next(g2)
        list(g2)                       # 正常跑完
        check('正常结束也清干净', os.listdir(tmp) == [], str(os.listdir(tmp)))
    finally:
        R.RUN_DIR, R._run = old_dir, old_run
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    test_stats_cheap()
    test_stats_fallback()
    test_sources_match_real_table()
    test_health_fast()
    test_guard_two_strikes()
    test_lock_leak()
    test_lock_diagnosis()
    test_sample_log_semantics()
    test_ledger_stale_alert()
    test_run_mark_cleanup()
    print('\n%d 通过 / %d 失败' % (PASS, FAIL))
    if FAILED:
        print('失败项: ' + ', '.join(FAILED))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
