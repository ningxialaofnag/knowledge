#!/usr/bin/env python3
"""tests/test_extlib.py — 外部采集库（extlib）纯离线测试。

不依赖网络：HTTP 抓取一律用桩替换（测试里只保留 fetcher 的纯函数校验），
LanceDB 用临时目录 + 临时表名，绝不碰正式库的 documents 表。

覆盖：
1. 去重（source_url + content_hash）
2. 版本替换与作废（std_no + impl_date）
3. search 不外露 superseded（但 include_superseded=True 可查）
4. 库开关 enabled → is_enabled
5. list_docs / delete_doc / set_status / stats
6. collector 增量与失败重试（桩 fetch 抛异常也要跑完并记 errors）
7. runs.json / 按天日志落盘（并验证只留最近 200 条）
8. is_due 四种情况 + 改 schedule 立刻生效
9. fetcher 的离线规则（只 https / 去标签 / ghproxy 前缀）

跑法：./venv/bin/python tests/test_extlib.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import lancedb                     # noqa: E402
import wiki_engine as wiki         # noqa: E402

import extlib.config as cfg        # noqa: E402
import extlib.store as store       # noqa: E402
import extlib.fetcher as fetcher   # noqa: E402
import extlib.sources as sources   # noqa: E402
import extlib.collector as collector  # noqa: E402

FAILED = []
OK = 0

# 一段足够切块的正文（12 条约 700 字，chunk_text 会切成 2 块以上）
_PARA = ('安全分区、网络专用、横向隔离、纵向认证是电力监控系统安全防护的基本原则。'
         '各电力企业应当按照本规定开展安全防护工作，并接受监督管理。')
LONG_TEXT = '\n\n'.join('第%d条 %s' % (i, _PARA) for i in range(1, 13))


def check(name, cond, extra=''):
    global OK
    if cond:
        OK += 1
        print('  ok  ' + name)
    else:
        FAILED.append(name)
        print('  FAIL ' + name + (('  ' + str(extra)) if extra else ''))


# --------------------------------------------------------------------------
# 测试环境：临时 EXT_DIR + 临时 LanceDB + 假向量模型
# --------------------------------------------------------------------------
class _Vec:
    def __init__(self, vals):
        self._v = list(vals)

    def tolist(self):
        return list(self._v)


class _FakeModel:
    """8 维确定性向量：同样文本同样向量；按字频分布做粗略相似度。

    这样测试既不加载 1GB 的 BGE 模型，也能让 search 的排序/过滤逻辑跑真实路径。
    """
    dim = 8

    def encode(self, texts, show_progress_bar=False):
        if isinstance(texts, str):
            texts = [texts]
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for ch in str(t):
                v[ord(ch) % self.dim] += 1.0
            norm = sum(x * x for x in v) ** 0.5 or 1.0
            out.append(_Vec([x / norm for x in v]))
        return out


class Env:
    """每个用例一套干净目录；退出时恢复所有被打桩的模块属性。"""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix='extlib_test_')
        self.ext = os.path.join(self.tmp, 'extlib')
        self.db_dir = os.path.join(self.tmp, 'lancedb')
        os.makedirs(self.ext, exist_ok=True)
        os.makedirs(self.db_dir, exist_ok=True)

    def __enter__(self):
        self._saved = {
            'EXT_DIR': cfg.EXT_DIR,
            'get_db': wiki.get_db,
            'get_model': wiki.get_model,
            'sleep': collector._sleep,
            'registry': sources.SOURCE_REGISTRY,
        }
        cfg.EXT_DIR = self.ext
        cfg.save_state(cfg.default_state())
        wiki.get_db = lambda: lancedb.connect(self.db_dir)
        wiki.get_model = lambda: _FakeModel()
        collector._sleep = lambda s: None          # 退避不真等
        return self

    def __exit__(self, *exc):
        cfg.EXT_DIR = self._saved['EXT_DIR']
        wiki.get_db = self._saved['get_db']
        wiki.get_model = self._saved['get_model']
        collector._sleep = self._saved['sleep']
        sources.SOURCE_REGISTRY = self._saved['registry']
        shutil.rmtree(self.tmp, ignore_errors=True)
        return False


def _doc(title='标准A', url='https://example.com/a.pdf', text=None, std_no='',
         impl_date='', doc_type='pdf', source_name='test'):
    return {
        'title': title,
        'source_url': url,
        'publisher': '测试出版社',
        'text': text if text is not None else LONG_TEXT,
        'std_no': std_no,
        'pub_date': '2024-01-01',
        'impl_date': impl_date,
        'doc_type': doc_type,
        'source_name': source_name,
    }


# --------------------------------------------------------------------------
# 1. 去重
# --------------------------------------------------------------------------
def test_dedupe():
    print('\n== 去重（source_url + content_hash） ==')
    with Env():
        r1 = store.ingest_doc('std', **_doc(title='电力监控系统安全防护规定',
                                            url='https://example.com/a.pdf'))
        check('首次入库 ok', r1['ok'] is True, r1)
        check('切出多个块', r1['chunks'] >= 2, r1['chunks'])
        r2 = store.ingest_doc('std', **_doc(title='电力监控系统安全防护规定',
                                            url='https://example.com/a.pdf'))
        check('同 URL 同内容 → duplicate', r2['duplicate'] is True, r2)
        check('不重复入库', r2['id'] == r1['id'], (r1['id'], r2['id']))
        st = store.stats()['std']
        check('文档数仍为 1', st['docs'] == 1, st)
        check('块数没变', st['chunks'] == r1['chunks'], st)

        # 同 URL 内容变了（比如原站改了正文）→ 不是重复，按文献覆盖/版本逻辑处理
        r3 = store.ingest_doc('std', **_doc(title='电力监控系统安全防护规定',
                                            url='https://example.com/a.pdf',
                                            text=LONG_TEXT + '\n\n附则：本规定自发布之日起施行。'))
        check('同 URL 不同内容 → 重新入库', r3['ok'] is True and r3['duplicate'] is False, r3)


# --------------------------------------------------------------------------
# 2. 版本替换与作废
# --------------------------------------------------------------------------
def test_version_supersede():
    print('\n== 版本替换与作废（std_no + impl_date） ==')
    with Env():
        old = store.ingest_doc('std', **_doc(title='旧版标准', url='https://example.com/old',
                                             std_no='DL/T 1234-2020', impl_date='2020-01-01',
                                             text=LONG_TEXT + '\n\n2020版要求。'))
        check('旧版入库', old['ok'] is True, old)
        check('旧版 current', (store.list_docs('std')[0]['status']) == 'current')

        new = store.ingest_doc('std', **_doc(title='新版标准', url='https://example.com/new',
                                             std_no='DL/T 1234-2020', impl_date='2024-05-01',
                                             text=LONG_TEXT + '\n\n2024版修订要求。'))
        check('新版入库', new['ok'] is True and new['duplicate'] is False, new)
        check('返回被作废的旧 id', old['id'] in new['superseded'], new['superseded'])

        by_title = {d['title']: d for d in store.list_docs('std')}
        check('旧版 status=superseded', by_title['旧版标准']['status'] == 'superseded',
              by_title['旧版标准'])
        check('新版 status=current', by_title['新版标准']['status'] == 'current',
              by_title['新版标准'])
        check('stats 计到作废数', store.stats()['std']['superseded'] == 1,
              store.stats()['std'])

        # 旧版本回流（补档 2010 版）：不许自动作废现版，挂 pending 交人工
        older = store.ingest_doc('std', **_doc(title='更旧版本', url='https://example.com/older',
                                               std_no='DL/T 1234-2020', impl_date='2010-01-01',
                                               text=LONG_TEXT + '\n\n2010版历史文本。'))
        check('更旧版本入库', older['ok'] is True, older)
        by_title = {d['title']: d for d in store.list_docs('std')}
        check('更旧版本挂 pending', by_title['更旧版本']['status'] == 'pending',
              by_title['更旧版本'])
        check('新版仍是 current', by_title['新版标准']['status'] == 'current')


# --------------------------------------------------------------------------
# 3. search：字段契约 + 不外露 superseded
# --------------------------------------------------------------------------
def test_search_excludes_superseded():
    print('\n== search 字段契约 + 不外露 superseded ==')
    with Env():
        old = store.ingest_doc('std', **_doc(title='已作废旧标准', url='https://example.com/s1',
                                             std_no='GB/T 9999-2019', impl_date='2019-01-01',
                                             text=LONG_TEXT + '\n\n2019版。'))
        store.ingest_doc('std', **_doc(title='现行新标准', url='https://example.com/s2',
                                       std_no='GB/T 9999-2019', impl_date='2025-01-01',
                                       text=LONG_TEXT + '\n\n2025版。'))

        hits = store.search('std', '电力监控系统安全防护要求', top_k=10)
        check('有检索结果', len(hits) > 0, hits)
        h = hits[0]
        for key in ('lib', 'title', 'std_no', 'publisher', 'source_url',
                    'impl_date', 'status', 'text', 'anchor', 'score'):
            check('返回字段 %s' % key, key in h, sorted(h))
        check('lib 是分类 key', h['lib'] == 'std', h['lib'])
        check('anchor 形如 #chunk=N', re.fullmatch(r'#chunk=\d+', h['anchor']) is not None,
              h['anchor'])
        check('status 只外露 current/pending',
              all(x['status'] in ('current', 'pending') for x in hits),
              [(x['title'], x['status']) for x in hits])
        check('作废的旧标准不出现在检索里',
              all(x['title'] != '已作废旧标准' for x in hits),
              [x['title'] for x in hits])

        all_hits = store.search('std', '电力监控系统安全防护要求', top_k=10,
                                include_superseded=True)
        check('include_superseded=True 能查回旧标准',
              any(x['title'] == '已作废旧标准' for x in all_hits),
              [x['title'] for x in all_hits])
        check('旧标准 id 可追溯', any(x['id'] == old['id'] for x in all_hits))

        # 空查询 / 未知分类不能抛
        check('空查询返回 []', store.search('std', '   ') == [])
        check('未知分类返回 []', store.search('nope', '安全') == [])


# --------------------------------------------------------------------------
# 4. 库开关
# --------------------------------------------------------------------------
def test_config_switch():
    print('\n== 库开关 enabled ==')
    with Env():
        st = cfg.load_state()
        check('缺省两库都开', st['std']['enabled'] and st['lit']['enabled'], st)
        check('缺省定时 周日 01:00',
              (st['schedule']['weekday'], st['schedule']['hour'],
               st['schedule']['minute']) == (6, 1, 0), st['schedule'])
        check('缺省定时开关开着', st['schedule']['enabled'] is True, st['schedule'])
        check('缺省定时：每 24 小时一次', st['schedule']['freq'] == 'interval' and st['schedule']['interval_hours'] == 24, st['schedule'])
        check('缺省每源条数 0=不限', all(st[c]['max_per_source'] == 0 for c in cfg.CATEGORIES))
        check('is_enabled std 缺省 True', cfg.is_enabled('std') is True)

        st = cfg.set_enabled('std', False)
        check('set_enabled 返回改后状态', st['std']['enabled'] is False, st['std'])
        check('is_enabled std 变 False', cfg.is_enabled('std') is False)
        check('落盘可重读', cfg.load_state()['std']['enabled'] is False)
        check('未动 lit', cfg.is_enabled('lit') is True)
        check('未知分类按关闭处理', cfg.is_enabled('unknown') is False)

        raw = json.load(open(cfg.state_path(), encoding='utf-8'))
        check('state.json 是完整 JSON', isinstance(raw, dict) and 'schedule' in raw, raw)

        try:
            cfg.set_enabled('bad', True)
            check('未知分类 set 应报错', False)
        except ValueError:
            check('未知分类 set 报 ValueError', True)


# --------------------------------------------------------------------------
# 5. list / delete / set_status / stats
# --------------------------------------------------------------------------
def test_list_delete_status_stats():
    print('\n== list_docs / delete_doc / set_status / stats ==')
    with Env():
        a = store.ingest_doc('lit', **_doc(title='论文A', url='https://arxiv.org/abs/1',
                                           text=LONG_TEXT + '\n\n论文A摘要。',
                                           doc_type='txt'))
        b = store.ingest_doc('lit', **_doc(title='论文B', url='https://arxiv.org/abs/2',
                                           text=LONG_TEXT + '\n\n论文B摘要。',
                                           doc_type='txt'))
        check('两篇都入库', a['ok'] and b['ok'])

        docs = store.list_docs('lit')
        check('list_docs 返回两条', len(docs) == 2, docs)
        check('list_docs 带块数', all(d['chunks'] >= 1 for d in docs), docs)
        check('list_docs 按文档去重', len({d['id'] for d in docs}) == 2)

        r = store.set_status(a['id'], 'pending')
        check('set_status ok', r['ok'] is True and r['status'] == 'pending', r)
        check('set_status 影响所有块', r['updated'] == a['chunks'], (r, a['chunks']))
        by_id = {d['id']: d for d in store.list_docs('lit')}
        check('状态已落到文档级', by_id[a['id']]['status'] == 'pending', by_id[a['id']])
        check('非法状态被拒', store.set_status(a['id'], 'bogus')['ok'] is False)

        st = store.stats()
        check('stats lit docs=2', st['lit']['docs'] == 2, st)
        check('stats lit pending=1', st['lit']['pending'] == 1, st)
        check('stats std 空库为零', st['std'] == {'docs': 0, 'chunks': 0, 'current': 0,
                                                 'superseded': 0, 'pending': 0}, st['std'])

        d = store.delete_doc(a['id'])
        check('delete_doc ok', d['ok'] is True and d['deleted'] == a['chunks'], d)
        check('删完 list 只剩一条', len(store.list_docs('lit')) == 1)
        check('删完检索不到', all(h['id'] != a['id']
                               for h in store.search('lit', '论文A摘要', top_k=10)))
        check('再删一次 ok=False', store.delete_doc(a['id'])['ok'] is False)
        check('空 id 被拒', store.delete_doc('')['ok'] is False)


# --------------------------------------------------------------------------
# 6. collector 增量与失败重试
# --------------------------------------------------------------------------
def _stub_registry(fetch_fn, category='std'):
    return {'stub': {'name': '桩源', 'category': category, 'fetch': fetch_fn}}


def test_collector_incremental():
    print('\n== collector 增量（第二轮 skipped） ==')
    with Env():
        calls = {'n': 0}

        def stub_fetch(limit=20):
            calls['n'] += 1
            return [{**_doc(title='电力采集文档', url='https://example.com/c1',
                            text=LONG_TEXT + '\n\n采集正文。', doc_type='html'),
                     'source_name': 'stub'}]

        sources.SOURCE_REGISTRY = _stub_registry(stub_fetch)
        rec1 = collector.run(trigger='manual', categories=['std'],
                             limit_per_source=3, retries=2)
        check('首轮抓 1 篇', rec1['totals']['fetched'] == 1, rec1['totals'])
        check('首轮入库 1 篇', rec1['totals']['ingested'] == 1, rec1['totals'])
        check('首轮 failed=0', rec1['totals']['failed'] == 0, rec1['totals'])
        check('返回契约字段', {'run_id', 'started', 'ended', 'trigger', 'sources',
                          'totals'} <= set(rec1), sorted(rec1))
        check('源记录字段齐全',
              {'key', 'name', 'category', 'fetched', 'ingested', 'skipped',
               'failed', 'errors'} <= set(rec1['sources'][0]), rec1['sources'][0])

        rec2 = collector.run(trigger='manual', categories=['std'],
                             limit_per_source=3, retries=2)
        check('第二轮 fetched 仍为 1', rec2['totals']['fetched'] == 1, rec2['totals'])
        check('第二轮 ingested=0', rec2['totals']['ingested'] == 0, rec2['totals'])
        check('第二轮 skipped=1', rec2['totals']['skipped'] == 1, rec2['totals'])
        check('两轮都调了源', calls['n'] == 2, calls)


def test_collector_failure_retry():
    print('\n== collector 失败重试（桩 fetch 抛异常） ==')
    with Env():
        calls = {'n': 0}

        def bad_fetch(limit=20):
            calls['n'] += 1
            raise RuntimeError('模拟网络被墙')

        sources.SOURCE_REGISTRY = _stub_registry(bad_fetch)
        rec = collector.run(trigger='manual', categories=['std'],
                            limit_per_source=3, retries=3)
        check('按 retries=3 重试三次', calls['n'] == 3, calls)
        check('整轮正常结束（有 run_id）', bool(rec.get('run_id')), rec)
        check('failed 记 1（源级失败只算一次）', rec['totals']['failed'] == 1,
              rec['totals'])
        check('errors 非空', bool(rec['sources'][0]['errors']), rec['sources'][0])
        check('错误信息含原因',
              '模拟网络被墙' in rec['sources'][0]['errors'][0],
              rec['sources'][0]['errors'])

        # 一个源崩了，另一个源照常入库（不许一棵树倒带崩整片）
        def good_fetch(limit=20):
            return [{**_doc(title='电力幸存文档', url='https://example.com/ok',
                            text=LONG_TEXT + '\n\n正常正文。', doc_type='html'),
                     'source_name': 'good'}]

        sources.SOURCE_REGISTRY = {
            'bad': {'name': '坏源', 'category': 'std', 'fetch': bad_fetch},
            'good': {'name': '好源', 'category': 'std', 'fetch': good_fetch},
        }
        calls['n'] = 0
        rec2 = collector.run(trigger='manual', categories=['std'],
                             limit_per_source=3, retries=1)
        check('坏源仍被调用', calls['n'] == 1, calls)
        check('好源照常入库', rec2['totals']['ingested'] == 1, rec2['totals'])
        check('两个源都有记录', len(rec2['sources']) == 2, rec2['sources'])

        # 关闭的库不采集
        cfg.set_enabled('std', False)
        sources.SOURCE_REGISTRY = _stub_registry(good_fetch)
        rec3 = collector.run(trigger='manual', retries=1)
        check('关闭的库不采集', rec3['totals']['sources'] == 0, rec3['totals'])
        check('记录被跳过的分类', 'std' in rec3['disabled_categories'],
              rec3['disabled_categories'])


# --------------------------------------------------------------------------
# 7. runs.json / 日志落盘
# --------------------------------------------------------------------------
def test_runs_json_persisted():
    print('\n== runs.json / 按天日志落盘 ==')
    with Env():
        def stub_fetch(limit=20):
            return [{**_doc(title='电力落盘文档', url='https://example.com/r1',
                            text=LONG_TEXT + '\n\n正文。', doc_type='html'),
                     'source_name': 'stub'}]

        sources.SOURCE_REGISTRY = _stub_registry(stub_fetch)
        rec = collector.run(trigger='cron', categories=['std'], retries=1)

        check('runs.json 存在', os.path.exists(cfg.runs_path()), cfg.runs_path())
        hist = json.load(open(cfg.runs_path(), encoding='utf-8'))
        check('runs.json 是列表', isinstance(hist, list) and len(hist) == 1, hist)
        check('记录带 totals', hist[0].get('totals', {}).get('ingested') == 1, hist[0])
        check('记录 trigger=cron', hist[0].get('trigger') == 'cron', hist[0])

        logs = os.listdir(cfg.log_dir()) if os.path.isdir(cfg.log_dir()) else []
        check('按天日志已写', any(f.startswith('collect_') and f.endswith('.log')
                              for f in logs), logs)
        body = open(os.path.join(cfg.log_dir(), logs[0]), encoding='utf-8').read()
        check('日志里有本轮 run_id', rec['run_id'] in body, body[:200])

        st = cfg.load_state()
        check('last_run 已写', st.get('last_run', {}).get('run_id') == rec['run_id'], st.get('last_run'))
        check('last_run 带 started', bool(st['last_run'].get('started')))
        check('last_run 带 ok', 'ok' in st['last_run'], st['last_run'])

        # 200 条上限：塞 205 条旧记录，再跑一轮应该只留最后 200 条
        many = [{'run_id': 'old%d' % i} for i in range(205)]
        json.dump(many, open(cfg.runs_path(), 'w', encoding='utf-8'))
        collector.run(trigger='manual', categories=['std'], retries=1)
        hist2 = json.load(open(cfg.runs_path(), encoding='utf-8'))
        check('runs.json 只留最近 200 条', len(hist2) == 200, len(hist2))
        check('最新一条在末尾', hist2[-1].get('run_id') != 'old204', hist2[-1].get('run_id'))


# --------------------------------------------------------------------------
# 8. is_due 四种情况 + 改 schedule 立刻生效
# --------------------------------------------------------------------------
def test_is_due():
    print('\n== is_due 定时判断 ==')
    with Env():
        # 2026-12-29 用户要求：默认每 24 小时一次；从未跑过 → 第一轮马上到点
        sunday = datetime(2026, 12, 6, 0, 30)
        check('基准日确实是周日', sunday.weekday() == 6, sunday.weekday())
        due, reason = collector.is_due(sunday)
        check('默认 24 小时 · 从未跑过 → 到点', (due, reason) == (True, '到点'),
              (due, reason))

        st = cfg.load_state()
        st['last_run'] = {'run_id': 'x', 'started': '2026-12-06T01:05:00',
                          'trigger': 'cron', 'ok': True}
        cfg.save_state(st)
        due, reason = collector.is_due(datetime(2026, 12, 6, 1, 11))
        check('跑过 6 分钟后 · 未到点（等 24 小时）',
              (due, reason) == (False, '未到点'), (due, reason))
        due, reason = collector.is_due(datetime(2026, 12, 7, 1, 6))
        check('满 24 小时 → 到点', (due, reason) == (True, '到点'), (due, reason))

        cfg.set_schedule(enabled=False)
        due, reason = collector.is_due(datetime(2026, 12, 7, 2, 0))
        check('未启用定时采集', (due, reason) == (False, '未启用定时采集'),
              (due, reason))

        # 用户改成「每周三 13:00」立刻生效
        wed = datetime(2026, 12, 9, 14, 0)
        check('基准日确实是周三', wed.weekday() == 2, wed.weekday())
        cfg.save_state(cfg.default_state())
        cfg.set_schedule(enabled=True, freq='weekly', weekday=2, hour=13, minute=0)
        due, reason = collector.is_due(wed)
        check('改成每周三 13:00 → 周三 14:00 到点', (due, reason) == (True, '到点'),
              (due, reason))

        cfg.set_schedule(hour=23, minute=0)
        due, reason = collector.is_due(wed)
        check('改成周三 23:00 → 立刻未到点', (due, reason) == (False, '未到点'),
              (due, reason))

        # run_if_due 未到点时必须是 skipped，且不触发采集
        sources.SOURCE_REGISTRY = _stub_registry(lambda limit=20: [])
        rec = collector.run_if_due(trigger='schedule')
        check('未到点 run_if_due 跳过', rec.get('skipped') is True, rec)
        check('跳过原因带中文', rec.get('reason') == '未到点', rec.get('reason'))
        check('跳过不写 runs 文件', not os.path.exists(cfg.runs_path()))


# --------------------------------------------------------------------------
# 10. 采集设置 v2：四个库、每库源/关键词/方式、四种定时频率
# --------------------------------------------------------------------------
def test_settings_v2():
    print('\n== 采集设置 v2（四库 / 源 / 关键词 / 频率） ==')
    with Env():
        check('四个外部库', set(cfg.CATEGORIES) == {'std', 'lit', 'law', 'spec'},
              list(cfg.CATEGORIES))
        st = cfg.load_state()
        check('缺省每库都有来源', all(st[c]['sources'] for c in cfg.CATEGORIES), st)
        check('法律法规库默认源带法规栏目',
              any('law' in k for k in st['law']['sources']), st['law']['sources'])
        check('技术规范库默认源带规范栏目',
              any('spec' in k or 'std' in k for k in st['spec']['sources']),
              st['spec']['sources'])

        # 保存：只认认识的字段，源/关键词/条数/方式都落盘
        cfg.save_settings({
            'law': {'mode': 'manual', 'sources': ['nea_law'],
                    'keywords': ['电力', '条例'], 'max_per_source': 5,
                    'bogus_field': 'x'},
            'schedule': {'freq': 'interval', 'interval_hours': 6},
        })
        node = cfg.cat_settings('law')
        check('方式改成只手动', node['mode'] == 'manual', node)
        check('源按提交保存', node['sources'] == ['nea_law'], node['sources'])
        check('关键词保存', node['keywords'] == ['电力', '条例'], node['keywords'])
        check('每源条数保存', node['max_per_source'] == 5, node['max_per_source'])
        check('未知字段被忽略', 'bogus_field' not in node, node)
        check('频率改为每 6 小时', cfg.schedule()['freq'] == 'interval', cfg.schedule())

        # 只手动采集的库：定时模式不采，手动模式才采
        cfg.save_state({'law': {'enabled': True, 'mode': 'manual',
                                'sources': ['nea_law']}})
        check('manual 库不进定时轮次', cfg.categories(enabled_only=True, mode='auto')
              and 'law' not in cfg.categories(enabled_only=True, mode='auto'))

        # 未到点/已跑过/到点 三种频率都走同一套口径
        now = datetime(2026, 12, 6, 10, 0)
        cfg.set_schedule(enabled=True, freq='daily', hour=9, minute=0)
        st = cfg.load_state(); st['last_run'] = None; cfg.save_state(st)
        check('每天 09:00 · 10:00 已过点', cfg.next_run(now) is not None
              and cfg.next_run(now).day == 7, cfg.next_run(now))
        cfg.set_schedule(freq='monthly', monthday=1, hour=3, minute=0)
        check('每月 1 号 03:00 · 下次是 1 月 1 日',
              cfg.next_run(now).strftime('%Y-%m-%d %H:%M') == '2027-01-01 03:00',
              cfg.next_run(now))
        cfg.set_schedule(freq='weekly', weekday=2, hour=8, minute=30)   # 2 = 周三
        check('每周三 08:30 · 下次是 12-09 08:30',
              cfg.next_run(now).strftime('%Y-%m-%d %H:%M') == '2026-12-09 08:30',
              cfg.next_run(now))
        cfg.set_schedule(freq='interval', interval_hours=6)
        st = cfg.load_state(); st['last_run'] = {'started': '2026-12-06T04:00:00'}
        cfg.save_state(st)
        check('每 6 小时 · 上次 04:00 → 应跑点是 10:00',
              cfg.schedule_slot(now).strftime('%H:%M') == '10:00', cfg.schedule_slot(now))
        check('每 6 小时 · 跑完之后的下一轮是 16:00',
              cfg.next_run(now).strftime('%H:%M') == '16:00', cfg.next_run(now))
        due, reason = collector.is_due(now)
        check('每 6 小时 · 10:00 到点', (due, reason) == (True, '到点'), (due, reason))

        # 旧版 state.json（只有 enabled + weekday）自动迁移，不炸
        cfg.save_state({'std': {'enabled': False},
                        'schedule': {'enabled': True, 'weekday': 6, 'hour': 1, 'minute': 0}})
        st = cfg.load_state()
        check('旧状态迁移：std 关闭保留', st['std']['enabled'] is False, st['std'])
        check('旧状态迁移：其余库仍默认开', st['lit']['enabled'] is True, st['lit'])
        check('旧状态迁移：旧默认周日 01:00 → 每 24 小时', st['schedule']['freq'] == 'interval' and st['schedule']['interval_hours'] == 24, st['schedule'])


# --------------------------------------------------------------------------
# 9. fetcher 离线规则（不联网）
# --------------------------------------------------------------------------
def test_github_relevance():
    print('\n== GitHub 源相关性（防前端库混进标准库） ==')
    cases = [
        ({'name': 'moumen-soliman/uitripled', 'description': 'A UI component library',
          'topics': ['power']}, False),
        ({'name': 'roylee0704/react-flexbox-grid',
          'description': 'A simple, lightweight CSS grid system'}, False),
        ({'name': 'ITI/ICS-Security-Tools',
          'description': 'Tools for ICS security'}, True),
        ({'name': 'openenergy/white-paper',
          'description': 'Microgrid architecture white paper'}, True),
        ({'name': 'grid-layout/ui', 'description': 'grid library',
          'topics': ['energy']}, False),
    ]
    for repo, want in cases:
        got = sources._repo_relevant(repo)
        check('相关性判定 %s' % repo['name'], got == want, '得到 %s / 期望 %s' % (got, want))
    # README 模板文件不该被当技术文档收进来
    check('README 之外的模板文件被跳过', sources._gh_file_rank('CONTRIBUTING.md') == 9)
    check('README 优先级最高', sources._gh_file_rank('README.md') == 0)


def test_custom_sources_and_relevance():
    print('\n== 自加网站 + 相关性条件（2026-12-13） ==')
    # 1) 地址归一：脏值必须挡住，正常地址补 https
    cs = cfg.norm_custom_sources([
        {'name': '能源局栏目', 'url': 'https://www.nea.gov.cn/x'},
        'www.mee.gov.cn/zcwj/',
        {'name': '重复', 'url': 'HTTPS://www.nea.gov.cn/x'},
        {'url': 'ftp://bad'},
        'javascript:alert(1)',
    ])
    check('自加站点去掉重复', len(cs) == 2, cs)
    check('裸域名补 https', cs[1]['url'] == 'https://www.mee.gov.cn/zcwj/', cs[1])
    check('非 http 协议被拒', all('ftp' not in c['url'] and 'javascript' not in c['url']
                                 for c in cs), cs)
    check('名称缺省用域名', cs[1]['name'] == 'www.mee.gov.cn', cs[1])
    check('自加站点上限 10 个',
          len(cfg.norm_custom_sources([{'url': 'https://e%d.com/' % i}
                                       for i in range(30)])) == 10)

    # 2) 相关性四条件
    node = {'must_include': ['规范'], 'exclude': ['招聘'],
            'min_chars': 30, 'max_age_days': 400}
    check('空条件一律通过', cfg.relevance_reject({'title': 'x', 'text': 'y'}, {}) == '')
    check('未命中必须包含词 → 丢',
          '必须包含' in cfg.relevance_reject({'title': '新闻', 'text': '正文' * 20}, node))
    check('命中排除词 → 丢',
          '招聘' in cfg.relevance_reject({'title': '招聘公告', 'text': '规范' * 20}, node))
    check('字数不够 → 丢',
          '字数' in cfg.relevance_reject({'title': '规范', 'text': '短'}, node)
          or '少于下限' in cfg.relevance_reject({'title': '规范', 'text': '短'}, node))
    check('过期 → 丢',
          '早于' in cfg.relevance_reject(
              {'title': '规范', 'text': '正文' * 20, 'pub_date': '2019-01-01'}, node))
    check('近期且合规 → 通过',
          cfg.relevance_reject({'title': '技术规范', 'text': '正文' * 20,
                                'pub_date': '2026-12-01'}, node) == '')
    check('无日期不判（不误杀）',
          cfg.relevance_reject({'title': '技术规范', 'text': '正文' * 20}, node) == '')

    # 3) 落盘：save_settings 认识新字段，脏值被归一
    with Env():
        cfg.save_settings({'spec': {
            'custom_sources': [{'name': '我的规范站', 'url': 'https://spec.example/list'}],
            'must_include': ['规范', '规程'], 'exclude': ['招聘'],
            'min_chars': 500, 'max_age_days': 730,
        }})
        node = cfg.cat_settings('spec')
        check('自加站点落盘', node['custom_sources'][0]['url'] == 'https://spec.example/list',
              node['custom_sources'])
        check('相关性条件落盘', node['must_include'] == ['规范', '规程']
              and node['exclude'] == ['招聘'], node)
        check('字数/天数落盘', node['min_chars'] == 500 and node['max_age_days'] == 730, node)

        # 4) 采集器：自加站点真的被采，且相关性条件在入库前生效
        st = cfg.load_state()
        st['std']['custom_sources'] = [{'name': '测试站', 'url': 'https://mine.example/sec'}]
        st['std']['exclude'] = ['招聘']
        st['std']['keywords'] = ['技术规范']
        st['std']['sources'] = []
        cfg.save_state(st)

        def stub_custom(limit, *, url, name='', keywords=None):
            base = _doc(title='技术规范 测试', url=url + '/a', text=LONG_TEXT)
            bad = _doc(title='招聘公告', url=url + '/b', text=LONG_TEXT)
            return [{k: v for k, v in base.items()}, {k: v for k, v in bad.items()}][:limit]

        saved_fetch = sources.fetch_custom
        sources.fetch_custom = stub_custom
        try:
            sources.SOURCE_REGISTRY = {}          # 预置源全空，只剩自加站点
            rec = collector.run(trigger='manual', categories=['std'], retries=1)
            s = (rec.get('sources') or [{}])[0]
            check('自加站点进了采集轮次', s.get('key', '').startswith('custom:std:'), s.get('key'))
            check('抓取 2 条', s.get('fetched') == 2, s)
            check('入库 1 条', s.get('ingested') == 1, s)
            check('相关性丢 1 条', s.get('filtered') == 1, s)
            check('totals 带 filtered', rec.get('totals', {}).get('filtered') == 1,
                  rec.get('totals'))
        finally:
            sources.fetch_custom = saved_fetch


def test_fetcher_offline():
    print('\n== fetcher 离线规则 ==')
    # 2026-12 起允许 http：部分部委站（如 www.nea.gov.cn）只有 80 入口，
    # 只收 https 会把整站丢掉。这里只验规则本身，不联网。
    fetcher._check_url('http://example.com/a')
    check('http 允许（不再被拒）', True)
    try:
        fetcher._check_url('ftp://example.com/a')
        rejected = False
    except ValueError:
        rejected = True
    check('非 http(s) 协议被拒', rejected)
    r = fetcher.fetch('')
    check('空地址被拒', r['ok'] is False, r)
    r = fetcher.fetch('javascript:alert(1)')
    check('非 http(s) 协议被拒', r['ok'] is False, r)

    text = fetcher.html_to_text(
        '<html><head><style>body{color:red}</style></head><body>'
        '<script>var secret=1;</script><p>安全防护要求</p><p>网络专用</p></body></html>')
    check('去标签保留正文', '安全防护要求' in text and '网络专用' in text, text)
    check('去掉 style/script 内容',
          'color:red' not in text and 'secret' not in text, text)

    check('ghproxy 加前缀',
          fetcher.ghproxy('https://raw.githubusercontent.com/a/b/main/x.md')
          == 'https://ghproxy.net/https://raw.githubusercontent.com/a/b/main/x.md')
    check('非 GitHub 地址不加前缀',
          fetcher.ghproxy('https://example.com/x.pdf') == 'https://example.com/x.pdf')
    check('github blob → raw',
          fetcher.github_raw('https://github.com/a/b/blob/main/docs/x.md')
          == 'https://raw.githubusercontent.com/a/b/main/docs/x.md')
    check('空地址的文档抓取返回 ok=False（不编造正文）',
          fetcher.fetch_document('')['ok'] is False)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def test_archive_incremental():
    print('\n== 归档 + 增量比对（各源各自文件夹 / 不重复 / 内容变了才更新） ==')
    from datetime import timedelta
    import extlib.archive as archive
    with Env():
        cat, src = 'law', 'nea_law'
        raw = LONG_TEXT.encode('utf-8')
        r1 = archive.record(cat, src, 'https://example.com/a.html', raw=raw,
                            text=LONG_TEXT, title='法规A', ext='html',
                            etag='"v1"', last_modified='Wed, 01 Jan 2025 00:00:00 GMT')
        check('首次归档 action=added', r1['action'] == 'added', r1)
        e1 = r1['entry']
        check('原件落盘', os.path.exists(e1['file']), e1.get('file'))
        check('纯文本旁挂一份', os.path.exists(e1['txt']), e1.get('txt'))
        check('按「库/源」分文件夹',
              os.path.dirname(e1['file']).endswith(os.path.join('law', 'nea_law')),
              os.path.dirname(e1['file']))
        n_before = len(os.listdir(os.path.dirname(e1['file'])))
        r2 = archive.record(cat, src, 'https://example.com/a.html', raw=raw,
                            text=LONG_TEXT, title='法规A', ext='html')
        check('同内容 action=unchanged', r2['action'] == 'unchanged', r2)
        check('unchanged 不新增文件',
              len(os.listdir(os.path.dirname(e1['file']))) == n_before,
              len(os.listdir(os.path.dirname(e1['file']))))

        text2 = LONG_TEXT + '\n\n2026 修订：新增一条限额规定。'
        r3 = archive.record(cat, src, 'https://example.com/a.html',
                            raw=text2.encode('utf-8'), text=text2,
                            title='法规A', ext='html')
        e3 = r3['entry']
        check('内容变了 action=updated', r3['action'] == 'updated', r3)
        check('新版文件另起一个', e3['file'] != e1['file'])
        check('旧版挪进 _old/',
              os.path.exists(os.path.join(os.path.dirname(e1['file']), '_old',
                                          os.path.basename(e1['file']))))
        check('manifest 记 prev 链', len(e3.get('prev') or []) == 1, e3.get('prev'))
        check('主文件夹不留旧版', not os.path.exists(e1['file']))

        r4 = archive.record(cat, 'mee_law', 'https://example.com/a-copy.html',
                            raw=text2.encode('utf-8'), text=text2,
                            title='法规A转载', ext='html')
        same_inode = (os.stat(r4['entry']['file']).st_ino == os.stat(e3['file']).st_ino)
        check('跨源同内容只占一份（硬链接/复用）',
              same_inode or bool(r4['entry'].get('reused_from')), r4['entry'].get('reused_from'))

        check('复查期内 is_fresh=True', archive.is_fresh(e3, 7) is True)
        check('recheck_days=0 视为每次复查', archive.is_fresh(e3, 0) is False)
        stale = dict(e3)
        stale['checked_at'] = (datetime.now() - timedelta(days=30)).isoformat(timespec='seconds')
        check('超过复查期 is_fresh=False', archive.is_fresh(stale, 7) is False)

        v = archive.validators(dict(e3, etag='"v9"',
                                    last_modified='Wed, 01 Jan 2025 00:00:00 GMT'))
        check('条件头带 If-None-Match', v.get('If-None-Match') == '"v9"', v)
        check('条件头带 If-Modified-Since', 'If-Modified-Since' in v, v)
        check('text_of 读旁挂文本', '2026 修订' in archive.text_of(e3))

        st = archive.stats(cat)
        rows = {r['source']: r for r in st['cats'][cat]}
        check('stats 列出每个源文件夹', set(rows) >= {'nea_law', 'mee_law'}, list(rows))
        check('stats 记文档数', rows['nea_law']['docs'] == 1, rows['nea_law'])
        check('stats 记占用', rows['nea_law']['bytes'] > 0, rows['nea_law'])

        # 抓的时候还不知道标题 → 文件名先按 URL，入库后 bind_doc 改成「标题__sha8」
        r5 = archive.record(cat, src, 'https://example.com/untitled.html',
                            raw=b'<html>' + LONG_TEXT.encode('utf-8') + b'</html>',
                            text=LONG_TEXT, title='', ext='html')
        archive.bind_doc(cat, src, 'https://example.com/untitled.html', 'doc123',
                         '中华人民共和国能源法')
        ent2 = archive.lookup(cat, src, 'https://example.com/untitled.html')
        check('bind_doc 记下 doc_id', ent2.get('doc_id') == 'doc123', ent2.get('doc_id'))
        check('文件名改成标题开头',
              os.path.basename(ent2['file']).startswith('中华人民共和国能源法__'),
              os.path.basename(ent2['file']))
        check('改名后文件仍在', os.path.exists(ent2['file']))
        check('改名后正文仍可读', '安全分区' in archive.text_of(ent2))
        check('_index 跟着改名', archive._load_index(cat).get(ent2['sha256'], {}).get('path') == ent2['file'])

        # 两个源抓到同一篇：一个有标题、一个没有 → retitle 只改名，不重新下载
        body6 = b'<html>' + LONG_TEXT.encode('utf-8') + b'</html>'
        archive.record(cat, 'custom_law', 'https://example.com/shared.html',
                       raw=body6, text=LONG_TEXT, title='中华人民共和国能源法', ext='html')
        archive.record(cat, 'other_src', 'https://example.com/shared.html',
                       raw=body6, text=LONG_TEXT, title='', ext='html')
        out_t = archive.retitle(cat)
        ent6 = archive.lookup(cat, 'other_src', 'https://example.com/shared.html')
        check('retitle 给另一源补上标题',
              out_t['fixed'] >= 1 and os.path.basename(ent6['file']).startswith('中华人民共和国能源法'),
              (out_t, os.path.basename(ent6.get('file') or '')))

        orphan = os.path.join(archive.source_dir(cat, src), 'orphan__deadbeef.html')
        with open(orphan, 'w', encoding='utf-8') as f:
            f.write('x')
        out = archive.prune(cat)
        check('prune 删掉孤儿文件', out['dropped'] >= 1 and not os.path.exists(orphan), out)
        check('prune 不动台账里的文件', os.path.exists(ent2['file']))

        check('台账 lookup 按 URL 命中',
              archive.lookup(cat, src, 'https://example.com/a.html').get('sha256') == e3['sha256'])
        check('没下过的 URL 返回空', archive.lookup(cat, src, 'https://example.com/nope') == {})


def test_fetch_document_no_redownload():
    print('\n== fetch_document 不重复下载（复查期内 0 请求 / 304 只刷时间戳） ==')
    import extlib.archive as archive
    with Env():
        cat, src = 'law', 'nea_law'
        calls = {'n': 0}
        body = ('<html><body><p>' + LONG_TEXT.replace('\n', '<br>') + '</p></body></html>').encode('utf-8')

        def stub_fetch(url, **kw):
            calls['n'] += 1
            return {'ok': True, 'url': url, 'final_url': url, 'status': 200,
                    'content_type': 'text/html; charset=utf-8', 'content': body,
                    'text': body.decode('utf-8'), 'skipped': False, 'reason': '',
                    'error': '', 'insecure': False, 'not_modified': False,
                    'etag': '"abc"', 'last_modified': 'Wed, 01 Jan 2025 00:00:00 GMT'}

        saved = fetcher.fetch
        fetcher.fetch = stub_fetch
        try:
            with archive.scope(cat, src, 7):
                d1 = fetcher.fetch_document('https://example.com/doc1.html', source_name='nea_law')
                check('首抓成功', d1.get('ok') is True, d1.get('error'))
                check('首抓真的发了 1 次请求', calls['n'] == 1, calls)
                check('首抓记 archive_action=added',
                      d1.get('archive_action') == 'added', d1.get('archive_action'))
                check('首抓原件已归档',
                      bool(archive.lookup(cat, src, 'https://example.com/doc1.html')))
                d2 = fetcher.fetch_document('https://example.com/doc1.html', source_name='nea_law')
                check('复查期内不再发请求', calls['n'] == 1, calls)
                check('复查期内标记 cached', d2.get('cached') is True, d2)
                check('读归档正文与首抓一致', d2.get('text') == d1.get('text'))

            def stub_304(url, **kw):
                calls['n'] += 1
                hdr = (kw or {}).get('headers') or {}
                check('到期发条件请求带 If-None-Match',
                      hdr.get('If-None-Match') == '"abc"', hdr)
                return {'ok': False, 'not_modified': True, 'status': 304,
                        'etag': '"abc"', 'last_modified': '', 'error': '', 'url': url}

            fetcher.fetch = stub_304
            with archive.scope(cat, src, 0):
                d3 = fetcher.fetch_document('https://example.com/doc1.html')
                check('304 判为成功', d3.get('ok') is True, d3.get('error'))
                check('304 标记 not_modified', d3.get('not_modified') is True, d3)
                check('304 正文直接来自归档', d3.get('text') == d1.get('text'))
                ent = archive.lookup(cat, src, 'https://example.com/doc1.html')
                check('304 刷新了 checked_at', bool(ent.get('checked_at')), ent.get('checked_at'))
                check('304 不产生新版本', len(ent.get('prev') or []) == 0, ent.get('prev'))
        finally:
            fetcher.fetch = saved


def test_collector_archive_counts():
    print('\n== collector 把「读归档 / 更新」记进采集记录 ==')
    with Env():
        def stub_fetch(limit=20):
            return [{**_doc(title='归档命中', url='https://example.com/arc1',
                            text=LONG_TEXT + '\n\n归档正文。', doc_type='html'),
                     'source_name': 'stub', 'cached': True, 'archive_action': 'unchanged'}]

        sources.SOURCE_REGISTRY = _stub_registry(stub_fetch)
        rec = collector.run(trigger='manual', categories=['std'],
                            limit_per_source=3, retries=1)
        check('totals 里有 cached 计数', rec['totals'].get('cached') == 1, rec['totals'])
        check('源记录里有 cached', rec['sources'][0].get('cached') == 1, rec['sources'][0])
        check('源记录里有 updated 计数', 'updated' in rec['sources'][0], rec['sources'][0])
        runs = ru_json_runs()
        check('runs.json 落盘带 cached', runs and runs[0]['totals'].get('cached') == 1, runs[:1])


def test_archive_end_to_end_http():
    print('\n== 端到端（真 HTTP 本机站）：下第一次 → 第二次读归档 → 内容变了写新版 ==')
    import threading
    import functools
    from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
    import extlib.archive as archive

    served = tempfile.mkdtemp(prefix='extlib_site_')
    hits = {'doc': 0}

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.startswith('/doc.html'):
                hits['doc'] += 1
            return super().do_GET()

    def write_site(body):
        with open(os.path.join(served, 'index.html'), 'w', encoding='utf-8') as f:
            f.write('<html><body><h1>本机测试栏目</h1>'
                    '<a href="/doc.html">第一条 安全防护规定</a>'
                    '<a href="/other.html">第二条 其他文件</a></body></html>')
        with open(os.path.join(served, 'doc.html'), 'w', encoding='utf-8') as f:
            f.write('<html><body><h1>第一条 安全防护规定</h1><p>' + body + '</p></body></html>')
        with open(os.path.join(served, 'other.html'), 'w', encoding='utf-8') as f:
            f.write('<html><body><h1>第二条 其他文件</h1><p>' + LONG_TEXT + '</p></body></html>')

    write_site(LONG_TEXT)
    srv = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=served))
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with Env():
            sources.SOURCE_REGISTRY = {}          # 只跑自加站点，别碰外网
            st = cfg.load_state()
            st['law'] = dict(st['law'], sources=[],
                             custom_sources=[{'name': '本机测试栏目',
                                              'url': f'http://127.0.0.1:{port}/index.html'}],
                             keywords=['安全防护', '修订'],
                             recheck_days=7, must_include=[], exclude=[],
                             min_chars=0, max_age_days=0)
            cfg.save_state(st)

            rec1 = collector.run(trigger='manual', categories=['law'], limit_per_source=2, retries=1)
            check('第一轮抓到并入库', rec1['totals']['ingested'] >= 1, rec1['totals'])
            check('第一轮下载了 doc.html', hits['doc'] >= 1, hits)
            first = archive.lookup('law', 'custom:law:0', f'http://127.0.0.1:{port}/doc.html')
            check('doc.html 已归档', bool(first.get('file')) and os.path.exists(first['file']), first.get('file'))

            rec2 = collector.run(trigger='manual', categories=['law'], limit_per_source=2, retries=1)
            check('第二轮命中归档', rec2['totals']['cached'] >= 1, rec2['totals'])
            check('第二轮没有再下载 doc.html', hits['doc'] == 1, hits)
            check('第二轮没有新增入库', rec2['totals']['ingested'] == 0, rec2['totals'])

            # 站点改文 → 复查间隔设 0（每次都回头看）→ 应写新版并把旧版挪进 _old/
            # 注意把 mtime 推后：本机 http.server 也按 If-Modified-Since 判 304，
            # 同一秒内重写文件会让它仍然回 304（真站点改文 mtime 一定变）。
            write_site(LONG_TEXT + '\n\n2026 修订：新增第三条。')
            import time as _time
            _future = _time.time() + 3600
            os.utime(os.path.join(served, 'doc.html'), (_future, _future))
            st = cfg.load_state()
            st['law'] = dict(st['law'], recheck_days=0)
            cfg.save_state(st)
            rec3 = collector.run(trigger='manual', categories=['law'], limit_per_source=2, retries=1)
            check('第三轮检测到内容变化', rec3['totals']['updated'] >= 1, rec3['totals'])
            check('第三轮又下载了一次', hits['doc'] == 2, hits)
            second = archive.lookup('law', 'custom:law:0', f'http://127.0.0.1:{port}/doc.html')
            check('新版哈希与旧版不同', second.get('sha256') != first.get('sha256'))
            check('旧版进了 _old/',
                  os.path.exists(os.path.join(os.path.dirname(second['file']), '_old',
                                              os.path.basename(first['file']))))
            check('版本链留了 1 条', len(second.get('prev') or []) == 1, second.get('prev'))
            check('归档正文已更新', '2026 修订' in archive.text_of(second))
    finally:
        srv.shutdown()
        shutil.rmtree(served, ignore_errors=True)


def ru_json_runs():
    """读临时 EXT_DIR/ 下的 runs.json（测试专用小工具）。"""
    import rag_utils as ru
    return ru.read_json(cfg.runs_path(), default=[]) or []


def test_collect_all_new_and_relevance():
    print('\n== 采集默认不限条数 + 只收与知识库相关的条目（2026-12-29） ==')
    with Env():
        html = '<html><body><p>医疗机构的污水排放管理要求，本文件供医疗机构执行。</p></body></html>'
        off = html + html

        def stub(limit=20, keywords=None):
            docs = []
            for i in range(5):
                docs.append(_doc(title='电力标准%d' % i, url='https://example.com/e%d' % i,
                                 text=LONG_TEXT + '\n\n电力标准正文。', doc_type='html'))
            docs.append(_doc(title='医疗机构水污染物排放标准', url='https://example.com/off',
                             text=off, doc_type='html'))
            if limit and limit < len(docs):
                docs = docs[:limit]
            return docs

        sources.SOURCE_REGISTRY = _stub_registry(stub)
        st = cfg.load_state()
        st['std'] = dict(st['std'], keywords=['电力'], max_per_source=0,
                         must_include=[], exclude=[], min_chars=0, max_age_days=0)
        cfg.save_state(st)
        rec = collector.run(trigger='manual', categories=['std'], retries=1)
        check('每源 0=不限：返回的 5 条相关全部入库', rec['totals']['ingested'] == 5, rec['totals'])
        check('不相关的 1 条被过滤掉', rec['totals']['filtered'] == 1, rec['totals'])
        check('来源记录 fetched=6', rec['sources'][0]['fetched'] == 6, rec['sources'][0])

        rec2 = collector.run(trigger='manual', categories=['std'],
                             limit_per_source=2, retries=1)
        check('显式上限 2 仍生效（fetched=2）', rec2['sources'][0]['fetched'] == 2,
              rec2['sources'][0])
        check('已入库的不重复入库', rec2['totals']['ingested'] == 0, rec2['totals'])

        # 旧 state.json 无 settings_rev：旧默认「每源 20 条」迁移为 0=不限
        with open(cfg.state_path(), 'w', encoding='utf-8') as f:
            json.dump({'std': {'max_per_source': 20}}, f, ensure_ascii=False)
        st2 = cfg.load_state()
        check('旧默认每源 20 → 0=不限', st2['std']['max_per_source'] == 0, st2['std'])
        check('旧状态默认定时 → 每 24 小时', st2['schedule']['freq'] == 'interval'
              and st2['schedule']['interval_hours'] == 24, st2['schedule'])
        # 旧默认关键词迁移：law 旧默认（含 办法/条例/规定）→ 新领域词
        with open(cfg.state_path(), 'w', encoding='utf-8') as f:
            json.dump({'law': {'keywords': list(cfg.OLD_DEFAULT_KEYWORDS['law'])}}, f, ensure_ascii=False)
        st3 = cfg.load_state()
        check('旧默认关键词迁移为领域词（去掉 办法/条例/规定）',
              '办法' not in st3['law']['keywords'] and '条例' not in st3['law']['keywords']
              and '电力' in st3['law']['keywords'], st3['law']['keywords'])
        # 用户自己改过的关键词不动
        with open(cfg.state_path(), 'w', encoding='utf-8') as f:
            json.dump({'law': {'keywords': ['我的自定词']}}, f, ensure_ascii=False)
        st4 = cfg.load_state()
        check('用户自定关键词不迁移', st4['law']['keywords'] == ['我的自定词'], st4['law']['keywords'])


def test_kbdirs_mirror():
    print('\n== 外部采集内容同步进知识库分类目录 + 来源台账（2026-12-29） ==')
    import config as rootcfg
    import extlib.kbdirs as kbdirs
    tmp = tempfile.mkdtemp(prefix='extlib_kbdirs_')
    wd = os.path.join(tmp, '我的文档')
    os.makedirs(wd)
    saved = rootcfg.WORKDOCS_DIR
    rootcfg.WORKDOCS_DIR = wd
    try:
        dirs = kbdirs.ensure_dirs()
        check('知识库目录下建出 6 个分类目录', len(dirs) == 6
              and all(os.path.isdir(d) for d in dirs), dirs)
        names = sorted(os.listdir(wd))
        check('分类目录各自一个文件夹且直接位于文档库根',
              set(names) == {'行业标准', '学术文献', '技术规范', '法律法规', '政策', '制度'}, names)

        src_dir = os.path.join(tmp, 'archive')
        os.makedirs(src_dir)
        src = os.path.join(src_dir, '电力标准__abcd1234.html')
        with open(src, 'w', encoding='utf-8') as f:
            f.write('<html><body>电力标准正文</body></html>')
        rec = kbdirs.mirror_file('std', 'openstd', src, title='电力标准',
                                 source_url='https://example.com/std/1',
                                 publisher='国家标准委')
        check('同步成功', rec.get('ok') and os.path.isfile(rec.get('path') or ''), rec)
        p = rec.get('path') or ''
        check('落在 我的文档/行业标准/ 且去掉 __hash 后缀',
              os.path.dirname(p) == os.path.join(wd, '行业标准')
              and os.path.basename(p) == '电力标准.html',
              p)
        rec2 = kbdirs.mirror_file('std', 'openstd', src, title='电力标准',
                                  source_url='https://example.com/std/1')
        check('重复同步不重复写', rec2.get('ok') and rec2.get('created') is False, rec2)
        led = os.path.join(os.path.dirname(p), '_来源台账.json')
        data = json.load(open(led, encoding='utf-8'))
        check('来源台账按新类别目录存放', any(
            v.get('source_url') == 'https://example.com/std/1' and v.get('title') == '电力标准'
            and v.get('publisher') == '国家标准委' for v in data.values()), data)
        trec = kbdirs.write_text_entry('lit', 'arxiv', title='Power System Paper',
                                       text='摘要内容：power system stability',
                                       source_url='https://arxiv.org/abs/2612.00001',
                                       publisher='arXiv', pub_date='2026-12-29')
        check('没有归档原件的条目生成 txt', trec.get('ok') and os.path.isfile(trec.get('path') or ''), trec)
        check('txt 正文带来源 URL 与标题',
              'https://arxiv.org/abs/2612.00001' in open(trec['path'], encoding='utf-8').read()
              and 'Power System Paper' in open(trec['path'], encoding='utf-8').read())
        check('学术文献落在 我的文档/学术文献/ 且文件名干净',
              os.path.dirname(trec['path']) == os.path.join(wd, '学术文献')
              and os.path.basename(trec['path']) == 'Power System Paper.txt', trec)

        # 法律法规库按文档性质分到三个文件夹
        for name, want in (
                ('中华人民共和国电力法', '法律法规'),
                ('电力监管条例', '法律法规'),
                ('国家能源局关于印发《电网安全风险管控办法（试行）》的通知', '制度'),
                ('电力监控系统安全防护规定', '制度'),
                ('国家发展改革委关于加快配电网建设改造的指导意见', '政策')):
            lsrc = os.path.join(src_dir, name + '__12345678.html')
            with open(lsrc, 'w', encoding='utf-8') as f:
                f.write('<html><body>' + name + '</body></html>')
            lrec = kbdirs.mirror_file('law', 'nea', lsrc, title=name)
            check('法律库分类：%s → %s' % (name[:18], want),
                  lrec.get('ok') and os.path.dirname(lrec['path']) == os.path.join(wd, want)
                  and os.path.basename(lrec['path']) == name + '.html', lrec)

        # 旧布局迁移：我的文档/外部采集/<类>/<来源>/<文件> → 顶层分类目录，保留来源台账
        legacy = os.path.join(wd, '外部采集', '行业标准', '国家能源局')
        legacy2 = os.path.join(wd, '外部采集', '法律法规', '国家能源局')
        os.makedirs(legacy)
        os.makedirs(legacy2)
        lf = os.path.join(legacy, '旧标准__abcdef12.pdf')
        open(lf, 'wb').write(b'%PDF-old-standard')
        lf2 = os.path.join(legacy2, '电力供应与使用条例__11112222.html')
        open(lf2, 'w', encoding='utf-8').write('<html>电力供应与使用条例</html>')
        with open(os.path.join(wd, '外部采集', '行业标准', '_来源台账.json'), 'w', encoding='utf-8') as f:
            json.dump({'行业标准/国家能源局/旧标准__abcdef12.pdf': {
                'title': '旧标准', 'source_url': 'https://example.com/old'}}, f, ensure_ascii=False)
        with open(os.path.join(wd, '外部采集', '法律法规', '_来源台账.json'), 'w', encoding='utf-8') as f:
            json.dump({'法律法规/国家能源局/电力供应与使用条例__11112222.html': {
                'title': '电力供应与使用条例', 'source_url': 'https://example.com/law'}}, f, ensure_ascii=False)
        mrec = kbdirs.migrate_legacy_layout(sync_index=False)
        check('旧布局迁移完成且不丢文件', mrec.get('ok') and mrec.get('failed') == 0
              and mrec.get('moved') == 2, mrec)
        check('迁移返回旧→新路径映射（供索引同步）',
              sorted(tuple(m) for m in mrec.get('moves') or []) == sorted([
                  ('外部采集/行业标准/国家能源局/旧标准__abcdef12.pdf', '行业标准/旧标准.pdf'),
                  ('外部采集/法律法规/国家能源局/电力供应与使用条例__11112222.html',
                   '法律法规/电力供应与使用条例.html'),
              ]), mrec.get('moves'))
        check('旧文件迁到顶层分类目录并去哈希名',
              os.path.isfile(os.path.join(wd, '行业标准', '旧标准.pdf'))
              and os.path.isfile(os.path.join(wd, '法律法规', '电力供应与使用条例.html')))
        check('迁移后来源台账保留',
              any(v.get('source_url') == 'https://example.com/old'
                  for v in json.load(open(os.path.join(wd, '行业标准', '_来源台账.json'), encoding='utf-8')).values()))
        check('旧目录清理干净', not os.path.exists(os.path.join(wd, '外部采集')))
    finally:
        rootcfg.WORKDOCS_DIR = saved
        shutil.rmtree(tmp, ignore_errors=True)


TESTS = [
    test_dedupe,
    test_version_supersede,
    test_search_excludes_superseded,
    test_config_switch,
    test_list_delete_status_stats,
    test_collector_incremental,
    test_collector_failure_retry,
    test_runs_json_persisted,
    test_is_due,
    test_settings_v2,
    test_fetcher_offline,
    test_github_relevance,
    test_custom_sources_and_relevance,
    test_archive_incremental,
    test_fetch_document_no_redownload,
    test_collector_archive_counts,
    test_archive_end_to_end_http,
    test_collect_all_new_and_relevance,
    test_kbdirs_mirror,
]


def main():
    for fn in TESTS:
        fn()
    print('\n通过 %d 项' % OK)
    if FAILED:
        print('失败 %d 项:' % len(FAILED))
        for f in FAILED:
            print('  - ' + f)
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
