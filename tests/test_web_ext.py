#!/usr/bin/env python3
"""web_ext.py + templates/extlib.html 自测。

覆盖两种情况：
1. 独立 Flask app 注册 web_ext：extlib 缺失时所有接口也必须 200 + ok:false，不能 500；
2. 真实 app.py 注册 web_ext 后：/、/extlib、/agent 渲染 200，菜单入口可见。

运行：./venv/bin/python tests/test_web_ext.py
"""
import importlib.util
import os
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from flask import Flask

import web_ext

RESULTS = []


def check(name, response, expected=200, tokens=None, forbid=None):
    body = response.get_data(as_text=True)
    data = None
    try:
        data = response.get_json()
    except Exception:
        pass
    ok = response.status_code == expected
    detail = ''
    if ok and tokens:
        missing = [tok for tok in tokens if tok not in body]
        if missing:
            ok = False
            detail = '缺少 ' + repr(missing)
    if ok and forbid:
        found = [tok for tok in forbid if tok in body]
        if found:
            ok = False
            detail = '出现禁止内容 ' + repr(found)
    if ok and data is not None:
        detail = 'ok=%r' % data.get('ok')
        if 'error' in data and data.get('ok') is False:
            detail += ' error=' + str(data.get('error'))[:80]
    RESULTS.append((name, response.status_code, expected, ok, detail))
    print('%-38s %3s (expect %s)  %s  %s' % (
        name, response.status_code, expected, 'PASS' if ok else 'FAIL', detail))
    return data, ok


