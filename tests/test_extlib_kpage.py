#!/usr/bin/env python3
"""tests/test_extlib_kpage.py — 外部条目编译知识页（extlib.kpage）离线测试。

全程不联网、不真调模型：
- LLM 一律打桩（llm_client.chat），按需返回固定 JSON / 伪造证据 / 抛异常；
- LanceDB 用临时目录 + 假向量模型；
- KPAGE_DIR 指到临时目录（同时改 extlib.kpage.KPAGE_DIR 与根 config.KPAGE_DIR，
  kpage 用前者，insights 用后者），绝不写进 data/knowledge_pages 真目录。

覆盖：
1. compile_doc 字段与知识页 schema（能被 insights.load_kpages() 读到）
2. 幂等（第二次 skipped）与 force 重编
3. LLM 异常 → ok=False 且不产生 json 文件
4. evidence 不在原文 → 丢该要点；全部丢弃 → 失败
5. batch 优先级/汇总、running 防重入、delete 后重编
6. API：GET /api/extlib/kpage_state、POST /api/extlib/kpage（单条/批量）、kpage_delete

跑法：./venv/bin/python tests/test_extlib_kpage.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import lancedb                       # noqa: E402
import wiki_engine as wiki           # noqa: E402
import llm_client                    # noqa: E402
import config as root_config         # noqa: E402
import insights                      # noqa: E402
from flask import Flask              # noqa: E402

import web_ext                       # noqa: E402
import extlib.config as cfg          # noqa: E402
import extlib.store as store         # noqa: E402
import extlib.kpage as kpage         # noqa: E402

FAILED = []
OK = 0


def check(name, cond, extra=''):
    global OK
    if cond:
        OK += 1
        print('  ok  ' + name)
    else:
        FAILED.append(name)
        print('  FAIL ' + name + (('  ' + str(extra)) if extra else ''))


# --------------------------------------------------------------------------
# 测试环境
# --------------------------------------------------------------------------
class _Vec:
    def __init__(self, vals):
        self._v = list(vals)

    def tolist(self):
        return list(self._v)


class _FakeModel:
    """8 维确定性向量：不加载真模型，但让检索/排序走真实代码路径。"""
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


# 一段足够判定/编译的正文：三句话分别对应下面 PAGE_JSON 里的三条 evidence
TEXT = ('第1条 安全分区、网络专用、横向隔离、纵向认证是电力监控系统安全防护的基本原则。\n\n'
        '第2条 各电力企业应当按照本规定开展安全防护工作，并接受监督管理。\n\n'
        '第3条 电力监控系统安全防护实行分区分域管理。')

PAGE_JSON = {
    'title': '电力监控安全防护要点',
    'summary': '规定电力监控系统安全防护的基本原则与企业管理要求。',
    'points': [
        {'text': '安全分区与网络专用是基本原则',
         'evidence': '安全分区、网络专用、横向隔离、纵向认证是电力监控系统安全防护的基本原则。'},
        {'text': '电力企业应开展防护工作并接受监督',
         'evidence': '各电力企业应当按照本规定开展安全防护工作，并接受监督管理。'},
        {'text': '实行分区分域管理',
         'evidence': '电力监控系统安全防护实行分区分域管理。'},
    ],
    'tags': ['电力', '安全防护', '监控系统'],
}


class Env:
    """每个用例一套干净目录；退出时恢复所有被打桩的模块属性。"""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix='extlib_kpage_test_')
        self.ext = os.path.join(self.tmp, 'extlib')
        self.db_dir = os.path.join(self.tmp, 'lancedb')
        self.kpages = os.path.join(self.tmp, 'kpages')
        for path in (self.ext, self.db_dir, self.kpages):
            os.makedirs(path, exist_ok=True)

    def __enter__(self):
        self._saved = {
            'EXT_DIR': cfg.EXT_DIR,
            'kpage_dir': kpage.KPAGE_DIR,
            'cfg_kpage_dir': root_config.KPAGE_DIR,
            'get_db': wiki.get_db,
            'get_model': wiki.get_model,
            'chat': llm_client.chat,
        }
        cfg.EXT_DIR = self.ext
        kpage.KPAGE_DIR = self.kpages
        # insights.load_kpages 直接读根配置的 KPAGE_DIR，两边都指向同一临时目录，
        # 才能验证「写出来的 json 真能被站内 Wiki/洞察读到」。
        root_config.KPAGE_DIR = self.kpages
        cfg.save_state(cfg.default_state())
        wiki.get_db = lambda: lancedb.connect(self.db_dir)
        wiki.get_model = lambda: _FakeModel()
        return self

    def __exit__(self, *exc):
        cfg.EXT_DIR = self._saved['EXT_DIR']
        kpage.KPAGE_DIR = self._saved['kpage_dir']
        root_config.KPAGE_DIR = self._saved['cfg_kpage_dir']
        wiki.get_db = self._saved['get_db']
        wiki.get_model = self._saved['get_model']
        llm_client.chat = self._saved['chat']
        shutil.rmtree(self.tmp, ignore_errors=True)
        return False


def _doc(title='电力监控系统安全防护规定', url='https://example.com/a.pdf', text=None):
    return {
        'title': title,
        'source_url': url,
        'publisher': '测试发布方',
        'text': text if text is not None else TEXT,
        'std_no': '',
        'pub_date': '2024-01-01',
        'impl_date': '',
        'doc_type': 'pdf',
        'source_name': 'test',
    }


def fake_chat(payload=PAGE_JSON, calls=None):
    def _fake(messages, **kwargs):
        if calls is not None:
            calls['n'] += 1
        return json.dumps(payload, ensure_ascii=False)
    return _fake


def kpage_files():
    return [f for f in os.listdir(kpage._kpage_dir()) if f.endswith('.json')]


# --------------------------------------------------------------------------
# 1. 编译字段 + 幂等 + force
# --------------------------------------------------------------------------
def test_compile_fields_idempotent():
    print('\n== compile_doc 字段 / 幂等 / force ==')
    with Env():
        calls = {'n': 0}
        llm_client.chat = fake_chat(calls=calls)
        doc = store.ingest_doc('std', **_doc())
        check('条目入库', doc['ok'] is True, doc)

        res = kpage.compile_doc('std', doc['id'])
        check('编译 ok', res['ok'] is True and res['skipped'] is False, res)
        check('要点数 = 3（全部证据都在原文）', res['points'] == 3, res)
        check('返回 id/kpage_path/ms',
              res['id'].startswith('ext_') and res['kpage_path'].endswith('.json')
              and isinstance(res['ms'], int), res)
        check('知识页文件已落盘', len(kpage_files()) == 1, kpage_files())
        check('只调了一次模型', calls['n'] == 1, calls)

        pages = insights.load_kpages(force=True)
        page = [p for p in pages if p.get('id') == res['id']]
        check('insights.load_kpages 能读到', len(page) == 1, pages)
        page = page[0] if page else {}
        check('schema 字段齐全',
              {'id', 'title', 'summary', 'points', 'tags', 'category', 'source',
               'source_name', 'chars', 'created', 'quality'} <= set(page), sorted(page))
        check('category 用库名', page.get('category') == '行业标准', page.get('category'))
        check('source 用条目 URL', page.get('source') == 'https://example.com/a.pdf',
              page.get('source'))
        check('source_name 用条目标题',
              page.get('source_name') == '电力监控系统安全防护规定', page.get('source_name'))
        check('chars 为原文长度', int(page.get('chars') or 0) == len(TEXT),
              page.get('chars'))
        check('每条 point 有 text + evidence',
              all(p.get('text') and p.get('evidence') for p in page.get('points') or []),
              page.get('points'))
        q = page.get('quality') or {}
        check('quality 字段齐全',
              q.get('ok') is True and isinstance(q.get('score'), int)
              and q.get('issues') == [] and bool(q.get('checked_at')), q)

        again = kpage.compile_doc('std', doc['id'])
        check('第二次 skipped', again['ok'] is True and again['skipped'] is True, again)
        check('skipped 不再调模型', calls['n'] == 1, calls)
        check('skipped 仍返回要点数', again['points'] == 3, again)

        forced = kpage.compile_doc('std', doc['id'], force=True)
        check('force=True 重编', forced['ok'] is True and forced['skipped'] is False, forced)
        check('force 会再调模型', calls['n'] == 2, calls)


# --------------------------------------------------------------------------
# 2. LLM 失败 / 证据不足
# --------------------------------------------------------------------------
def test_llm_failure_no_file():
    print('\n== LLM 异常：ok=False 且不写文件 ==')
    with Env():
        doc = store.ingest_doc('std', **_doc())

        def boom(messages, **kwargs):
            raise RuntimeError('upstream 502')

        llm_client.chat = boom
        res = kpage.compile_doc('std', doc['id'])
        check('ok=False', res['ok'] is False, res)
        check('错误说明带 LLM 原因', 'LLM' in (res.get('error') or ''), res.get('error'))
        check('没有产生知识页文件', kpage_files() == [], kpage_files())
        item = kpage.load_state()['items'].get(doc['id']) or {}
        check('状态记为 failed 且带 error',
              item.get('status') == 'failed' and 'LLM' in (item.get('error') or ''), item)

        # 模型返回空串（思考链吃满预算的典型表现）
        llm_client.chat = lambda messages, **kwargs: ''
        res2 = kpage.compile_doc('std', doc['id'])
        check('空返回也算失败', res2['ok'] is False, res2)
        check('空返回不写文件', kpage_files() == [], kpage_files())

        # 模型返回非 JSON
        llm_client.chat = lambda messages, **kwargs: '好的，我总结如下：这就是一篇标准。'
        res3 = kpage.compile_doc('std', doc['id'])
        check('非 JSON 输出被拒', res3['ok'] is False, res3)


def test_evidence_filter():
    print('\n== evidence 校验（不在原文的要点被丢弃） ==')
    with Env():
        doc = store.ingest_doc('std', **_doc())
        payload = {
            'title': '电力监控安全防护',
            'summary': '关于电力监控系统安全防护的原则要求。',
            'points': [
                {'text': '真实要点一',
                 'evidence': '安全分区、网络专用、横向隔离、纵向认证是电力监控系统安全防护的基本原则。'},
                {'text': '编造要点', 'evidence': '原文里根本没有这句话，完全是模型编的。'},
                {'text': '真实要点二', 'evidence': '电力监控系统安全防护实行分区分域管理。'},
            ],
            'tags': ['电力'],
        }
        llm_client.chat = fake_chat(payload)
        res = kpage.compile_doc('std', doc['id'])
        check('部分证据不合格仍成功', res['ok'] is True, res)
        check('保留 2 条、丢弃 1 条',
              res['points'] == 2 and res['dropped'] == 1, res)
        page = json.load(open(res['kpage_path'], encoding='utf-8'))
        texts = [p['text'] for p in page['points']]
        check('编造要点没进知识页', '编造要点' not in texts, texts)
        check('quality 分数按命中率打折', page['quality']['score'] < 100,
              page['quality'])

        # 全部要点证据都不在原文 → 失败，且不写文件
        doc2 = store.ingest_doc('std', **_doc(title='第二篇', url='https://example.com/b.pdf'))
        bad = dict(payload)
        bad['points'] = [{'text': 'x', 'evidence': '这句子原文里不存在吧'},
                         {'text': 'y', 'evidence': '另一句也不存在'}]
        llm_client.chat = fake_chat(bad)
        before = len(kpage_files())
        res2 = kpage.compile_doc('std', doc2['id'])
        check('全部丢弃 → ok=False', res2['ok'] is False, res2)
        check('全部丢弃 → 明确说明证据问题', '证据' in (res2.get('error') or ''), res2)
        check('全部丢弃 → 不写文件', len(kpage_files()) == before, kpage_files())


# --------------------------------------------------------------------------
# 3. batch / running / delete
# --------------------------------------------------------------------------
def test_batch_and_delete():
    print('\n== batch / running 防重入 / delete 重编 ==')
    with Env():
        calls = {'n': 0}
        llm_client.chat = fake_chat(calls=calls)
        docs = [store.ingest_doc('std', **_doc(title='文档%d' % i,
                                               url='https://example.com/%d.pdf' % i))
                for i in range(3)]
        check('三篇入库', all(d['ok'] for d in docs), docs)

        # 人为塞一个「上次进程已死」的 running（超过 30 分钟），应能接管
        state = kpage.default_state()
        state.update(running=True, started_at='2020-01-01T00:00:00')
        kpage._save_state(state)
        check('过期 running 不算在跑', kpage.batch_running() is False)

        res = kpage.batch(limit=2)
        check('batch ok', res['ok'] is True, res)
        check('按 limit 只编 2 条', res['total'] == 2, res)
        check('批量结束 running=False', kpage.load_state()['running'] is False,
              kpage.load_state())
        check('last_run 有汇总', (kpage.load_state()['last_run'] or {}).get('total') == 2,
              kpage.load_state()['last_run'])

        summ = kpage.summary()
        check('summary 已编译 2 / 待编译 1 / 失败 0',
              summ['compiled'] == 2 and summ['pending'] == 1 and summ['failed'] == 0, summ)
        check('summary 有 items', isinstance(summ['items'], dict), type(summ['items']))

        # 重新把 running 置位：批量应拒绝重复启动
        state = kpage.load_state()
        state['running'] = True
        state['started_at'] = kpage._now()
        kpage._save_state(state)
        check('running 中 batch_running=True', kpage.batch_running() is True)
        res2 = kpage.batch(limit=2)
        check('running 中拒绝再启动', res2['ok'] is False and res2.get('running') is True,
              res2)
        state = kpage.load_state()
        state['running'] = False
        kpage._save_state(state)

        # 已编译的再点批量不重复花钱
        res3 = kpage.batch(limit=5)
        check('已编译条目被跳过', res3['total'] == 1, res3)

        # 删除后可以重编
        target = docs[0]['id']
        first = kpage.compile_doc('std', target)
        page_path = first['kpage_path']
        check('目标已编译', os.path.isfile(page_path), page_path)
        deleted = kpage.delete_kpage(target)
        check('delete_kpage ok', deleted['ok'] is True and deleted['deleted'] is True,
              deleted)
        check('json 已删除', not os.path.isfile(page_path))
        check('状态项已清除', target not in kpage.load_state()['items'])
        redo = kpage.compile_doc('std', target)
        check('删除后可重编', redo['ok'] is True and redo['skipped'] is False, redo)
        check('重编文件回来了', os.path.isfile(page_path))


# --------------------------------------------------------------------------
# 4. API
# --------------------------------------------------------------------------
def _client():
    app = Flask(__name__)
    web_ext.register(app)
    app.config['TESTING'] = True
    return app.test_client()


def test_api():
    print('\n== API：kpage_state / kpage / kpage_delete ==')
    with Env():
        calls = {'n': 0}
        llm_client.chat = fake_chat(calls=calls)
        docs = [store.ingest_doc('std', **_doc(title='接口文稿%d' % i,
                                               url='https://example.com/api%d.pdf' % i))
                for i in range(2)]
        client = _client()

        resp = client.get('/api/extlib/kpage_state')
        data = resp.get_json() or {}
        check('GET kpage_state 200 + ok', resp.status_code == 200 and data.get('ok') is True,
              (resp.status_code, data))
        check('kpage_state 汇总字段齐全',
              {'running', 'compiled', 'pending', 'failed', 'total', 'items', 'last_run'}
              <= set(data), sorted(data))

        resp = client.post('/api/extlib/kpage', json={})
        check('POST kpage 缺少 doc_id → 400', resp.status_code == 400, resp.status_code)

        resp = client.post('/api/extlib/kpage',
                           json={'doc_id': docs[0]['id'], 'cat': 'std'})
        data = resp.get_json() or {}
        check('POST kpage 单条 ok', resp.status_code == 200 and data.get('ok') is True,
              (resp.status_code, data))
        check('单条返回 points / kpage_path',
              data.get('points') == 3 and bool(data.get('kpage_path')), data)

        listed = client.get('/api/extlib/docs?cat=std&limit=10').get_json() or {}
        rows = {str(d.get('id')): d for d in (listed.get('docs') or [])}
        check('文档列表标出已编译知识页（▤ 徽章数据源）',
              rows.get(docs[0]['id'], {}).get('kpage') is True
              and rows.get(docs[1]['id'], {}).get('kpage') is False, rows)
        check('文档列表带 lang / content_hash（EN 徽章数据源）',
              all('lang' in d and 'content_hash' in d for d in rows.values()), rows)

        resp = client.post('/api/extlib/kpage',
                           json={'doc_id': '__missing_doc__', 'cat': 'std'})
        data = resp.get_json() or {}
        check('POST kpage 不存在的条目 → ok:false + 条目不存在',
              resp.status_code == 200 and data.get('ok') is False
              and data.get('error') == '条目不存在', data)

        # 已有批量在跑时再点一次：不重复启动、不报错，给 started:false
        check('前置 running 置位成功', kpage.claim_running() is True)
        resp = client.post('/api/extlib/kpage', json={'all': True, 'limit': 5})
        data = resp.get_json() or {}
        check('运行中再点批量 → started:false + running:true',
              resp.status_code == 200 and data.get('started') is False
              and data.get('running') is True, data)
        kpage.abandon_running('测试回收')

        # 批量：立即返回 started，再轮询到结束
        resp = client.post('/api/extlib/kpage', json={'all': True, 'limit': 5})
        data = resp.get_json() or {}
        check('POST kpage 批量 started', resp.status_code == 200
              and data.get('started') is True, (resp.status_code, data))
        final = {}
        for _ in range(100):
            final = client.get('/api/extlib/kpage_state').get_json() or {}
            if not final.get('running'):
                break
            time.sleep(0.05)
        check('批量跑完 running=False', final.get('running') is False, final)
        check('批量后全部已编译', final.get('compiled') == 2 and final.get('pending') == 0,
              final)

        resp = client.post('/api/extlib/kpage_delete', json={})
        check('POST kpage_delete 缺少 doc_id → 400', resp.status_code == 400,
              resp.status_code)
        resp = client.post('/api/extlib/kpage_delete',
                           json={'doc_id': docs[0]['id']})
        data = resp.get_json() or {}
        check('POST kpage_delete ok', resp.status_code == 200
              and data.get('ok') is True and data.get('deleted') is True, data)
        check('删除后 kpage_state 少一条已编译',
              (client.get('/api/extlib/kpage_state').get_json() or {}).get('compiled') == 1)

        # 失败路径：LLM 抛异常时接口也必须 200 + ok:false（不是 5xx）
        def boom(messages, **kwargs):
            raise RuntimeError('model down')

        llm_client.chat = boom
        resp = client.post('/api/extlib/kpage',
                           json={'doc_id': docs[0]['id'], 'force': True})
        data = resp.get_json() or {}
        check('LLM 异常时接口 200 + ok:false',
              resp.status_code == 200 and data.get('ok') is False
              and 'LLM' in (data.get('error') or ''), (resp.status_code, data))


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
TESTS = [
    test_compile_fields_idempotent,
    test_llm_failure_no_file,
    test_evidence_filter,
    test_batch_and_delete,
    test_api,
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
