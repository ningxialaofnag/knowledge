#!/usr/bin/env python3
"""tests/test_t42_stability.py — T4.2 台账的验收测试。

验什么：
  1. 采样能落盘、字段齐全、目录按月切分
  2. 全部在线时可用率 100%、0 次断线
  3. 连续不可用只算一次断线，停机时长按采样间隔推算
  4. 断线超过 2 次判 fail；不足 14 天判 in-progress
  5. 通道未启用不计入可用率；启用了但健康口不通要算断线
  6. 漏采（间隔 > 3 个周期）能识别
  7. 进程重启（uptime 回落 / 进程号变化）能数出来
  8. 退出码：0 健康、1 不达标、2 无数据
  9. 机器重启与应用的洞分开：样本带主机 uptime/boot_id，重启单列一档，
     采样洞标成因，连续运行在此切段，且不把应用重启误判成机器重启

跑法：./venv/bin/python tests/test_t42_stability.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import stability  # noqa: E402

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


def run_main(argv):
    """跑 CLI 主函数并吞掉 stdout，返回退出码。"""
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = stability.main(argv)
    return code, buf.getvalue()


def mkrows(days, interval=600, down=(), channel=None, uptime_base=1000, pid=111):
    """造样本。down 是 (组件, 起, 止) 的秒区间列表。"""
    now = int(time.time())
    start = now - int(days * 86400)
    rows = []
    t = start
    while t <= now:
        comp = {'web': True, 'api': True,
                'channel': None if channel is None else True}
        for c, a, b in down:
            if a <= t < b:
                comp[c] = False
        rows.append({
            'ts': t, 'iso': stability._iso(t), 'comp': comp,
            'pid': {'web': pid, 'api': None, 'channel': None},
            'uptime_s': (t - start) + uptime_base, 'disk_free_mb': 600000,
        })
        t += interval
    return rows


def _seg(base, start_off, end_off, step=600, pid=7):
    """从 base+start_off 到 base+end_off 每 step 一条，用来造「中间有洞」的台账。"""
    rows, t = [], base + start_off
    while t <= base + end_off:
        rows.append({'ts': t, 'iso': stability._iso(t),
                     'comp': {'web': True, 'api': True, 'channel': None},
                     'pid': {'web': pid, 'channel': None},
                     'channel_enabled': False, 'disk_free_mb': 600000})
        t += step
    return rows


def test_instrument_health():
    """仪器本身死了，读数不能还更漂亮。

    2026-12-05 实测：台账三天前进点就停了，报表照样输出
    「采样点 289 / 应有约 289，漏采 0 次」「观察中 2.0 天」——
    末尾那段空白从没被算过，因为漏采只比「样本与样本之间」的间隔。
    更严重的是判定完全不看没采到的时长：机器停 8 天、首尾样本凑满 14 天，
    旧逻辑会给出「断线 0 次、可用率 100%、通过」。
    """
    print('\n[新] 台账停更 / 大段没采到点 不能被算成健康')
    now = _noon(2026, 12, 5)

    # A) 采到三天前就停了
    rows = _seg(now, -5 * 86400, -3 * 86400)
    rep = stability.analyse(rows, now=now)
    s = rep['sampling']
    check('停更：标出 stale', s['stale'] is True, str(s))
    check('停更：最后一条距现在约 3 天', abs(s['last_sample_age_s'] - 3 * 86400) < 120, str(s))
    check('停更：末尾空白计入无采样时长', s['unknown_h'] >= 71.0, str(s))
    check('停更：覆盖率明显低于 100', s['coverage_pct'] < 60, str(s))
    check('停更：判定不是通过、也不是观察中', rep['verdict']['status'] == 'insufficient',
          str(rep['verdict']))
    check('停更：决策原因点名 cron', 'cron' in rep['verdict']['reason'], rep['verdict']['reason'])
    txt = stability.render_text(rep)
    check('停更：文本报表第一行之后就是告警', txt.split('\n')[1].startswith('⚠ 台账已停更'), txt[:200])
    check('停更：文本报表写明「不代表现在」', '不代表现在' in txt)
    md = stability.render_markdown(rep)
    check('停更：Markdown 也有告警块', '> ⚠ 台账已停更' in md, md[:200])
    check('停更：Markdown 有采样中断表', '## 采样中断' in md)
    check('停更：Markdown 标出「到现在还没恢复」', '到现在还没恢复' in md)

    # B) 中间停 8 天，但首尾样本凑出 14 天：绝不能判通过
    rows = _seg(now, -14 * 86400, -11 * 86400) + _seg(now, -3 * 86400, 0)
    rep = stability.analyse(rows, now=now)
    check('大洞：窗口确实是 14 天', rep['verdict']['days'] >= 13.9, str(rep['verdict']))
    check('大洞：不判通过', rep['verdict']['status'] == 'insufficient', str(rep['verdict']))
    check('大洞：原因点名「没采到点」', '没采到点' in rep['verdict']['reason'],
          rep['verdict']['reason'])
    check('大洞：无采样时长大致 8 天', 180 < rep['sampling']['unknown_h'] < 200,
          str(rep['sampling']))

    # C) 中间断 2 小时（容忍内）：仍可观察，但覆盖率和中断段要如实写
    rows = _seg(now, -2 * 86400, -7200) + _seg(now, -3600, 0)
    rep = stability.analyse(rows, now=now)
    check('小洞：不算停更', rep['sampling']['stale'] is False, str(rep['sampling']))
    check('小洞：不判数据不足', rep['verdict']['status'] == 'in-progress',
          str(rep['verdict']))
    check('小洞：覆盖率如实低于 100', 95 <= rep['sampling']['coverage_pct'] < 100,
          str(rep['sampling']))
    check('小洞：中断段列出来', len(rep.get('sampling_gaps') or []) == 1, str(rep.get('sampling_gaps')))

    # D) 正常新鲜台账不能被误伤
    rep = stability.analyse(_seg(now, -2 * 86400, 0), now=now)
    check('新鲜：不报停更', rep['sampling']['stale'] is False)
    check('新鲜：覆盖 100%', rep['sampling']['coverage_pct'] == 100.0, str(rep['sampling']))
    check('新鲜：没有告警', rep['warnings'] == [], str(rep['warnings']))
    check('新鲜：观察中', rep['verdict']['status'] == 'in-progress')

    # D2) 手工补采过几个点：不能报出「采样点 15 / 应有约 11」这种自相矛盾
    rows = _seg(now, -2 * 86400, 0)
    rows.append(dict(rows[-1], ts=rows[-1]['ts'] + 37))      # 手补一个点
    rep = stability.analyse(rows, now=now)
    check('补采后「应有」不小于实际', rep['sampling']['expected'] >= rep['samples'],
          str(rep['sampling']))

    # E) 退出码：停更 = 2（数据不足），不能是 0
    tmp = tempfile.mkdtemp()
    old = stability.STAB_DIR
    try:
        stability.STAB_DIR = tmp
        path = os.path.join(tmp, '2026-12.jsonl')
        with open(path, 'w') as f:
            for r in _seg(now, -5 * 86400, -3 * 86400):
                f.write(json.dumps(r) + '\n')
        code, out = run_main(['--report', '14'])
        check('停更：CLI 退出码 2', code == 2, 'exit=%s %s' % (code, out[:150]))
        check('停更：CLI 输出带告警', '⚠' in out, out[:200])
    finally:
        stability.STAB_DIR = old
        shutil.rmtree(tmp, ignore_errors=True)


def test_ledger_alert_seen():
    """守护发现「量具停走」的那条 [ALERT]，报表要看见并归成台账停更。

    它写在最后一条样本之后，如果窗口严格截到最后样本就被裁掉了 ——
    报表只剩自己那句「已停更」，看不到健康守护是怎么说的。
    """
    print('\n[新] 台账停更的告警不被窗口裁掉')
    tmp = tempfile.mkdtemp(prefix='stab-ledger-')
    syslog = os.path.join(tmp, 'sys.log')
    old_sys = stability.SYS_LOG
    stability.SYS_LOG = syslog
    now = _noon(2026, 12, 5)
    alert = '[ALERT] 采样台账停更 180 分钟（最新 data/stability/2026-12.jsonl），T4.2 结论不可信；查 crontab 里的 stability.py --sample'
    try:
        rows = _seg(now, -5 * 86400, -3 * 86400)
        with open(syslog, 'w') as f:
            f.write('%s %s\n' % (stability._iso(now - 3600).replace('T', ' '), alert))
        rep = stability.analyse(rows, now=now)
        evs = [e for e in (rep.get('sys_events') or []) if '采样台账' in e['line']]
        check('停更告警被收进同期记录', len(evs) == 1, str(rep.get('sys_events')))
        if evs:
            check('归成 ledger', (evs[0].get('cause') or {}).get('kind') == 'ledger',
                  str(evs[0].get('cause')))
            check('说清不是服务故障', '不是服务故障' in (evs[0]['cause']['text']))
        txt = stability.render_text(rep)
        check('报表汇总里有台账停更条数', '台账停更 1' in txt, txt[:400])
        md = stability.render_markdown(rep)
        check('Markdown 也有台账停更归类', '台账停更 1' in md)

        # 反向：台账新鲜时，窗口外的老告警不该混进来（否则永远是「同期」记录）
        rows = _seg(now, -2 * 86400, 0)
        with open(syslog, 'w') as f:
            f.write('%s %s\n' % (stability._iso(now - 9 * 86400).replace('T', ' '), alert))
        rep = stability.analyse(rows, now=now)
        check('新鲜台账：窗口外告警不进报表',
              not [e for e in (rep.get('sys_events') or []) if '采样台账' in e['line']],
              str(rep.get('sys_events')))
    finally:
        stability.SYS_LOG = old_sys
        shutil.rmtree(tmp, ignore_errors=True)


def test_starting_not_outage():
    """「刚重启还没监听」不算断线：新样本看 starting 标记，老样本按时间反推。"""
    print('\n[新] 重启瞬间不算断线')
    now = int(time.time())
    step = 600

    def row(i, comp, extra=None):
        r = {'ts': now - step * (4 - i), 'iso': stability._iso(now - step * (4 - i)),
             'comp': comp, 'lat': {'web': 5, 'api': 5, 'channel': 0},
             'pid': {'web': 7, 'channel': None}, 'channel_enabled': False,
             'proc_start_web': now - step * (4 - i) - 7200}
        r.update(extra or {})
        return r

    # A) 旧数据：没有 starting 字段，但样本时刻距进程启动只有 6 秒 → 应算启动中
    rows = [row(0, {'web': True, 'api': True, 'channel': None}),
            row(1, {'web': True, 'api': True, 'channel': None}),
            row(2, {'web': False, 'api': True, 'channel': None},
                {'proc_start_web': now - step * 2 - 6}),
            row(3, {'web': True, 'api': True, 'channel': None}),
            row(4, {'web': True, 'api': True, 'channel': None})]
    rep = stability.analyse(rows)
    c = rep['components']['web']
    check('老数据里「启动中」不算断线', c['outages'] == 0, str(c))
    check('老数据里「启动中」不拉低可用率', c['availability_pct'] == 100.0, str(c))

    # B) 真的是挂了（进程已经跑了两小时才失联）→ 必须算断线
    rows2 = [dict(r) for r in rows]
    rows2[2]['proc_start_web'] = now - step * 2 - 7200
    rep2 = stability.analyse(rows2)
    check('真断线照算', rep2['components']['web']['outages'] == 1,
          str(rep2['components']['web']))

    # C) 新样本带 starting 标记 → 不算断线
    rows3 = [dict(r) for r in rows]
    rows3[2]['proc_start_web'] = now - step * 2 - 7200
    rows3[2]['starting'] = {'web': True, 'age_s': 6.0}
    rep3 = stability.analyse(rows3)
    check('starting 标记生效', rep3['components']['web']['outages'] == 0,
          str(rep3['components']['web']))

    # D) 报表里未恢复的断线要现探一次，不能照着旧样本说「仍在故障中」
    rep4 = stability.analyse([row(0, {'web': False, 'api': True, 'channel': None})])
    stability.recheck_open(rep4, probe=lambda url: (True, {}, 3))
    text = stability.render_text(rep4)
    check('复探成功时不再说「仍在故障中」', '仍在故障中' not in text, text[-200:])
    check('复探成功会写明已恢复', '复探已 OK' in text, text[-200:])
    rep5 = stability.analyse([row(0, {'web': False, 'api': True, 'channel': None})])
    stability.recheck_open(rep5, probe=lambda url: (False, {'error': 'refused'}, 2))
    check('复探失败才说仍在故障中', '仍在故障中' in stability.render_text(rep5))


def _samples_at(base, n, starting_idx=(), down_idx=(), step=600, pid=7):
    """在固定时刻附近造 n 条样本：starting_idx 是「刚重启没监听」，down_idx 是真断线。"""
    rows = []
    for i in range(n):
        ts = base - (n - 1 - i) * step
        comp = {'web': True, 'api': True, 'channel': None}
        ps = ts - 7200
        if i in starting_idx:
            comp['web'] = False
            ps = ts - 6
        elif i in down_idx:
            comp['web'] = False
        rows.append({'ts': ts, 'iso': stability._iso(ts), 'comp': comp,
                     'pid': {'web': pid, 'channel': None},
                     'proc_start_web': ps, 'channel_enabled': False,
                     'disk_free_mb': 600000})
    return rows


def _noon(y, m, d):
    """固定取某天中午，避免测试在午夜附近跨天而漂。"""
    return int(time.mktime((y, m, d, 12, 0, 0, 0, 0, -1)))


def test_daily_matches_overall():
    """按天口径必须和总体口径一致（2026-12-05 实跑打脸：上面 100%、下面 83.33%）。"""
    print('\n[新] 按天可用率与总体口径必须一致')
    base = _noon(2026, 12, 4)

    # A) 同一天里两条「刚重启没监听」：总体 100%，按天也必须是 100%
    rep = stability.analyse(_samples_at(base, 12, starting_idx={3, 7}))
    d0 = rep['daily'][0]
    check('单日：总体可用率 100%', rep['components']['web']['availability_pct'] == 100.0,
          str(rep['components']['web']))
    check('单日：按天可用率也是 100%（不能两个数字打脸）',
          d0['availability_pct']['web'] == 100.0, str(d0))
    check('单日：两条启动中被单独记下', d0['starting'] == 2, str(d0))
    check('单日：启动中不计入断线', rep['components']['web']['outages'] == 0)

    # B) 同一天里真断线两条：按天与总体必须给出同一个可用率
    rep = stability.analyse(_samples_at(base, 12, down_idx={3, 4}))
    c = rep['components']['web']
    d0 = rep['daily'][0]
    check('真断线：按天可用率与总体一致',
          d0['availability_pct']['web'] == c['availability_pct'], '%s vs %s' % (d0, c))
    check('真断线：按天仍低于 100%', d0['availability_pct']['web'] < 100.0, str(d0))
    check('真断线：算一次断线', c['outages'] == 1, str(c))

    # C) 同一天既有一条启动中又有真断线：排除启动中不能把真断线也糊掉
    rep = stability.analyse(_samples_at(base, 12, starting_idx={3}, down_idx={7, 8}))
    c = rep['components']['web']
    d0 = rep['daily'][0]
    check('混合：真断线照算', c['outages'] == 1, str(c))
    check('混合：按天 = 总体', d0['availability_pct']['web'] == c['availability_pct'], str(d0))
    check('混合：启动中只记一条', d0['starting'] == 1, str(d0))

    # D) 跨两天：第一天只有启动中（100%），第二天真断线（低于 100%）
    rows = _samples_at(_noon(2026, 12, 4), 6, starting_idx={2}) + \
        _samples_at(_noon(2026, 12, 5), 6, down_idx={3, 4})
    rep = stability.analyse(rows)
    check('跨天：聚合出两天', len(rep['daily']) == 2, str(rep['daily']))
    if len(rep['daily']) == 2:
        check('跨天：只有启动中的那天 100%',
              rep['daily'][0]['availability_pct']['web'] == 100.0, str(rep['daily'][0]))
        check('跨天：真断线那天低于 100%',
              rep['daily'][1]['availability_pct']['web'] < 100.0, str(rep['daily'][1]))
        check('跨天：启动中计数按天分开',
              rep['daily'][0]['starting'] == 1 and rep['daily'][1]['starting'] == 0,
              str([d['starting'] for d in rep['daily']]))

    # E) 记账自洽：每个组件的 计入 + 跳过 必须等于当天样本数
    for d in rep['daily']:
        ok = all(d['known'][k] + d['skipped'][k] == d['samples'] or
                 d['known'][k] == 0 and d['skipped'][k] == 0
                 for k in ('web', 'api'))
        check('记账自洽：%s 计入+跳过=样本数' % d['day'], ok, str(d))

    # F) 报表要把「启动中」写出来，否则读者会以为样本少了
    txt = stability.render_text(rep)
    check('文本报表标出启动中条数', '条启动中' in txt, txt[-400:])
    md = stability.render_markdown(rep)
    check('Markdown 按天表有「启动中」列', '| 日期 | 样本 | 启动中 |' in md, md[-300:])


def test_sys_causes():
    """[DOWN] 到底是重启窗口、探活抖动还是真失联 —— T4.2 的「原因」就靠这个。"""
    print('\n[新] 系统记录归类（重启窗口 / 抖动 / 真失联）')
    tmp = tempfile.mkdtemp(prefix='stab-cause-')
    syslog = os.path.join(tmp, 'sys.log')
    old_sys = stability.SYS_LOG
    stability.SYS_LOG = syslog

    def row(ts, web=True, pid=111, starting=None, proc_start=None):
        r = {'ts': int(ts), 'iso': stability._iso(int(ts)),
             'comp': {'web': web, 'api': True, 'channel': None},
             'pid': {'web': pid, 'api': None, 'channel': None},
             'uptime_s': 500}
        if starting is not None:
            r['starting'] = {'web': True, 'age_s': starting}
        if proc_start is not None:
            r['proc_start_web'] = proc_start
        return r

    def write_log(items):
        with open(syslog, 'w') as f:
            for ts, text in items:
                f.write('%s %s\n' % (stability._iso(int(ts)).replace('T', ' '), text))

    base = int(time.time()) - 7200
    down = '[DOWN] 主站健康检查失败'

    def cause_of(rows, ts, text=down):
        write_log([(ts, text)])
        rep = stability.analyse(rows)
        evs = rep.get('sys_events') or []
        return (evs[0].get('cause') or {}) if evs else {}, rep

    try:
        # A) 重启窗口：样本被标成「启动中」，日志紧随其后
        rows = [row(base), row(base + 600, web=False, pid=222, starting=0.6),
                row(base + 1200, pid=222)]
        c, rep = cause_of(rows, base + 602)
        check('重启窗口判 warmup', c.get('kind') == 'warmup', str(c))
        check('重启窗口不算断线', rep['verdict']['outages'] == 0)

        # A2) 相邻两条都是「启动中」：老的一条只有 proc_start（没有 age_s），
        #     仍要报出「已运行 Ns」，不能让说明变成空
        rows = [row(base, web=False, pid=111, proc_start=base - 10),
                row(base + 600, web=False, pid=222, starting=0.6),
                row(base + 1200, pid=222)]
        c, _ = cause_of(rows, base + 60)
        check('两条都启动中仍给 age', c.get('kind') == 'warmup' and '已运行' in (c.get('text') or ''),
              str(c))

        # B) 真失联：连续两个样本不可用，日志落在断线区间里
        rows = [row(base), row(base + 600, web=False), row(base + 1200, web=False),
                row(base + 1800)]
        c, rep = cause_of(rows, base + 700)
        check('真失联判 down', c.get('kind') == 'down', str(c))

        # B2) 首个探活失败早于重启（2026-12-05 18:52 的真实情形）：守护每 2 分钟
        #     探一次、连续 2 次失败才动手，所以第一次失败必然落在拉起之前。
        rows = [row(base), row(base + 600, web=False), row(base + 1200, web=False),
                row(base + 1800)]
        c, rep = cause_of(rows, base + 506)
        check('首个失败早于重启也算断线（不留 90s 的缝）', c.get('kind') == 'down', str(c))

        # B3) 守护拉起合成的断线：日志时刻 = 拉起时刻，失败还在它之前 94 秒
        with open(syslog, 'w') as f:
            f.write('%s [DOWN] 主站健康检查失败\n'
                    % stability._iso(base + 506).replace('T', ' '))
        rows = [row(base), row(base + 600, pid=222, proc_start=base + 594),
                row(base + 1200, pid=222)]
        rep = stability.analyse(rows, guard_times=[base + 600])
        c = ((rep.get('sys_events') or [{}])[0].get('cause') or {})
        check('守护拉起：失败早于拉起 94s 仍归断线', c.get('kind') == 'down', str(c))
        check('守护拉起计一次断线', rep['verdict']['outages'] == 1, str(rep['verdict']))

        # B4) 计划内维护窗口里的失败：不算断线，也不能说成「进程刚起」
        rows = [row(base), row(base + 600), row(base + 1200)]
        write_log([(base + 300, down)])
        rep = stability.analyse(rows, windows=[{
            'ts_start': base + 280, 'ts_end': base + 330,
            'from': stability._iso(base + 280), 'to': stability._iso(base + 330),
            'minutes': 0.8, 'reason': '升级', 'ok': True}])
        c = ((rep.get('sys_events') or [{}])[0].get('cause') or {})
        check('维护窗口里的失败判 maint', c.get('kind') == 'maint', str(c))
        check('维护窗口不算断线', rep['verdict']['outages'] == 0, str(rep['verdict']))

        # B5) 重启发生在失败之后（age<0）不能当「进程预热」：那是失败的后果
        rows = [row(base, proc_start=base - 5000),
                row(base + 600, pid=222, proc_start=base + 594),
                row(base + 1200, pid=222)]
        c, _ = cause_of(rows, base + 506)
        check('重启在失败之后不判预热', c.get('kind') != 'warmup', str(c))
        check('改判重启中', c.get('kind') == 'restart', str(c))

        # C) 重启中：样本都可用，但进程号在日志前后换过
        rows = [row(base), row(base + 600, pid=222), row(base + 1200, pid=222)]
        c, _ = cause_of(rows, base + 610)
        check('进程号换过判 restart', c.get('kind') == 'restart', str(c))

        # D) 探活抖动：同一进程、前后样本都可用
        rows = [row(base), row(base + 600), row(base + 1200)]
        c, _ = cause_of(rows, base + 610)
        check('同期都可用判 blip', c.get('kind') == 'blip', str(c))

        # E) 守护自己写的 [START] 行：直接就是重启窗口
        rows = [row(base), row(base + 600), row(base + 1200)]
        c, _ = cause_of(rows, base + 300,
                        '[START] 主站启动中(已 3s)，本轮采样跳过（不算断线）')
        check('[START] 判 warmup', c.get('kind') == 'warmup', str(c))

        # F) 前后十分钟都没有采样点 → 不硬猜
        rows = [row(base), row(base + 1800)]
        c, _ = cause_of(rows, base + 900)
        check('无采样点判 no-sample', c.get('kind') == 'no-sample', str(c))
        check('并说明原因', '没有采样点' in (c.get('text') or ''), str(c))

        # G) 与主站无关的告警不该被当成断线
        rows = [row(base), row(base + 600), row(base + 1200)]
        c, _ = cause_of(rows, base + 300, '[ALERT] 守护锁被非守护进程占住：123（自愈已被跳过）')
        check('锁告警判 lock', c.get('kind') == 'lock', str(c))
        c, _ = cause_of(rows, base + 300, '[ALERT] 主站 RSS 9100MB 超过 8GB, 建议重启')
        check('内存告警判 rss', c.get('kind') == 'rss', str(c))

        # H) 一次分析里多种记录：分类计数 + 报表把原因写出来
        write_log([
            (base + 300, '[DOWN] 主站健康检查失败'),
            (base + 602, down),
            (base + 900, '[ALERT] 守护锁被非守护进程占住：123'),
        ])
        rows = [row(base), row(base + 600, web=False, pid=222, starting=0.6),
                row(base + 1200, pid=222)]
        rep = stability.analyse(rows)
        check('三条都捡到', len(rep['sys_events']) == 3, str(len(rep['sys_events'])))
        kinds = [e['cause']['kind'] for e in rep['sys_events']]
        check('每条都有归类', all(k for k in kinds), str(kinds))
        counts = dict((rep.get('sys_causes') or {}).get('counts') or [])
        check('归类计数对得上', sum(counts.values()) == 3, str(counts))
        txt = stability.render_text(rep)
        check('文本报表写出归类计数', '重启窗口' in txt and '锁竞争' in txt, txt[-500:])
        check('文本报表逐条给出原因', '→' in txt and '不计断线' in txt, txt[-500:])
        md = stability.render_markdown(rep)
        check('Markdown 有同期系统记录', '## 同期系统记录' in md, md[-500:])
        check('Markdown 有归类列', '| 台账归类 |' in md)

        # I) 日志很长时不能只读「最后 2000 行」：这条日志每 2 分钟一行 [HEALTH]，
        #    2000 行只够 2.7 天，14 天窗口里前面的证据会被悄悄丢掉
        rows = [row(base), row(base + 600), row(base + 1200)]
        with open(syslog, 'w') as f:
            f.write('%s %s\n' % (stability._iso(base + 100).replace('T', ' '), down))
            for i in range(2600):
                f.write('%s [HEALTH] docs=1 nodes=1 rss=100MB\n'
                        % stability._iso(base + 200 + i).replace('T', ' '))
        rep = stability.analyse(rows)
        check('长日志不丢开头的 [DOWN]', len(rep['sys_events']) == 1,
              str(len(rep['sys_events'])))

        # J) 轮转备份（copytruncate 搬到 .1 的旧内容）也要读
        os.replace(syslog, syslog + '.1')
        with open(syslog, 'w') as f:
            f.write('%s [HEALTH] docs=1 nodes=1 rss=100MB\n'
                    % stability._iso(base + 300).replace('T', ' '))
        rep = stability.analyse(rows)
        check('轮转备份里的记录也读得到', len(rep['sys_events']) == 1,
              str(len(rep['sys_events'])))
    finally:
        stability.SYS_LOG = old_sys
        shutil.rmtree(tmp, ignore_errors=True)


def test_restart_attribution():
    """重启归因：14 天报表不能只写「重启 27 次」，要分得清谁干的。

    2026-12-05 实测：开发期 2 小时里重启 7 次，报表只显示「重启 7」——
    用户只会读成「服务不稳定」。而这 7 次里 6 次是我自己升级、1 次是守护拉起，
    没有一次是崩溃。反过来，真崩溃混在里面也看不出来，所以「无记录」必须报警。
    """
    print('[13] 重启归因')
    rows = mkrows(2, interval=600, pid=111)
    k = len(rows) // 2
    for i, r in enumerate(rows):
        if i >= k:
            r['pid']['web'] = 222
            r['uptime_s'] = r['uptime_s'] + 1
    ev_ts = rows[k]['ts']

    rep = stability.analyse(rows)
    rr = rep['restarts']
    check('识别出一次重启', rr['total'] == 1, str(rr))
    check('无窗口时归为「无记录」', rr['unrecorded'] == 1 and rr['planned'] == 0, str(rr))
    check('无记录重启给出时刻', rr['unrecorded_at'] == [stability._iso(ev_ts)], str(rr['unrecorded_at']))
    check('无记录重启进告警', any('没有维护窗口' in w for w in rep['warnings']), str(rep['warnings']))
    check('文本报表写重启归因', '重启归因' in stability.render_text(rep))
    check('Markdown 有重启归因表', '## 重启归因' in stability.render_markdown(rep))

    win = {'ts_start': ev_ts - 500, 'ts_end': ev_ts - 10,
           'from': stability._iso(ev_ts - 500), 'to': stability._iso(ev_ts - 10),
           'minutes': 8.2, 'reason': 'deploy-测试', 'ok': True, 'pid': 111, 'source': 'jsonl'}
    rep = stability.analyse(rows, windows=[win])
    rr = rep['restarts']
    check('维护窗口内的重启算计划内', rr['planned'] == 1 and rr['unrecorded'] == 0, str(rr))
    check('原因能落到报表', (rr['reasons'] or {}).get('deploy-测试') == 1, str(rr['reasons']))
    check('维护次数与分钟有数',
          rep['maintenance']['count'] == 1 and rep['maintenance']['minutes'] > 0,
          str(rep['maintenance']))
    check('计划内重启不再报「无记录」', not any('没有维护窗口' in w for w in rep['warnings']),
          str(rep['warnings']))
    txt = stability.render_text(rep)
    check('文本写出计划内次数', '计划内 1' in txt, txt[-400:])
    md = stability.render_markdown(rep)
    check('Markdown 有维护窗口表', '### 维护窗口' in md and 'deploy-测试' in md, md[-600:])

    win_rss = dict(win, reason='rss-7900mb')
    rep = stability.analyse(rows, windows=[win_rss])
    check('rss-* 归为内存自愈',
          rep['restarts']['self_heal'] == 1 and rep['restarts']['planned'] == 0,
          str(rep['restarts']))

    rep = stability.analyse(rows, guard_times=[ev_ts - 120])
    check('守护拉起单列一档',
          rep['restarts']['guard'] == 1 and rep['restarts']['unrecorded'] == 0,
          str(rep['restarts']))
    guard_out = [e for e in rep['outages'] if e.get('guard')]
    check('守护拉起算一次「断线·已自动恢复」', len(guard_out) == 1, str(rep['outages']))
    check('守护断线用真实故障时刻', guard_out and guard_out[0]['start'] == ev_ts - 120,
          str(guard_out))
    check('守护断线进判定计数', rep['verdict']['outages'] == 1, str(rep['verdict']))
    check('断线明细写清「未落入采样点」',
          '守护自动拉起' in stability.render_text(rep), stability.render_text(rep)[-300:])

    # 计划内停机的样本不能被算成断线，按天口径也要一致
    now = int(time.time())
    rows = mkrows(2, down=[('web', now - 3600, now - 3000)])
    win = {'ts_start': now - 3620, 'ts_end': now - 2980,
           'from': stability._iso(now - 3620), 'to': stability._iso(now - 2980),
           'minutes': 10.7, 'reason': 'upgrade', 'ok': True, 'pid': None, 'source': 'jsonl'}
    rep = stability.analyse(rows, windows=[win])
    c = rep['components']['web']
    check('计划内停机不计入可用率', c['availability_pct'] == 100.0, str(c))
    check('计划内停机不算断线', c['outages'] == 0, str(c))
    check('按天口径与总体一致',
          all(d['availability_pct']['web'] == 100.0 for d in rep['daily']), str(rep['daily']))
    check('维护窗口分钟数进报表', rep['maintenance']['minutes'] > 0)

    # 两个来源：maintenance.jsonl + 历史 restart.log，同一窗口去重
    tmp = tempfile.mkdtemp(prefix='stab-maint-')
    old_m, old_r = stability.MAINT_PATH, stability.RESTART_LOG
    old_g = stability.GUARD_LOG
    try:
        mp, rl = os.path.join(tmp, 'maintenance.jsonl'), os.path.join(tmp, 'restart.log')
        t0 = int(time.time()) - 7200
        with open(rl, 'w') as f:
            f.write('%s [STOP] pid=1 rss=100MB 原因=修 bug\n'
                    % stability._iso(t0).replace('T', ' '))
            f.write('%s [OK] 重启完成 pid=2\n' % stability._iso(t0 + 40).replace('T', ' '))
            f.write('%s [STOP] pid=2 rss=100MB 原因=deploy\n'
                    % stability._iso(t0 + 600).replace('T', ' '))
            f.write('%s [ERROR] 重启后健康检查失败\n'
                    % stability._iso(t0 + 660).replace('T', ' '))
        with open(mp, 'w') as f:
            f.write(json.dumps({'start': t0 + 42, 'end': t0 + 80,
                                'reason': '修 bug', 'ok': True, 'pid': 1}) + '\n')
        stability.MAINT_PATH, stability.RESTART_LOG = mp, rl
        wins = stability.load_maintenance(1)
        check('restart.log 的历史窗口读得到',
              any(w['source'] == 'restart.log' for w in wins), str(wins))
        check('同一窗口去重、jsonl 优先',
              len(wins) == 2 and any(w['source'] == 'jsonl' for w in wins),
              str([(w['source'], w['reason']) for w in wins]))
        check('失败的重启标为未恢复',
              any((not w['ok']) and w['reason'] == 'deploy' for w in wins), str(wins))

        gp = os.path.join(tmp, 'guard.log')
        with open(gp, 'w') as f:
            f.write('%s [WARN] 主站无响应, 重启 app.py...\n'
                    % stability._iso(t0 + 100).replace('T', ' '))
            f.write('%s [ALERT] 主站 RSS 7900MB 过高, 主动重启回收\n'
                    % stability._iso(t0 + 200).replace('T', ' '))
            f.write('%s [HEALTH] docs=1 nodes=1 rss=100MB\n'
                    % stability._iso(t0 + 300).replace('T', ' '))
        stability.GUARD_LOG = gp
        check('守护拉起时刻读得到', len(stability.load_guard_restarts(1)) == 2,
              str(stability.load_guard_restarts(1)))
    finally:
        stability.MAINT_PATH, stability.RESTART_LOG = old_m, old_r
        stability.GUARD_LOG = old_g
        shutil.rmtree(tmp, ignore_errors=True)

    sh = open(os.path.join(ROOT, 'restart_app.sh')).read()
    check('restart_app.sh 会写维护窗口',
          'maintenance.jsonl' in sh and 'record_window' in sh)


def test_incident_evidence():
    """故障现场 + 「最长无计划外中断运行」。

    2026-12-05 实测两件事：
      1) 台账里只有「进程号变了」，想知道那一次为什么挂，app.log 早被轮转冲掉；
      2) cron 里每天 06:00 有一次计划内刷新重启，于是「最长连续运行」永远只有
         24 小时 —— 看着像服务不稳，其实全是我自己按的开关。
    所以：守护重启前必须抄现场；「连续运行」只按计划外中断切段。
    """
    print('[14] 故障现场 + 最长无计划外中断运行')
    # 9 天，每天 06:00 计划内重启一次
    rows = mkrows(9, interval=600, pid=111)
    windows, pid = [], 111
    for i, r in enumerate(rows):
        prev_hour = rows[i - 1]['iso'][11:13] if i else ''
        if i and r['iso'][11:13] == '06' and prev_hour != '06':
            pid += 1
            r['pid']['web'] = pid
            r['uptime_s'] = 60
            windows.append({'ts_start': r['ts'] - 500, 'ts_end': r['ts'] - 10,
                            'from': stability._iso(r['ts'] - 500),
                            'to': stability._iso(r['ts'] - 10),
                            'minutes': 0.5, 'reason': 'daily', 'ok': True,
                            'pid': pid - 1, 'source': 'jsonl'})
        else:
            r['pid']['web'] = pid
    rep = stability.analyse(rows, windows=windows)
    check('每日计划重启都算计划内',
          rep['restarts']['planned'] >= 8 and rep['restarts']['unrecorded'] == 0,
          str(rep['restarts']))
    check('计划内重启不再把最长运行压成 24 小时',
          (rep['longest_run_h'] or 0) > 190, str(rep['longest_run_h']))
    check('没有计划外中断就不报「连续运行证据不足」',
          not any('计划外中断' in w for w in rep['warnings']), str(rep['warnings']))
    txt = stability.render_text(rep)
    check('文本写明「最长无计划外中断运行」', '最长无计划外中断运行' in txt, txt[-400:])
    check('文本说明计划内维护不算中断', '计划内维护不算中断' in txt, txt[-400:])

    # 一次计划外中断（守护拉起）：最长运行要按它切段，并报警
    rows2 = mkrows(9, interval=600, pid=111)
    k = len(rows2) // 2
    for i, r in enumerate(rows2):
        r['pid']['web'] = 222 if i >= k else 111
        if i >= k:
            r['uptime_s'] = 60
    gt = rows2[k]['ts'] - 120
    rep2 = stability.analyse(rows2, guard_times=[gt])
    check('计划外中断会切断最长运行',
          (rep2['longest_run_h'] or 0) < 24 * 7, str(rep2['longest_run_h']))
    check('计划外中断让「连续运行」报警',
          any('计划外中断' in w for w in rep2['warnings']), str(rep2['warnings']))

    # 现场目录与断线事件按时间对上
    inc = {'ts': gt + 10, 'iso': stability._iso(gt + 10), 'name': 'x',
           'path': '/tmp/x', 'rel': 'data/stability/incidents/x',
           'reason': 'web-unresponsive'}
    rep3 = stability.analyse(rows2, guard_times=[gt], incidents=[inc])
    go = [e for e in rep3['outages'] if e.get('guard')]
    check('现场对上守护断线事件', bool(go) and go[0].get('incident') == inc['rel'], str(go))
    check('现场计数写进报表',
          rep3['incidents']['count'] == 1 and rep3['incidents']['linked'] == 1,
          str(rep3['incidents']))
    t3 = stability.render_text(rep3)
    check('文本断线明细带现场路径', '现场：data/stability/incidents/x' in t3, t3[-400:])
    check('文本有故障现场汇总', '故障现场：1 份留存' in t3, t3[-500:])
    md3 = stability.render_markdown(rep3)
    check('Markdown 有故障现场表', '## 故障现场' in md3 and inc['rel'] in md3, md3[-600:])
    check('Markdown 与文本都有现场汇总',
          '故障现场：1 份留存' in md3 and '故障现场：1 份留存' in t3, md3[-600:])
    check('没有现场就告警',
          any('没留下现场' in w for w in stability.analyse(rows2, guard_times=[gt])['warnings']))

    # 现场留存工具本身
    from tools import incident as inc_mod
    tmp = tempfile.mkdtemp(prefix='incident-')
    old_logs = inc_mod.LOGS
    try:
        logs = os.path.join(tmp, 'logs')
        os.makedirs(logs)
        with open(os.path.join(logs, 'app.log'), 'w') as f:
            f.write('line1\nTraceback (most recent call last): boom\n')
        with open(os.path.join(logs, 'guard.log'), 'w') as f:
            f.write('[WARN] 主站连续 2 次无响应\n')
        inc_mod.LOGS = logs
        dead = 'http://127.0.0.1:9/health'
        d1 = inc_mod.capture('web-unresponsive', fails=2, out_dir=os.path.join(tmp, 'inc'),
                             keep=1, probe_url=dead, ledger=False)
        check('capture 建了现场目录', bool(d1) and os.path.isdir(d1), str(d1))
        meta = json.load(open(os.path.join(d1, 'meta.json')))
        check('meta 记了原因与失败次数',
              meta.get('reason') == 'web-unresponsive' and meta.get('fails') == 2,
              str(meta)[:200])
        check('app.log 尾部带 traceback',
              'Traceback' in open(os.path.join(d1, 'app.log.tail')).read())
        check('探活失败也落进 meta',
              'Errno' in (meta.get('probe') or '') or 'Error' in (meta.get('probe') or ''),
              str(meta.get('probe')))
        for fn in ('kernel.txt', 'system.txt'):
            check('%s 有落盘' % fn, os.path.exists(os.path.join(d1, fn)))
        check('kernel.txt 写明读得到还是读不到（不留空文件）',
              os.path.getsize(os.path.join(d1, 'kernel.txt')) > 0,
              open(os.path.join(d1, 'kernel.txt')).read()[:80])
        time.sleep(1.1)                      # 目录名按秒，避免同名覆盖
        inc_mod.capture('oom', out_dir=os.path.join(tmp, 'inc'), keep=1,
                        probe_url=dead, ledger=False)
        left = inc_mod.list_incidents(os.path.join(tmp, 'inc'))
        check('超过 keep 删最旧', len(left) == 1, str(left))
        check('list 能读出原因', left and left[0]['reason'] == 'oom', str(left))
        p = subprocess.run([sys.executable, os.path.join(ROOT, 'tools/incident.py'),
                            'capture', '--reason', 'cli-test',
                            '--out', os.path.join(tmp, 'cli'), '--keep', '5',
                            '--no-ledger'],
                           capture_output=True, text=True, timeout=90,
                           env=dict(os.environ, RAG_LOG_DIR=logs))
        check('CLI capture 退出码 0', p.returncode == 0, p.stderr[-200:])
        path = (p.stdout or '').strip().splitlines()[-1] if p.stdout.strip() else ''
        check('CLI 打印现场目录', bool(path) and os.path.isdir(path), path)
    finally:
        inc_mod.LOGS = old_logs
        shutil.rmtree(tmp, ignore_errors=True)

    # load_incidents 能按天筛
    tmp2 = tempfile.mkdtemp(prefix='inc-load-')
    old_dir = stability.INCIDENT_DIR
    try:
        old = os.path.join(tmp2, 'old')
        os.makedirs(old)
        json.dump({'ts': int(time.time()) - 30 * 86400, 'reason': 'old'},
                  open(os.path.join(old, 'meta.json'), 'w'))
        new = os.path.join(tmp2, 'new')
        os.makedirs(new)
        json.dump({'ts': int(time.time()) - 60, 'reason': 'new'},
                  open(os.path.join(new, 'meta.json'), 'w'))
        stability.INCIDENT_DIR = tmp2
        got = stability.load_incidents(7)
        check('load_incidents 只取窗口内的', len(got) == 1 and got[0]['reason'] == 'new', str(got))
        check('load_incidents 给相对路径', got and got[0]['rel'].startswith('data/stability/incidents/'), str(got))
    finally:
        stability.INCIDENT_DIR = old_dir
        shutil.rmtree(tmp2, ignore_errors=True)


def _rows_with_code(base_ts, n, code, step=600):
    """造一段带代码指纹的样本。"""
    out = []
    for i in range(n):
        t = base_ts + i * step
        out.append({'ts': t, 'iso': stability._iso(t),
                    'comp': {'web': True, 'api': True, 'channel': None},
                    'pid': {'web': 111, 'channel': None}, 'channel_enabled': False,
                    'disk_free_mb': 600000, 'code': code})
    return out


def test_code_fingerprint():
    """「14 天连续运行」跑的是不是同一份代码。

    前 16 轮里我一直在改代码。台账能证明进程活着，却证明不了跑的是同一份东西；
    本机没有 git，进程号只证明「换过」、证明不了「没换过」。所以每个采样点记一次
    关键文件的内容指纹，报表回答「窗口内变过几次、当前这份跑了多久」。
    """
    print('[15] 代码版本指纹')
    tmp = tempfile.mkdtemp(prefix='codefp-')
    old_root = stability.ROOT
    try:
        for rel in stability.CODE_FILES:
            with open(os.path.join(tmp, rel), 'w') as f:
                f.write('v1')
        for rel, body in (('channels/node/src/a.mjs', 'export const a=1'),
                          ('channels/node/src/adapters/b.mjs', 'export const b=1'),
                          ('channels/node/src/vendor/c.js', 'third-party')):
            os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
            with open(os.path.join(tmp, rel), 'w') as f:
                f.write(body)
        stability.ROOT = tmp
        fp1 = stability._code_fp()
        check('指纹是 12 位', len(fp1) == 12, fp1)
        p0 = os.path.join(tmp, stability.CODE_FILES[0])
        os.utime(p0, (time.time() - 9999, time.time() - 9999))
        check('只看内容、不看 mtime（cp/touch 不算升级）', stability._code_fp() == fp1, fp1)
        with open(p0, 'a') as f:
            f.write('\n# changed\n')
        fp2 = stability._code_fp()
        check('改一个文件内容就换指纹', fp2 != fp1, '%s -> %s' % (fp1, fp2))
        os.remove(os.path.join(tmp, stability.CODE_FILES[1]))
        check('删掉文件也换指纹（不静默）', stability._code_fp() not in (fp1, fp2))
        fp3 = stability._code_fp()
        with open(os.path.join(tmp, 'channels/node/src/adapters/b.mjs'), 'a') as f:
            f.write('// changed')
        fp4 = stability._code_fp()
        check('通道源码改了也换指纹（channel 也进 14 天可用率）', fp4 != fp3, '%s -> %s' % (fp3, fp4))
        with open(os.path.join(tmp, 'channels/node/src/vendor/c.js'), 'a') as f:
            f.write('// third-party bump')
        check('vendor（第三方）改动不算我们的代码变更', stability._code_fp() == fp4)
        # 出文档的工具（tools/）同样决定用户拿到的东西对不对，也要算进指纹：
        # 改了 doc_write/pdf_write 而指纹不动，等于把交付质量排除在「同一份代码」外。
        tools_py = os.path.join(tmp, 'tools', 'pdf_write.py')
        os.makedirs(os.path.dirname(tools_py), exist_ok=True)
        with open(tools_py, 'w') as f:
            f.write('# v1\n')
        fp_t1 = stability._code_fp()
        with open(tools_py, 'a') as f:
            f.write('# changed\n')
        fp_t2 = stability._code_fp()
        check('改了出文档的工具就换指纹（tools/ 也算代码）',
              fp_t2 != fp_t1, '%s -> %s' % (fp_t1, fp_t2))
        pycache = os.path.join(tmp, 'tools', '__pycache__', 'x.cpython-311.pyc')
        os.makedirs(os.path.dirname(pycache), exist_ok=True)
        with open(pycache, 'w') as f:
            f.write('bytecode')
        check('__pycache__ 不算代码变更', stability._code_fp() == fp_t2)
        with open(os.path.join(tmp, 'tools', 'README.txt'), 'w') as f:
            f.write('not code')
        check('tools 里非 .py 文件不算（只看源码）', stability._code_fp() == fp_t2)
        # 入库/OCR 这条腿与 env.sh 也必须在内：只改它们同样会让用户拿到不同结果
        need = ('bulk_ingest.py', 'ocr_engine.py', 'paddle_boot.py', 'env.sh')
        check('入库/OCR 与 env.sh 也算代码（ADR-64）',
              all(r in stability.CODE_FILES for r in need),
              [r for r in need if r not in stability.CODE_FILES])
    finally:
        stability.ROOT = old_root
        shutil.rmtree(tmp, ignore_errors=True)

    # 采样真的把指纹写进台账
    tmp2 = tempfile.mkdtemp(prefix='codesample-')
    old_dir = stability.STAB_DIR
    try:
        stability.STAB_DIR = tmp2
        rec = stability.sample()
        check('样本带代码指纹', len(rec.get('code') or '') == 12, str(rec.get('code')))
        stability.sample()
        rows = [json.loads(l) for l in open(
            os.path.join(tmp2, time.strftime('%Y-%m') + '.jsonl'))]
        check('同一份代码两次采样指纹相同',
              len({r.get('code') for r in rows}) == 1, str([r.get('code') for r in rows]))
    finally:
        stability.STAB_DIR = old_dir
        shutil.rmtree(tmp2, ignore_errors=True)

    # 分段与变更计数
    base = int(time.time()) - 12 * 600
    rows = (_rows_with_code(base, 6, 'aaaaaaaaaaaa')
            + _rows_with_code(base + 6 * 600, 6, 'bbbbbbbbbbbb'))
    cd = stability._code_spans(rows)
    check('两段代码切成两个 span', len(cd['spans']) == 2, str(cd['spans']))
    check('变更次数 = 1', cd['changes'] == 1, str(cd))
    check('当前指纹取最后一段', cd['fp'] == 'bbbbbbbbbbbb', str(cd))
    check('当前这段时长按最后一条样本算', cd['cur_h'] == 0.8, str(cd.get('cur_h')))
    check('老样本（没有 code 字段）不算一次变更',
          stability._code_spans(mkrows(1))['changes'] == 0,
          str(stability._code_spans(mkrows(1))))
    mixed = stability._code_spans(rows[:3] + mkrows(1) + rows[3:])
    check('缺字段的老样本不把 A→B 拆成两次变更', mixed['changes'] == 1, str(mixed['changes']))

    rep_same = stability.analyse(_rows_with_code(base, 12, 'cccccccccccc'))
    check('同一份代码：变更 0',
          rep_same['code']['changes'] == 0 and rep_same['code']['known'] == 1,
          str(rep_same['code']))
    check('同一份代码不报「代码变过」',
          not any('代码变过' in w for w in rep_same['warnings']), str(rep_same['warnings']))

    rep_ch = stability.analyse(rows)
    warns = ' '.join(rep_ch['warnings'])
    check('代码变过要报警', '代码变过' in warns, warns)
    check('报警写明当前指纹与已跑时长',
          'bbbbbbbbbbbb' in warns and '小时' in warns, warns)
    check('报警要求验收前冻结代码', '冻结' in warns, warns)
    check('结论行自带代码口径（只读结论的人不该被蒙）',
          '代码变过 1 次' in rep_ch['verdict']['reason'], rep_ch['verdict']['reason'])
    check('同一份代码的结论不写这条',
          '代码变过' not in rep_same['verdict']['reason'], rep_same['verdict']['reason'])
    txt = stability.render_text(rep_ch)
    check('文本有代码版本行', '代码版本：bbbbbbbbbbbb' in txt, txt[-600:])
    check('文本写明窗口内变更次数', '窗口内变更 1 次' in txt, txt[-600:])
    md = stability.render_markdown(rep_ch)
    check('Markdown 有代码版本表', '## 代码版本' in md and '| 指纹 |' in md, md[-800:])
    check('Markdown 表里当前指纹标「当前」', '**当前**' in md, md[-800:])
    check('Markdown 说明缺指纹的是本次改动前',
          '本次改动前' in stability.render_markdown(stability.analyse(mkrows(2))),
          stability.render_markdown(stability.analyse(mkrows(2)))[-500:])


def test_incident_since():
    """现场功能上线前的中断：没现场是必然的，不能变成永远亮着的告警。"""
    print('[16] 现场功能上线标记')
    rows = mkrows(2, interval=600, pid=111)
    k = len(rows) // 2
    for i, r in enumerate(rows):
        if i >= k:
            r['pid']['web'] = 222
            r['uptime_s'] = 60
    gt = rows[k]['ts'] - 120
    rep = stability.analyse(rows, guard_times=[gt], incident_since=gt + 3600)
    inc = rep['incidents']
    check('上线前的中断单独计数', inc['preexisting'] == 1 and inc['missing'] == 0, str(inc))
    check('上线前的中断不报「没留下现场」',
          not any('没留下现场' in w for w in rep['warnings']), str(rep['warnings']))
    t = stability.render_text(rep)
    check('文本写明「上线前」', '上线前' in t, t[-600:])
    rep2 = stability.analyse(rows, guard_times=[gt], incident_since=gt - 3600)
    check('上线后仍要报「没留下现场」',
          rep2['incidents']['missing'] == 1
          and any('没留下现场' in w for w in rep2['warnings']),
          str(rep2['incidents']) + str(rep2['warnings']))
    markdown = stability.render_markdown(rep2)
    check('Markdown 顶部也带「没留下现场」告警',
          '没留下现场' in markdown, markdown[:400])
    check('Markdown 汇总行点在线上后的那次',
          '- 故障现场：' in markdown and '已对上 0/1 次计划外中断' in markdown, markdown[-900:])

    tmp = tempfile.mkdtemp(prefix='inc-since-')
    old = stability.INCIDENT_DIR
    try:
        stability.INCIDENT_DIR = tmp
        check('没有标记时返回 None（按「该有现场」算）',
              stability.load_incident_since() is None)
        with open(os.path.join(tmp, stability.INCIDENT_SINCE), 'w') as f:
            f.write('1796466000\n')
        check('能读出标记', stability.load_incident_since() == 1796466000)
        with open(os.path.join(tmp, stability.INCIDENT_SINCE), 'w') as f:
            f.write('garbage')
        check('坏标记当没有（宁可多报）', stability.load_incident_since() is None)
    finally:
        stability.INCIDENT_DIR = old
        shutil.rmtree(tmp, ignore_errors=True)


def _host_rows(base, n, interval=600, pid=111, boot='aaaa1111',
               host_up0=100000, app_up0=500):
    """带主机开机身份的样本序列（host_uptime_s / boot）。"""
    rows = []
    for i in range(n):
        t = base + i * interval
        rows.append({
            'ts': t, 'iso': stability._iso(t),
            'comp': {'web': True, 'api': True, 'channel': None},
            'pid': {'web': pid, 'channel': None},
            'channel_enabled': False, 'disk_free_mb': 600000,
            'host_uptime_s': host_up0 + i * interval,
            'boot': boot, 'uptime_s': app_up0 + i * interval,
        })
    return rows


def test_host_reboot():
    """机器的洞不是应用的洞。

    应用层的读数（端口通不通、进程号、应用 uptime）只能回答「应用在不在」。
    NAS 重启那几分钟，采样脚本自己也在关机，台账上只留一个洞：读起来像
    「什么都没发生」——可用率 100%、断线 0 次，而服务其实谁也访问不到。
    更糟的是重启会让所有进程一起换号，旧归因把它记成「无记录重启（需排查）」，
    让人去查一个根本不存在的崩溃。
    """
    print('\n[新] 机器重启：整台机器不在 ≠ 应用崩了，但「连续运行」同样断开')
    base = _noon(2026, 12, 5)

    # A) 干净的序列：不误报
    rows = _host_rows(base, 30)
    rep = stability.analyse(rows, now=base + 30 * 600)
    check('无重启：0 次', rep['host']['count'] == 0, str(rep['host']))
    check('无重启：不出告警', not any('机器重启过' in w for w in rep['warnings']), str(rep['warnings']))
    check('无重启：文本不提机器重启', '机器重启：' not in stability.render_text(rep))

    # B) 中间重启一次（10 分钟一个点，重启后已运行 2 分钟）
    rows = _host_rows(base, 20)
    for i, r in enumerate(rows):
        if i >= 10:
            r['host_uptime_s'] = 120 + (i - 10) * 600
            r['boot'] = 'bbbb2222'
            r['pid'] = {'web': 222, 'channel': None}
            r['uptime_s'] = 60 + (i - 10) * 600
    rep = stability.analyse(rows, now=base + 20 * 600)
    h = rep['host']
    check('重启被识别', h['count'] == 1, str(h))
    ev = (h['events'] or [{}])[0]
    check('重启用 boot_id 判据', ev.get('how') == 'boot-id', str(ev))
    check('重启区间是相邻两个样本', ev.get('gap_min') == 10, str(ev))
    check('算出重启后已运行多久', abs((ev.get('since_up_min') or 0) - 2.0) < 0.2, str(ev))
    check('重启计入无观测时长', h['unobserved_min'] == 10, str(h))
    check('顶层告警点名机器重启', any('机器重启过 1 次' in w for w in rep['warnings']),
          str(rep['warnings']))
    check('告警说明不是应用崩了', any('不是应用崩了' in w for w in rep['warnings']),
          str(rep['warnings']))

    rr = rep['restarts']
    check('归因单列「机器重启」', rr.get('host_reboot') == 1, str(rr))
    check('不再算「无记录重启」', rr.get('unrecorded') == 0, str(rr))
    check('不再出「需排查」告警', not any('既没有维护窗口' in w for w in rep['warnings']),
          str(rep['warnings']))
    check('重启给它记了时刻', rr.get('host_reboot_at') and '→' in rr['host_reboot_at'][0], str(rr))

    txt = stability.render_text(rep)
    md = stability.render_markdown(rep)
    check('文本报表有「机器重启」一节', '机器重启：1 次' in txt, txt[:300])
    check('文本写明重启后已运行', '重启后已运行' in txt, txt[:300])
    check('文本归因含机器重启一栏', '机器重启 1' in txt, txt[:400])
    check('Markdown 有机器重启表', '### 机器重启' in md)
    check('Markdown 表里给判据', 'boot_id 变化' in md)
    check('结论行点名机器重启', '机器重启 1 次' in rep['verdict']['reason'], rep['verdict']['reason'])
    check('判定记录重启次数', rep['verdict'].get('host_reboots') == 1, str(rep['verdict']))

    # C) 重启同时留下 40 分钟采样洞：洞要标成「机器重启」而不是「关机/睡眠」
    rows = _host_rows(base, 10)
    tail = _host_rows(base + 10 * 600 + 40 * 60, 5, host_up0=0, boot='bbbb2222', pid=222)
    for i, r in enumerate(tail):
        r['host_uptime_s'] = 300 + i * 600
        r['uptime_s'] = 200 + i * 600
    rows += tail
    rep = stability.analyse(rows, now=base + 60 * 600)
    gaps = rep.get('sampling_gaps') or []
    check('识别出采样洞', len(gaps) >= 1, str(gaps))
    check('洞被标成机器重启', (gaps[0].get('cause') == 'host-reboot') if gaps else False, str(gaps[:1]))
    txt = stability.render_text(rep)
    check('文本里该洞写「机器重启」', '⟳ 机器重启' in txt, txt[-600:])
    md = stability.render_markdown(rep)
    check('Markdown 采样中断表指向机器重启表', '机器重启（见上表）' in md, md[-600:])

    # D) 机器关机三天再回来：识别为机器重启，且仍判「数据不足」（洞太大不能下结论）
    rows = _host_rows(base, 8)
    tail = _host_rows(base + 7 * 600 + 3 * 86400, 8, host_up0=0, boot='cccc3333', pid=333)
    for i, r in enumerate(tail):
        r['host_uptime_s'] = 120 + i * 600
        r['uptime_s'] = 90 + i * 600
    rows += tail
    rep = stability.analyse(rows, now=base + 3 * 86400 + 20 * 600)
    check('长关机也识别为机器重启', rep['host']['count'] == 1, str(rep['host']))
    check('长关机：无观测时长按天算', (rep['host']['unobserved_min'] or 0) > 24 * 60, str(rep['host']))
    check('长关机：判定仍是数据不足', rep['verdict']['status'] == 'insufficient',
          str(rep['verdict']))

    # E) 「连续运行」在机器重启处断开：14 天里重启一次，最长那段只有一半
    rows = _host_rows(base, 14 * 144 + 1)
    mid = 7 * 144
    for i, r in enumerate(rows):
        if i >= mid:
            r['host_uptime_s'] = 120 + (i - mid) * 600
            r['boot'] = 'dddd4444'
            r['pid'] = {'web': 444, 'channel': None}
            r['uptime_s'] = 60 + (i - mid) * 600
    rep = stability.analyse(rows, now=base + 14 * 86400)
    lr = rep['longest_run_h'] or 0
    check('最长连续运行被重启切段', 160 <= lr <= 176, 'lr=%.1f' % lr)
    check('14 天窗口仍能给出通过结论', rep['verdict']['status'] == 'pass', str(rep['verdict']))

    # F) 老样本没有主机字段 → 不参与判断（不把「加了字段」算成重启）
    rows = mkrows(2)
    rep = stability.analyse(rows)
    check('老样本不虚报重启', rep['host']['count'] == 0, str(rep['host']))

    # G) 只有一侧字段（读不到 /proc/uptime）→ 不猜
    rows = _host_rows(base, 10)
    for i, r in enumerate(rows):
        if i >= 5:
            r['host_uptime_s'] = None
    rep = stability.analyse(rows, now=base + 10 * 600)
    check('缺主机 uptime 时不乱判', rep['host']['count'] == 0, str(rep['host']))

    # H) 应用自己重启（主机 uptime 连续上涨）不能被当成机器重启
    rows = _host_rows(base, 20)
    for i, r in enumerate(rows):
        if i >= 10:
            r['pid'] = {'web': 555, 'channel': None}
            r['uptime_s'] = 30 + (i - 10) * 600
    rep = stability.analyse(rows, now=base + 20 * 600)
    check('应用重启不误判为机器重启', rep['host']['count'] == 0, str(rep['host']))
    check('应用重启仍按应用重启数', rep['restarts']['total'] == 1, str(rep['restarts']))

    # I) 重启期间守护日志里的 [DOWN] 不能归成「应用崩了」或「无法判断」
    tmp = tempfile.mkdtemp(prefix='stab-host-')
    old_sys = stability.SYS_LOG
    stability.SYS_LOG = os.path.join(tmp, 'sys.log')
    try:
        rows = _host_rows(base, 20)
        for i, r in enumerate(rows):
            if i >= 10:
                r['host_uptime_s'] = 120 + (i - 10) * 600
                r['boot'] = 'bbbb2222'
                r['pid'] = {'web': 222, 'channel': None}
                r['uptime_s'] = 60 + (i - 10) * 600
        # 真实时序：机器在两次采样之间重启，守护随后写下 [DOWN]，应用起来时写 [START]，
        # 这些行都落在「重启前那条样本 → 重启后第一条样本」之间。
        rt = rows[10]['ts']
        with open(stability.SYS_LOG, 'w') as f:
            f.write('%s [DOWN] 主站健康检查失败\n'
                    % stability._iso(rt - 240).replace('T', ' '))
            f.write('%s [START] 主站启动中(已 4s)，本轮采样跳过（不算断线）\n'
                    % stability._iso(rt - 120).replace('T', ' '))
        rep = stability.analyse(rows, now=base + 20 * 600)
        kinds = [(e.get('cause') or {}).get('kind') for e in (rep.get('sys_events') or [])]
        check('重启期的 [DOWN] 归成机器重启', 'host-reboot' in kinds, str(kinds))
        check('同期统计单列「机器重启」',
              any(k == 'host-reboot' for k, _ in (rep['sys_causes']['counts'])),
              str(rep['sys_causes']))
        check('说明里写「不是应用故障」',
              any('不是应用故障' in ((e.get('cause') or {}).get('text') or '')
                  for e in (rep.get('sys_events') or [])),
              str([e.get('cause') for e in (rep.get('sys_events') or [])]))
    finally:
        stability.SYS_LOG = old_sys
        shutil.rmtree(tmp, ignore_errors=True)


def test_self_heal_counts():
    """内存自愈不是断线，但也不是「没发生」：进结论、切「连续运行」、超量判不过。

    2026-12-05 实测：app.py 的 RSS 涨到 8.8G，探活超时，守护拉起；同一小时里
    RSS 曲线从 5.1G 一路涨到 7G。内存自愈这一档最容易骗人——服务一直活着、
    可用率 100%、断线 0 次，旧报表只把它写在归因行第 3 个数字里；14 天后
    结论行说「通过」，读者不会知道进程其实被 RSS 保险重启了 20 次。
    """
    print('[17] 内存自愈：非断线，但会打断「连续运行」')

    def rss_win(ev_ts):
        return {'ts_start': ev_ts - 500, 'ts_end': ev_ts - 10,
                'from': stability._iso(ev_ts - 500), 'to': stability._iso(ev_ts - 10),
                'minutes': 8.2, 'reason': 'rss-7900mb', 'ok': True,
                'pid': 111, 'source': 'jsonl'}

    # A) 分类与报表：rss-* 是内存自愈，既不是计划内维护，也不是断线
    rows = mkrows(2, pid=111)
    k = len(rows) // 2
    for i, r in enumerate(rows):
        if i >= k:
            r['pid']['web'] = 222
    ev_ts = rows[k]['ts']
    rep = stability.analyse(rows, windows=[rss_win(ev_ts)])
    check('rss-* 归为内存自愈', rep['restarts']['self_heal'] == 1, str(rep['restarts']))
    check('内存自愈不算计划内维护', rep['maintenance']['count'] == 0, str(rep['maintenance']))
    check('内存自愈不算断线', rep['verdict']['outages'] == 0, str(rep['verdict']))
    check('自愈窗口的样本仍算 100% 可用',
          rep['components']['web']['availability_pct'] == 100.0,
          str(rep['components']['web']))
    check('结论行写出内存自愈次数', '内存自愈 1 次' in rep['verdict']['reason'],
          rep['verdict']['reason'])
    check('告警写明「不是断线」',
          any('内存自愈' in w and '不是断线' in w for w in rep['warnings']),
          str(rep['warnings']))
    lr = rep['longest_run_h'] or 0
    check('「连续运行」在内存自愈处断开', lr <= 25, 'lr=%.1f' % lr)
    txt = stability.render_text(rep)
    check('文本写出内存自愈时刻', '内存自愈：1 次' in txt, txt[-500:])
    md = stability.render_markdown(rep)
    check('Markdown 归因表有内存自愈', '| 内存自愈 | 1 |' in md, md[-900:])

    # A2) 混排：一次计划内 + 一次自愈 → 「维护」只数计划内，自愈单独一档
    rows2 = mkrows(2, pid=111)
    k1, k2 = len(rows2) // 3, 2 * len(rows2) // 3
    for i, r in enumerate(rows2):
        if i >= k1:
            r['pid']['web'] = 222
        if i >= k2:
            r['pid']['web'] = 333
    wplan = {'ts_start': rows2[k1]['ts'] - 500, 'ts_end': rows2[k1]['ts'] - 10,
             'from': stability._iso(rows2[k1]['ts'] - 500),
             'to': stability._iso(rows2[k1]['ts'] - 10),
             'minutes': 8.2, 'reason': 'deploy-测试', 'ok': True,
             'pid': 111, 'source': 'jsonl'}
    rep = stability.analyse(rows2, windows=[wplan, rss_win(rows2[k2]['ts'])])
    check('计划内与自愈混排：维护只数计划内',
          rep['maintenance']['count'] == 1, str(rep['maintenance']))
    check('混排：自愈与计划内各自计数',
          rep['restarts']['self_heal'] == 1 and rep['restarts']['planned'] == 1,
          str(rep['restarts']))

    # B) 14 天里 2 次自愈仍在容忍内（和断线同一量级）
    rows = mkrows(14, pid=111)
    marks = [len(rows) // 3, 2 * len(rows) // 3]
    wins = []
    for j, kk in enumerate(marks):
        for i, r in enumerate(rows):
            if i >= kk:
                r['pid']['web'] = 300 + j
        wins.append(rss_win(rows[kk]['ts']))
    rep = stability.analyse(rows, windows=wins)
    v = rep['verdict']
    check('两次自愈仍判通过', v['status'] == 'pass', str(v))
    check('通过结论也报自愈次数', '内存自愈 2 次' in v['reason'], v['reason'])
    check('verdict 带 self_heal', v['self_heal'] == 2, str(v))

    # C) 超过 2 次 → 不通过：可用率仍是 100%，但「连续运行」不成立
    rows = mkrows(14, pid=111)
    marks = [len(rows) // 4, len(rows) // 2, 3 * len(rows) // 4]
    wins = []
    for j, kk in enumerate(marks):
        for i, r in enumerate(rows):
            if i >= kk:
                r['pid']['web'] = 400 + j
        wins.append(rss_win(rows[kk]['ts']))
    rep = stability.analyse(rows, windows=wins)
    v = rep['verdict']
    check('三次自愈判不通过', v['status'] == 'fail', str(v))
    check('不通过原因点名内存自愈', '内存自愈重启 3 次' in v['reason'], v['reason'])
    check('可用率仍是 100%（不是断线）', v['min_availability_pct'] == 100.0, str(v))
    check('最长运行被自愈切成约 1/4',
          (rep['longest_run_h'] or 0) <= 24 * 4, str(rep['longest_run_h']))


def main():

    tmp = tempfile.mkdtemp(prefix='stab-test-')
    old_dir = stability.STAB_DIR
    stability.STAB_DIR = tmp
    try:
        print('[1] 采样落盘')
        rec = stability.sample()
        path = os.path.join(tmp, time.strftime('%Y-%m') + '.jsonl')
        check('样本文件已生成', os.path.exists(path), path)
        last = json.loads(open(path).read().strip().split('\n')[-1])
        for k in ('ts', 'iso', 'comp', 'lat', 'pid', 'channel_enabled'):
            check('字段 %s' % k, k in last)
        check('web 采样为布尔', last['comp']['web'] in (True, False))
        check('进程号识别到本项目的 app.py', last.get('pid', {}).get('web') is not None,
              str(last.get('pid')))
        check('磁盘余量有数', isinstance(last.get('disk_free_mb'), int))
        # 应用层的样本证明不了「机器在不在」：NAS 重启那几分钟采样脚本自己也在关机。
        # 所以每点必须带主机自己的开机身份，否则机器重启在台账上就是一个无声的洞。
        check('样本带主机运行时长', isinstance(last.get('host_uptime_s'), (int, float)),
              str(last.get('host_uptime_s')))
        check('样本带本次开机身份', isinstance(last.get('boot'), str) and len(last['boot']) >= 4,
              str(last.get('boot')))
        check('主机 uptime 与 boot_id 都读得到真值',
              stability._host_uptime_s() and stability._boot_id())

        print('[2] 全部在线 14 天')
        rep = stability.analyse(mkrows(14))
        check('可用率 100%', rep['components']['web']['availability_pct'] == 100.0,
              str(rep['components']['web']['availability_pct']))
        check('0 次断线', rep['components']['web']['outages'] == 0)
        check('结论 pass', rep['verdict']['status'] == 'pass', str(rep['verdict']))
        check('天数约 14', 13.9 <= rep['verdict']['days'] <= 14.1, str(rep['verdict']['days']))

        print('[3] 一次 20 分钟断线')
        now = int(time.time())
        rows = mkrows(14, down=[('web', now - 3600, now - 3600 + 1200)])
        rep = stability.analyse(rows)
        c = rep['components']['web']
        check('算 1 次断线', c['outages'] == 1, str(c['outages']))
        check('停机约 20 分钟', 19 <= c['downtime_min'] <= 21, str(c['downtime_min']))
        check('可用率 99.9%+', c['availability_pct'] > 99.8, str(c['availability_pct']))
        check('事件带恢复时间', rep['outages'][0].get('end_iso') is not None)
        check('结论仍 pass', rep['verdict']['status'] == 'pass')

        print('[4] 断线 3 次 → fail')
        rows = mkrows(14)
        # 三段各 3 个采样点（30 分钟），间隔 ≥ 2 小时，明确是三次独立断线
        for lo in (0.3, 0.55, 0.8):
            base = int(len(rows) * lo)
            for i in range(base, base + 3):
                rows[i]['comp']['web'] = False
        rep = stability.analyse(rows)
        check('3 次断线', rep['verdict']['outages'] == 3, str(rep['verdict']['outages']))
        check('结论 fail', rep['verdict']['status'] == 'fail', rep['verdict']['reason'])
        with open(os.path.join(tmp, time.strftime('%Y-%m') + '.jsonl'), 'w') as f:
            for r in rows:
                f.write(json.dumps(r) + '\n')
        code, out = run_main(['--report', '14', '--json'])
        check('不达标退出码 1', code == 1, 'exit=%s' % code)
        check('JSON 可解析', json.loads(out)['verdict']['status'] == 'fail')

        print('[5] 不足 14 天 → in-progress')
        rep = stability.analyse(mkrows(3))
        check('结论 in-progress', rep['verdict']['status'] == 'in-progress', str(rep['verdict']))
        check('文案说明还差几天', '需满' in rep['verdict']['reason'])

        print('[6] 通道未启用 / 启用后不通')
        rep = stability.analyse(mkrows(14))
        check('未启用组件标记 tracked=False', rep['components']['channel']['tracked'] is False)
        check('未启用不进断线统计', rep['verdict']['outages'] == 0)
        rows = mkrows(14, channel=True)
        for r in rows[-30:]:
            r['comp']['channel'] = False
        rep = stability.analyse(rows)
        check('启用后不通算断线', rep['components']['channel']['outages'] == 1,
              str(rep['components']['channel']['outages']))
        check('通道事件进入总账', any(e['component'] == 'channel' for e in rep['outages']))

        print('[7] 漏采识别')
        rows = mkrows(2)
        rows = [r for r in rows[:100]] + [r for r in rows[-20:]]
        rep = stability.analyse(rows)
        check('识别到采样中断', rep['sampling']['gaps'] >= 1, str(rep['sampling']))
        check('给出中断明细', rep.get('sampling_gaps'))

        print('[8] 重启计数')
        rows = mkrows(1, interval=600)
        for i, r in enumerate(rows):
            if i >= len(rows) // 2:
                r['uptime_s'] = 100          # uptime 回落 → web 重启一次
        rep = stability.analyse(rows)
        check('web 重启计到 1 次', rep['components']['web']['restarts'] == 1,
              str(rep['components']['web']['restarts']))
        rows = mkrows(1, interval=600, pid=111)
        for i, r in enumerate(rows):
            if i >= len(rows) // 2:
                r['pid']['web'] = 222
                r['uptime_s'] = r['uptime_s'] + 1     # 进程号变但 uptime 没回落
        rep = stability.analyse(rows)
        check('仅进程号变化也计入重启', rep['components']['web']['restarts'] == 1,
              str(rep['components']['web']['restarts']))

        print('[9] 空数据与退出码')
        rep = stability.analyse([])
        check('无数据状态', rep['verdict']['status'] == 'no-data')
        shutil.rmtree(tmp, ignore_errors=True)
        code, out = run_main(['--report', '14', '--json'])
        check('空目录出报表不崩', code == 2, 'exit=%s' % code)
        check('空数据给人看的提示', '还没有数据' in run_main(['--report', '14'])[1])

        print('[10] 同期系统记录（断线原因线索）')
        os.makedirs(tmp, exist_ok=True)
        syslog = os.path.join(tmp, 'sys.log')
        now2 = int(time.time())
        with open(syslog, 'w') as f:
            f.write('%s [DOWN] 主站健康检查失败\n' % stability._iso(now2 - 1800).replace('T', ' '))
            f.write('%s [DOWN] 主站健康检查失败\n' % stability._iso(now2 - 86400 * 30).replace('T', ' '))
        old_log = stability.SYS_LOG
        stability.SYS_LOG = syslog
        try:
            rep = stability.analyse(mkrows(0.3, down=[('web', now2 - 1800, now2 - 1700)]))
            check('捡到窗口内的 [DOWN]', len(rep['sys_events']) == 1, str(rep['sys_events']))
            check('窗口外的 [DOWN] 不捡', all('[DOWN]' in e['line'] for e in rep['sys_events']))
            txt = stability.render_text(rep)
            check('报表里出现系统记录', '同期系统记录' in txt)
        finally:
            stability.SYS_LOG = old_log

        print('[11] 报表文本可读')
        stability.STAB_DIR = tmp
        os.makedirs(tmp, exist_ok=True)
        rows = mkrows(14, down=[('web', now - 3600, now - 3000)])
        with open(os.path.join(tmp, time.strftime('%Y-%m') + '.jsonl'), 'w') as f:
            for r in rows:
                f.write(json.dumps(r) + '\n')
        rep = stability.analyse(stability._load(14))
        text = stability.render_text(rep)
        check('含标题', '稳定性台账' in text)
        check('含组件表头', '可用率' in text)
        check('含结论', '结论' in text)
        print('  --- 报表样例 ---')
        for line in text.split('\n'):
            print('  | ' + line)
    finally:
        stability.STAB_DIR = old_dir
        shutil.rmtree(tmp, ignore_errors=True)

        # 这一节在上一节 finally 之后：tmp 已被删、STAB_DIR 已恢复，所以自己再铺一份
        tmp2 = tempfile.mkdtemp(prefix='stab-trend-')
        old_dir2 = stability.STAB_DIR
        stability.STAB_DIR = tmp2

        def write_rows(rows, name=None):
            path = os.path.join(tmp2, name or (time.strftime('%Y-%m') + '.jsonl'))
            with open(path, 'w') as f:
                for r in rows:
                    f.write(json.dumps(r) + '\n')
            return path

        print('[12] 按天趋势、资源趋势与 Markdown 报表')
        write_rows(mkrows(3))
        rep = stability.analyse(mkrows(3))
        check('按天聚合出多天', len(rep['daily']) >= 3, str(len(rep['daily'])))
        check('每天样本数合计等于总样本',
              sum(d['samples'] for d in rep['daily']) == rep['samples'])
        check('全天在线时 web 每天 100%',
              all(d['availability_pct']['web'] == 100.0 for d in rep['daily']))
        txt = stability.render_text(rep)
        check('报表里有按天趋势', '按天趋势' in txt)
        check('报表里有资源趋势', '资源趋势' in txt)

        now3 = int(time.time())
        rep = stability.analyse(mkrows(2, down=[('web', now3 - 3600, now3 - 1800)]))
        last_day = rep['daily'][-1]['availability_pct']['web']
        check('掉线当天 web 可用率低于 100', last_day is not None and last_day < 100.0, str(last_day))

        rows = mkrows(0.2)
        for r in rows:
            r['rss_mb'] = 6000.0
        rep = stability.analyse(rows)
        check('窗口不足一天不给日均', rep['resources']['rss']['per_day'] is None)
        check('窗口不足一天不误报泄漏', rep['resources']['rss']['leak_suspect'] is False)

        # 半天到一天这一档必须不炸：per_day 在这里是「算出来的数」，
        # 但早年只有 >=1 天才算，于是 leak_suspect 那一行拿 None 跟 300 比，
        # ./kb.sh stability 直接 TypeError（台账 Q-53）。
        rows = mkrows(0.7)
        for i, r in enumerate(rows):
            r['rss_mb'] = 1000.0 + i * 2       # 0.7 天涨 200MB：日均 ~286MB、涨幅 20%
        rep = stability.analyse(rows)
        rss_mid = rep['resources']['rss']
        check('半天到一天能算出日均（不再是 None）', rss_mid['per_day'] is not None,
              str(rss_mid['per_day']))
        check('半天到一天不误报泄漏（涨幅未到五成）', rss_mid['leak_suspect'] is False)
        write_rows(rows)                      # 让 CLI 也吃这一档数据
        code, out = run_main(['--report', '14'])
        check('半天窗口跑 CLI 不崩', code == 0, 'exit=%s %s' % (code, out[-200:]))
        write_rows(mkrows(3))                 # 复原，后面 --md 那一节还要用

        rows = mkrows(3)
        for i, r in enumerate(rows):
            r['rss_mb'] = 1000.0 + i * 10        # 三天涨 4.3GB，日均 >300MB
        rep = stability.analyse(rows)
        rss = rep['resources']['rss']
        check('算出日均增长', rss['per_day'] is not None and rss['per_day'] > 300, str(rss['per_day']))
        check('标出疑似泄漏', rss['leak_suspect'] is True)
        check('报表里出现泄漏告警', '疑似泄漏' in stability.render_text(rep))

        check('sparkline 满格', stability._sparkline([100]) == '█')
        check('sparkline 最低格', stability._sparkline([0]) == '▁')
        check('sparkline 缺数据留空', stability._sparkline([100, None, 100]) == '█ █')

        md_path = os.path.join(tmp2, 'report.md')
        code, out = run_main(['--report', '14', '--md', md_path])
        check('--md 正常退出', code == 0, 'exit=%s' % code)
        md = open(md_path).read() if os.path.exists(md_path) else ''
        check('Markdown 有组件表', '| 组件 |' in md, out[:120])
        check('Markdown 有按天表', '## 按天' in md)
        check('Markdown 有结论', '## 结论' in md)

        stability.STAB_DIR = old_dir2
        shutil.rmtree(tmp2, ignore_errors=True)

    test_instrument_health()
    test_starting_not_outage()
    test_daily_matches_overall()
    test_sys_causes()
    test_restart_attribution()
    test_incident_evidence()
    test_code_fingerprint()
    test_incident_since()
    test_host_reboot()
    test_self_heal_counts()

    print('\n%d 通过 / %d 失败' % (PASS, FAIL))
    if FAILED:
        print('失败项: ' + ', '.join(FAILED))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
