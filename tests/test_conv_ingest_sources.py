#!/usr/bin/env python3
"""A-2.0.83：对话同步的每一种来源都必须进入检索库，且 source 前缀与写作取素材一致。

回归 2026-12-29 发现的遗漏：豆包归档了 416 天 / 13560 条消息，但 chunk_and_ingest
只放行 dsh:/bus/xiaomi，豆包一条都没入库；xiaomi 还写错到了 对话/dsh 前缀，
写作按「小蜜」点名取素材（对话/xiaomi）时取不到。

跑法：./venv/bin/python tests/test_conv_ingest_sources.py
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import types

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import dsh_conv_sync as d  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix='conv_sources_')
    saved_dir, saved_wiki = d.CONV_DIR, sys.modules.get('wiki_engine')
    ingested, deleted = [], []

    class FakeWiki:
        def ingest(self, text, source, doc_type='md', meta=None):
            ingested.append((source, text))

        def delete_source(self, source):
            deleted.append(source)
            return 1

    try:
        d.CONV_DIR = tmp
        sys.modules['wiki_engine'] = FakeWiki()
        day = {
            '2026-12-29': [
                {'session': 'dsh:abcdef12-0000', 'role': 'user', 'time': '09:00',
                 'ts': 1, 'text': 'DSH 关键内容：关于青松九号项目排期的详细讨论记录，必须入库。'},
                {'session': 'doubao:12839238943746', 'role': 'user', 'time': '09:01',
                 'ts': 2, 'text': '豆包关键内容：关于蓝鲸七号项目方案的详细讨论记录，必须入库检索。'},
                {'session': 'xiaomi:abc12345', 'role': 'user', 'time': '09:02',
                 'ts': 3, 'text': '小蜜关键内容：关于白鹭八号项目计划的详细讨论记录，必须入库检索。'},
            ]
        }
        for name, rows in day.items():
            with open(os.path.join(tmp, name + '.json'), 'w', encoding='utf-8') as f:
                json.dump(rows, f, ensure_ascii=False)

        legacy_xm = '对话/dsh/2026-12-28#xmabc123-00'
        legacy_bus = '对话/dsh/2026-12-28#bus-00'
        state = {'chunks': {legacy_xm: 'h1', legacy_bus: 'h2'}}
        d.chunk_and_ingest(state, verbose=False)

        sources = [s for s, _ in ingested]
        db_tag = 'db' + hashlib.sha1('doubao:12839238943746'.encode()).hexdigest()[:6]
        check('dsh 写入 对话/dsh',
              '对话/dsh/2026-12-29#abcdef12-00' in sources, sources)
        check('豆包写入 对话/豆包（不再遗漏）',
              f'对话/豆包/2026-12-29#{db_tag}-00' in sources, sources)
        check('小蜜写入 对话/xiaomi（与写作取素材前缀一致）',
              '对话/xiaomi/2026-12-29#xmabc123-00' in sources, sources)
        check('旧前缀 xiaomi/bus 块被清理',
              legacy_xm in deleted and legacy_bus in deleted
              and legacy_xm not in state['chunks'] and legacy_bus not in state['chunks'],
              (deleted, list(state['chunks'])))
        check('幂等：再跑一次不重复写入',
              d.chunk_and_ingest(state, verbose=False) == 0, ingested)
        check('state 记录三种新来源',
              all(k in state['chunks'] for k in sources), list(state['chunks']))
    finally:
        d.CONV_DIR = saved_dir
        if saved_wiki is None:
            sys.modules.pop('wiki_engine', None)
        else:
            sys.modules['wiki_engine'] = saved_wiki
        shutil.rmtree(tmp, ignore_errors=True)

    if FAILS:
        print(f'\nFAILED: {FAILS}')
        return 1
    print('\nALL OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
