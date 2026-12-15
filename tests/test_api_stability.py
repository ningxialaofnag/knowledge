#!/usr/bin/env python3
"""tests/test_api_stability.py — B7 接口稳定回归（离线部分）。

钉住：
  1. /api/about 列出的 /api/version 真的存在且版本一致；
  2. inventory() 并发冷启动只扫一次盘（single-flight），其余等它完成后读缓存；
  3. 统计失败时前端占位不写死 0 的约定保留（源码断言）。

跑法：./venv/bin/python tests/test_api_stability.py
"""
import os
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import app as app_mod  # noqa: E402
import config  # noqa: E402
import insights  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    c = app_mod.app.test_client()
    r = c.get('/api/version')
    d = r.get_json() or {}
    check('/api/version 200', r.status_code == 200, r.status_code)
    check('版本与 config 一致', d.get('version') == config.VERSION, d)
    about = c.get('/api/about').get_json() or {}
    check('/api/about 仍列 version', '/api/version' in (about.get('endpoints') or []))

    # inventory 并发冷启动 single-flight
    calls = []
    old_cache = dict(insights._cache)
    old_scan, old_ing, old_states, old_pages = (
        insights._scan_workdocs, insights._docs_ingested,
        insights._load_states, insights.load_kpages)

    def fake_scan():
        calls.append(1)
        time.sleep(0.25)
        return []

    try:
        insights._cache.update({'ts': 0, 'data': None})
        insights._scan_workdocs = fake_scan
        insights._docs_ingested = lambda include_archives=False: set()
        insights._load_states = lambda: (set(), set(), {}, {})
        insights.load_kpages = lambda force=False: []
        with ThreadPoolExecutor(max_workers=8) as ex:
            list(ex.map(lambda _: insights.inventory(), range(8)))
        check('8 个并发只扫一次盘', len(calls) == 1, len(calls))
        check('并发后缓存有数据', insights._cache['data'] is not None)
    finally:
        insights._scan_workdocs, insights._docs_ingested = old_scan, old_ing
        insights._load_states, insights.load_kpages = old_states, old_pages
        insights._cache.clear()
        insights._cache.update(old_cache)

    src = open(os.path.join(BASE, 'templates/main.html'), encoding='utf-8').read()
    check('首屏 KPI 不再写死 0', 'id="kDoc" data-initial="1" style="color:#ff8a8a">—<' in src)
    check('失败时显示统计暂不可用', 'setStatsUnavailable' in src)
    check('重复 GET 会复用进行中的请求', '_API_INFLIGHT' in src)
    check('首页轮询已放宽到 10 秒', "CURRENT_PAGE==='dash')loadStats();},10000" in src)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