def main():
    print('=' * 100)
    print('A. 独立 Flask app（extlib 当前已就绪：真实实现）')
    print('=' * 100)

    app = Flask(__name__)
    web_ext.register(app)
    web_ext.register(app)  # 重复注册应无副作用
    app.config['TESTING'] = True
    client = app.test_client()

    resp = client.get('/extlib')
    check('GET /extlib', resp, 200,
          tokens=['行业标准库', '学术文献库', '采集设置', '采集记录', '文档列表', '立即采集', '下次预计'],
          forbid=['<script src=', 'cdn.'])

    data, _ = check('GET /api/extlib/stats', client.get('/api/extlib/stats'), 200)
    stats_ok = bool(data and data.get('ok'))
    print('    extlib.stats 可用:', stats_ok)

    check('GET /api/extlib/docs', client.get('/api/extlib/docs?cat=std&status=current&limit=5'), 200)
    check('GET /api/extlib/schedule', client.get('/api/extlib/schedule'), 200)

    check('POST schedule weekday=7（越界）',
          client.post('/api/extlib/schedule', json={'enabled': True, 'weekday': 7, 'hour': 1, 'minute': 0}),
          400)
    check('POST schedule hour=24（越界）',
          client.post('/api/extlib/schedule', json={'enabled': True, 'weekday': 1, 'hour': 24, 'minute': 0}),
          400)
    check('POST schedule minute=60（越界）',
          client.post('/api/extlib/schedule', json={'enabled': True, 'weekday': 1, 'hour': 1, 'minute': 60}),
          400)

    sched_data = client.get('/api/extlib/schedule').get_json() or {}
    if sched_data.get('ok'):
        sched = sched_data.get('schedule') or {}
        payload = {'enabled': bool(sched.get('enabled', True)),
                   'weekday': int(sched.get('weekday', 6)),
                   'hour': int(sched.get('hour', 1)),
                   'minute': int(sched.get('minute', 0))}
        # 原样写回，不改变真实配置
        check('POST schedule 合法值', client.post('/api/extlib/schedule', json=payload), 200)
    else:
        check('POST schedule 合法值（extlib 缺失→ok:false）',
              client.post('/api/extlib/schedule', json={'enabled': True, 'weekday': 6, 'hour': 1, 'minute': 0}),
              200)

    check('POST toggle 未知 cat',
          client.post('/api/extlib/toggle', json={'cat': 'bogus', 'enabled': True}), 400)

    if stats_ok:
        # 先记录原状态，测试后还原，避免污染真实开关
        state = (data or {}).get('state') or {}
        original = state.get('std', {}).get('enabled', True)
        toggle = client.post('/api/extlib/toggle', json={'cat': 'std', 'enabled': not original})
        check('POST toggle 已知 cat', toggle, 200)
        client.post('/api/extlib/toggle', json={'cat': 'std', 'enabled': original})
    else:
        check('POST toggle 已知 cat（extlib 缺失→ok:false）',
              client.post('/api/extlib/toggle', json={'cat': 'std', 'enabled': False}), 200)

    try:
        has_collector = importlib.util.find_spec('extlib.collector') is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        has_collector = False
    if has_collector:
        # 用桩替换 collector.run，验证「后台线程 + 立即返回」，且不触发真实联网采集。
        import extlib.collector as collector
        original_run = collector.run

        def fake_run(*args, **kwargs):
            time.sleep(0.25)
            return {
                'run_id': 'test_manual_run',
                'started': '2026-12-06T13:00:00',
                'ended': '2026-12-06T13:00:01',
                'trigger': kwargs.get('trigger', 'manual'),
                'sources': [{'key': 'stub', 'name': '测试来源', 'category': 'std',
                             'fetched': 1, 'ingested': 1, 'skipped': 0, 'failed': 0,
                             'errors': []}],
                'totals': {'sources': 1, 'fetched': 1, 'ingested': 1,
                           'skipped': 0, 'failed': 0, 'errors': 0},
            }

        collector.run = fake_run
        started_at = time.time()
        run_resp = client.post('/api/extlib/run', json={})
        elapsed = time.time() - started_at
        run_data, run_ok = check('POST /api/extlib/run（后台线程）', run_resp, 200)
        immediate = bool(run_data and run_data.get('started') is True)
        nonblocking = elapsed < 1.0
        verdict = run_ok and immediate and nonblocking
        RESULTS.append(('run 立即返回 + started=True', 200, 200, verdict,
                        'elapsed=%.3fs started=%r' % (elapsed, run_data and run_data.get('started'))))
        print('%-38s %3s (expect 200)  %s  elapsed=%.3fs started=%r' % (
            'run 立即返回 + started=True', run_resp.status_code,
            'PASS' if verdict else 'FAIL', elapsed, run_data and run_data.get('started')))

        status = {}
        for _ in range(50):
            status = client.get('/api/extlib/run_status').get_json() or {}
            if not status.get('running'):
                break
            time.sleep(0.1)
        finished = not status.get('running') and status.get('run_id') == 'test_manual_run'
        RESULTS.append(('run 后台完成', 200, 200, finished,
                        'run_id=%r error=%r' % (status.get('run_id'), status.get('error'))))
        print('%-38s %3s (expect 200)  %s  run_id=%r error=%r' % (
            'run 后台完成', 200, 'PASS' if finished else 'FAIL',
            status.get('run_id'), status.get('error')))
        collector.run = original_run
    else:
        check('POST /api/extlib/run（extlib 缺失→ok:false）',
              client.post('/api/extlib/run', json={}), 200)

    check('GET /api/extlib/run_status', client.get('/api/extlib/run_status'), 200)
    check('GET /api/extlib/runs', client.get('/api/extlib/runs?limit=5'), 200)

    check('POST delete 缺少 id',
          client.post('/api/extlib/delete', json={}), 400)
    check('POST delete 不存在 id',
          client.post('/api/extlib/delete', json={'id': '__web_ext_test_missing__'}), 200)
    check('POST approve 缺少 id',
          client.post('/api/extlib/approve', json={}), 400)
    check('POST approve 不存在 id',
          client.post('/api/extlib/approve', json={'id': '__web_ext_test_missing__'}), 200)

    print()
    print('=' * 100)
    print('B. 真实 app.py 注册 web_ext（/ 与 /extlib 渲染）')
    print('=' * 100)

    import app as site
    web_ext.register(site.app)
    site.app.config['TESTING'] = True
    site_client = site.app.test_client()

    # 12-12（0.0.27）外部采集库不再占左侧菜单，改成设置页 01 卡里点进去（go('extlib')），
    # 所以这里认得是站内跳转，不再是 <a href="extlib">。
    check('GET /（主界面）', site_client.get('/'), 200,
          tokens=['知识中枢', '系统设置', '外部采集库', "go('extlib'"])
    check('GET /extlib（真实 app）', site_client.get('/extlib'), 200,
          tokens=['采集设置', '下次预计', '立即采集'])
    # P2-T2：/agent 直接访问回到主站统一外壳；内容页走 /agent?embed=1。
    agent_resp = site_client.get('/agent')
    if agent_resp.status_code in (200, 302):
        check('GET /agent（回到主站外壳）', agent_resp, 302)
        check('GET /agent?embed=1（办公助手内容）',
              site_client.get('/agent?embed=1'), 200, tokens=['外部采集库', '?page=extlib'])
    else:
        print('%-38s %3s  跳过（本环境未注册 /agent）' % ('GET /agent', agent_resp.status_code))

    print()
    print('=' * 100)
    print('C. 模拟 extlib 缺失（替换 web_ext._import 抛 ImportError）')
    print('=' * 100)

    real_import = web_ext._import

    def missing_import(name):
        raise ModuleNotFoundError("No module named '%s'" % name)

    web_ext._import = missing_import
    try:
        degraded = Flask(__name__)
        web_ext.register(degraded)
        degraded.config['TESTING'] = True
        dc = degraded.test_client()
        check('GET /extlib（extlib 缺失）', dc.get('/extlib'), 200,
              tokens=['行业标准库', '采集设置', '文档列表'])

        for name, resp in [
            ('GET stats', dc.get('/api/extlib/stats')),
            ('GET docs', dc.get('/api/extlib/docs')),
            ('GET schedule', dc.get('/api/extlib/schedule')),
            ('POST schedule', dc.post('/api/extlib/schedule',
                                      json={'enabled': True, 'weekday': 1, 'hour': 2, 'minute': 3})),
            ('POST toggle', dc.post('/api/extlib/toggle',
                                    json={'cat': 'std', 'enabled': False})),
            ('POST run', dc.post('/api/extlib/run', json={})),
            ('POST delete', dc.post('/api/extlib/delete', json={'id': 'x'})),
            ('POST approve', dc.post('/api/extlib/approve', json={'id': 'x'})),
        ]:
            body = resp.get_json()
            ok = resp.status_code == 200 and body is not None and body.get('ok') is False
            RESULTS.append((name + '（extlib 缺失）', resp.status_code, 200, ok,
                            'ok=%r error=%r' % (body and body.get('ok'),
                                                (body or {}).get('error', ''))))
            print('%-38s %3s (expect 200)  %s  ok=%r error=%s' % (
                name + '（extlib 缺失）', resp.status_code, 'PASS' if ok else 'FAIL',
                body and body.get('ok'), str((body or {}).get('error', ''))[:60]))
    finally:
        web_ext._import = real_import

    print()
    failed = [row for row in RESULTS if not row[3]]
    print('=' * 100)
    print('合计 %d 项，通过 %d，失败 %d' % (len(RESULTS), len(RESULTS) - len(failed), len(failed)))
    if failed:
        for row in failed:
            print('FAIL:', row)
        return 1
    if not has_collector:
        print('说明：extlib/ 当前仅有空 __init__.py，因此 stats/docs/toggle/delete/approve/run')
        print('      均返回 HTTP 200 + ok:false，符合“模块缺失不崩栈”的要求。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
