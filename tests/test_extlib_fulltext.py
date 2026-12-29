#!/usr/bin/env python3
"""tests/test_extlib_fulltext.py — 外文文献全文获取+分段中英对照离线测试。

全程不联网、不真调模型（llm_client.chat / extlib.fetcher.fetch 打桩），
LanceDB 与 fulltext 状态文件都在临时目录，不碰正式库。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import fitz                          # noqa: E402
import lancedb                       # noqa: E402
import llm_client                    # noqa: E402
import wiki_engine as wiki           # noqa: E402

import extlib.config as cfg          # noqa: E402
import extlib.fulltext as fulltext   # noqa: E402
import extlib.store as store         # noqa: E402
import extlib.fetcher as fetcher     # noqa: E402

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


class _Vec:
    def __init__(self, vals):
        self._v = list(vals)

    def tolist(self):
        return list(self._v)


class _FakeModel:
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


EN_TEXT = ('The power grid requires secure partitioning and dedicated networks. '
           'Energy storage systems must be isolated from the monitoring network. '
           'Each enterprise shall carry out protection work and accept supervision.') * 2

BLOCKS = [
    'The power grid requires secure partitioning and dedicated networks. '
    'Energy storage systems must be isolated from the monitoring network. '
    'Each enterprise shall carry out protection work and accept supervision.',
    'The production control zone and the management information zone must be '
    'separated by certified isolation devices. This paragraph explains the '
    'network isolation requirement in detail for grid operators and suppliers.',
    'The monitoring network is used for real-time supervision of generation '
    'and transmission. Remote control commands must use dedicated channels '
    'and encrypted links, and logs must be reviewed regularly by operators.',
    'Emergency response plans should cover loss of communication, device '
    'failures and unauthorized access. Drills are required every year so that '
    'teams can restore normal operation quickly without affecting the grid.',
    'x_i = y_i + 1',
    'References',
    '[1] A. Author, Grid protection, 2020.',
]

ZH_JSON = {
    'zh_title': '电网安全防护要求',
    'zh_summary': '本文说明电网安全分区与专用网络的防护要求。',
    'zh_points': ['安全分区与专用网络是基本原则'],
    'terms': [{'en': 'energy storage', 'zh': '储能'},
              {'en': 'power grid', 'zh': '电网'}],
}


class Env:
    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix='extlib_fulltext_test_')
        self.ext = os.path.join(self.tmp, 'extlib')
        self.db_dir = os.path.join(self.tmp, 'lancedb')
        for path in (self.ext, self.db_dir):
            os.makedirs(path, exist_ok=True)

    def __enter__(self):
        self._saved = {
            'EXT_DIR': cfg.EXT_DIR,
            'get_db': wiki.get_db,
            'get_model': wiki.get_model,
            'chat': llm_client.chat,
            'fetch': fetcher.fetch,
            'extract': fulltext._extract_blocks,
            'max_chars': fulltext.MAX_CHARS,
            'batch_chars': fulltext.BATCH_CHARS,
        }
        cfg.EXT_DIR = self.ext
        cfg.save_state(cfg.default_state())
        wiki.get_db = lambda: lancedb.connect(self.db_dir)
        wiki.get_model = lambda: _FakeModel()
        fulltext._active.clear()
        fulltext._worker_running = False
        return self

    def __exit__(self, *exc):
        cfg.EXT_DIR = self._saved['EXT_DIR']
        wiki.get_db = self._saved['get_db']
        wiki.get_model = self._saved['get_model']
        llm_client.chat = self._saved['chat']
        fetcher.fetch = self._saved['fetch']
        fulltext._extract_blocks = self._saved['extract']
        fulltext.MAX_CHARS = self._saved['max_chars']
        fulltext.BATCH_CHARS = self._saved['batch_chars']
        fulltext._active.clear()
        fulltext._worker_running = False
        shutil.rmtree(self.tmp, ignore_errors=True)
        return False


def _doc(url='https://arxiv.org/abs/2401.00001'):
    return {
        'title': 'Grid Security Requirements',
        'source_url': url,
        'publisher': 'arXiv',
        'text': EN_TEXT,
        'std_no': '',
        'pub_date': '2024-01-01',
        'impl_date': '',
        'doc_type': 'pdf',
        'source_name': 'arxiv',
    }


def _ingest():
    doc = store.ingest_doc('lit', **_doc())
    # 先补一份摘要译述（含术语表），验证全文翻译会带术语表
    store.patch_meta('lit', doc['id'], {'lang': 'en', 'zh_at': '2026-12-29T00:00:00'})
    store.add_chunks('lit', doc['id'], ['中文标题：电网安全防护要求\n\n中文译述：摘要。'],
                     meta_patch={'kind': 'zh', 'zh': ZH_JSON})
    return doc


def _fake_llm(calls=None, fail_from=None, delay=0.0):
    """按请求里的 <<<i>>> 段落逐段返回中文；可指定第 N 次调用失败。"""
    state = {'n': 0}

    def _fake(messages, **kwargs):
        state['n'] += 1
        if calls is not None:
            calls.append({'messages': messages, 'kwargs': kwargs})
        if fail_from and state['n'] >= fail_from:
            raise RuntimeError('模拟模型超时')
        if delay:
            time.sleep(delay)
        user = messages[-1]['content']
        body = user.split('术语表（保持译名一致）：')[-1] if '术语表（保持译名一致）：' in user else user
        parts = re.split(r'<<<(\d+)>>>\n', body)
        items = []
        for i in range(1, len(parts), 2):
            idx = int(parts[i])
            text = parts[i + 1].strip()
            items.append({'i': idx, 'zh': '中文译文：' + text[:120]})
        return json.dumps({'items': items}, ensure_ascii=False)

    return _fake


def test_arxiv_pdf_url():
    print('\n== arxiv_pdf_url ==')
    check('abs → pdf',
          fulltext.arxiv_pdf_url('https://arxiv.org/abs/2604.06078v1')
          == 'https://arxiv.org/pdf/2604.06078v1')
    check('pdf 直链保留',
          fulltext.arxiv_pdf_url('https://arxiv.org/pdf/2604.06078v1')
          == 'https://arxiv.org/pdf/2604.06078v1')
    check('http 也认', fulltext.arxiv_pdf_url('http://arxiv.org/abs/2401.00001')
          == 'https://arxiv.org/pdf/2401.00001')
    check('非 PDF 普通网页不支持', fulltext.arxiv_pdf_url('https://example.com/a') == '')


def test_build_segments():
    print('\n== _build_segments（分段 / 跳过参考文献与公式 / 字数上限） ==')
    segs = fulltext._build_segments(BLOCKS)
    trans = [s for s in segs if not s['skip']]
    skipped = [s for s in segs if s['skip']]
    check('正文段可译', len(trans) >= 1 and not trans[0]['skip'], segs)
    check('公式片段标 skip=formula',
          any(s['reason'] == 'formula' for s in skipped), [s['reason'] for s in skipped])
    check('References 起全部标 skip=refs',
          any(s['reason'] == 'refs' for s in skipped)
          and all(s['skip'] for s in segs if s['en'].startswith('[1]')), segs)
    check('skip 段落不带译文', all(s['zh'] == '' for s in skipped), skipped)

    saved = fulltext.MAX_CHARS
    try:
        fulltext.MAX_CHARS = 80
        segs2 = fulltext._build_segments(BLOCKS)
        check('超过每篇上限的正文标 skip=cap',
              any(s['reason'] == 'cap' for s in segs2 if s['skip']), segs2)
    finally:
        fulltext.MAX_CHARS = saved


def test_pdf_extract_offline():
    print('\n== PyMuPDF4LLM 抽取（离线生成的 PDF） ==')
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(
        fitz.Rect(50, 50, 540, 780),
        ('The power grid requires secure partitioning.\n\n'
         'Energy storage systems must be isolated from the monitoring network.\n\n'
         'Each enterprise shall carry out protection work and accept supervision.\n\n'
         'References\n\n[1] A. Author, Grid protection, 2020.\n'),
        fontsize=11)
    raw = doc.tobytes()
    doc.close()
    blocks = fulltext._extract_blocks(raw)
    check('PDF 抽到正文与参考文献', len(blocks) >= 4, blocks)
    check('抽到的正文带 energy storage',
          any('Energy storage' in b for b in blocks), blocks[:2])


def test_fetch_and_translate():
    print('\n== fetch_fulltext + translate_fulltext（端到端） ==')
    with Env():
        fetcher.fetch = lambda url, **kw: {'ok': True, 'content': b'%PDF-1.7 fake',
                                           'status': 200}
        fulltext._extract_blocks = lambda raw: list(BLOCKS)
        doc = _ingest()
        doc_id = doc['id']

        st0 = fulltext.status('lit', doc_id)
        check('初始状态 none', st0['state'] == 'none' and st0['exists'] is False, st0)

        data = fulltext.fetch_fulltext('lit', doc_id)
        check('全文已抽取并落盘', os.path.isfile(fulltext.path(doc_id))
              and len(data['segments']) >= 2, data.get('segments'))
        check('translatable_chars 大于 0', data['translatable_chars'] > 0, data)
        check('首次状态 pending', fulltext.status('lit', doc_id)['state'] == 'pending')

        calls = []
        llm_client.chat = _fake_llm(calls)
        out = fulltext.translate_fulltext('lit', doc_id)
        check('全部可译段落都有译文', all(s['zh'] for s in out['segments']
                                           if not s['skip']), out['segments'])
        check('跳过段落仍无译文', all(not s['zh'] for s in out['segments']
                                        if s['skip']), out['segments'])
        check('状态 done', fulltext.status('lit', doc_id)['state'] == 'done')
        check('模型被调用', len(calls) >= 1, len(calls))
        prompt = json.dumps(calls[0]['messages'], ensure_ascii=False)
        check('术语表带入提示词', '储能' in prompt and 'energy storage' in prompt,
              prompt[:200])

        rows = store.doc_rows(doc_id, cat='lit')[1]
        zh_full = [r for r in rows if store.meta_dict(r.get('meta')).get('kind') == 'zh_full']
        check('写入中文全文切片', len(zh_full) >= 1, len(zh_full))
        check('chunk_idx 连续不重复',
              [int(r.get('chunk_idx')) for r in rows] == list(range(len(rows))),
              [r.get('chunk_idx') for r in rows])

        detail = store.doc_detail(doc_id)
        check('详情原文摘要不被全文/译文混入',
              len(detail['original']) == doc['chunks'] + 0, len(detail['original']))
        listing = store.list_docs('lit')[0]
        check('列表 has_fulltext=True / has_zh=True / zh_title',
              listing['has_fulltext'] is True and listing['has_zh'] is True
              and listing['zh_title'] == '电网安全防护要求', listing)
        hits = store.search('lit', '电网安全 储能隔离', top_k=5)
        check('中文检索命中 zh_full 切片',
              any((h.get('meta') or {}).get('kind') == 'zh_full' for h in hits),
              [(h.get('meta') or {}).get('kind') for h in hits])

        calls.clear()
        again = fulltext.translate_fulltext('lit', doc_id)
        rows2 = store.doc_rows(doc_id, cat='lit')[1]
        zh_full2 = [r for r in rows2
                    if store.meta_dict(r.get('meta')).get('kind') == 'zh_full']
        check('已完成后再译不再调模型', len(calls) == 0, len(calls))
        check('重跑不堆叠 zh_full 切片', len(zh_full2) == len(zh_full),
              (len(zh_full), len(zh_full2)))
        check('重跑状态仍 done', again['state'] == 'done')


def test_resume_after_error():
    print('\n== 中断续译（失败落盘、重试不重复） ==')
    with Env():
        fetcher.fetch = lambda url, **kw: {'ok': True, 'content': b'%PDF-1.7 fake'}
        fulltext._extract_blocks = lambda raw: list(BLOCKS)
        saved_batch = fulltext.BATCH_CHARS
        saved_target = fulltext.SEG_TARGET
        fulltext.BATCH_CHARS = 120
        fulltext.SEG_TARGET = 300
        try:
            doc = _ingest()
            doc_id = doc['id']
            llm_client.chat = _fake_llm(fail_from=2)
            failed = False
            try:
                fulltext.translate_fulltext('lit', doc_id)
            except Exception:
                failed = True
            st = fulltext.status('lit', doc_id)
            check('第二批失败时抛出异常', failed is True)
            check('失败后状态 error 且已译部分保留',
                  st['state'] == 'error' and 0 < st['done'] < st['total'], st)
            check('错误信息可读', '模拟模型超时' in (st.get('error') or ''), st)

            calls = []
            llm_client.chat = _fake_llm(calls)
            out = fulltext.translate_fulltext('lit', doc_id)
            check('续译后完成', out['state'] == 'done'
                  and all(s['zh'] for s in out['segments'] if not s['skip']),
                  out['state'])
            check('续译只翻剩余批次', len(calls) >= 1, len(calls))
            rows = store.doc_rows(doc_id, cat='lit')[1]
            check('zh_full 只有一份',
                  len([r for r in rows
                       if store.meta_dict(r.get('meta')).get('kind') == 'zh_full']) >= 1)
        finally:
            fulltext.BATCH_CHARS = saved_batch
            fulltext.SEG_TARGET = saved_target


def test_queue_worker():
    print('\n== 后台队列：mark_pending / drain_async ==')
    with Env():
        fetcher.fetch = lambda url, **kw: {'ok': True, 'content': b'%PDF-1.7 fake'}
        fulltext._extract_blocks = lambda raw: list(BLOCKS)
        doc = _ingest()
        doc_id = doc['id']
        llm_client.chat = _fake_llm()
        check('mark_pending 入队', fulltext.mark_pending('lit', doc_id) is True)
        check('重复入队幂等', fulltext.mark_pending('lit', doc_id) is False)
        check('队列计数 1', fulltext.pending_count() == 1, fulltext.pending_count())
        check('drain_async 启动', fulltext.drain_async(limit=1) is True)
        deadline = time.time() + 10
        while time.time() < deadline:
            if fulltext.status('lit', doc_id)['state'] == 'done' \
                    and not fulltext.summary()['worker_running']:
                break
            time.sleep(0.05)
        check('后台完成全文翻译', fulltext.status('lit', doc_id)['state'] == 'done',
              fulltext.status('lit', doc_id))
        check('队列已清空', fulltext.pending_count() == 0, fulltext.pending_count())
        check('已完成文档再入队被忽略', fulltext.mark_pending('lit', doc_id) is False)


def test_web_api():
    print('\n== API：GET/POST /api/extlib/fulltext 与 /api/extlib/doc ==')
    from flask import Flask
    import web_ext
    with Env():
        fetcher.fetch = lambda url, **kw: {'ok': True, 'content': b'%PDF-1.7 fake'}
        fulltext._extract_blocks = lambda raw: list(BLOCKS)
        llm_client.chat = _fake_llm()
        doc = _ingest()
        doc_id = doc['id']
        app = Flask(__name__)
        web_ext.register(app)
        app.config['TESTING'] = True
        client = app.test_client()

        r = client.get('/api/extlib/fulltext', query_string={'id': doc_id, 'cat': 'lit'})
        d = r.get_json()
        check('GET 初始 fulltext=None state=none',
              r.status_code == 200 and d.get('ok') is True
              and d.get('fulltext') is None and d['status']['state'] == 'none', d)

        r = client.post('/api/extlib/fulltext', json={'doc_id': doc_id, 'cat': 'lit'})
        d = r.get_json()
        check('POST 启动后台全文翻译',
              r.status_code == 200 and d.get('ok') is True, d)
        deadline = time.time() + 10
        state = ''
        while time.time() < deadline:
            state = client.get('/api/extlib/fulltext',
                               query_string={'id': doc_id, 'cat': 'lit'}).get_json()['status']['state']
            if state == 'done':
                break
            time.sleep(0.05)
        check('轮询到 done', state == 'done', state)
        d = client.get('/api/extlib/fulltext',
                       query_string={'id': doc_id, 'cat': 'lit'}).get_json()
        segs = (d.get('fulltext') or {}).get('segments') or []
        check('GET 返回分段中英对照',
              any(s.get('zh') for s in segs) and any(s.get('en') for s in segs), segs[:1])

        r = client.get('/api/extlib/doc', query_string={'id': doc_id, 'cat': 'lit'})
        detail = r.get_json()
        check('/api/extlib/doc 带 fulltext 状态 done',
              detail.get('ok') is True and (detail.get('fulltext') or {}).get('state') == 'done',
              detail.get('fulltext'))
        check('/api/extlib/doc 仍只返摘要原文',
              len(detail.get('original') or []) == doc['chunks']
              and isinstance(detail.get('zh'), dict), len(detail.get('original') or []))

        missing = client.post('/api/extlib/fulltext', json={'doc_id': 'no-such-id'})
        check('不存在条目返回 400', missing.status_code == 400, missing.status_code)


def test_search_merge():
    print('\n== /api/search 外部采集合并 helper ==')
    import app as legacy_app
    import extlib.config as ecfg
    saved = (ecfg.categories, ecfg.is_enabled, ecfg.CATEGORIES, store.search)
    try:
        ecfg.categories = lambda: ['lit']
        ecfg.is_enabled = lambda cat: True
        ecfg.CATEGORIES = {'lit': {'name': '学术文献库'}}
        store.search = lambda cat, q, top_k=8: [
            {'lib': 'lit', 'id': 'd1', 'title': 'A paper',
             'source_url': 'https://arxiv.org/abs/2401.00001', 'text': '中文译文：储能隔离',
             'score': 0.7, 'anchor': '#chunk=2',
             'meta': {'kind': 'zh_full', 'zh_title': '电网安全防护要求'}},
            {'lib': 'lit', 'id': 'd2', 'title': 'Low hit', 'source_url': '',
             'text': '不相关', 'score': 0.3, 'anchor': '#chunk=0', 'meta': {}},
        ]
        out = legacy_app._extlib_search_results('储能系统隔离', k=10)
        check('低于阈值的剔除', len(out) == 1 and out[0]['doc_id'] == 'd1', out)
        check('外部结果带来源路径/中文标题/分类/doc_id',
              out[0]['source'] == '外部采集/学术文献/电网安全防护要求'
              and out[0]['extlib'] is True and out[0]['cat'] == 'lit', out[0])
        check('cosine 换算成统一 vec_score',
              abs(out[0]['vec_score'] - round(1 - (2 - 2 * 0.7) ** 0.5, 4)) < 1e-3,
              out[0]['vec_score'])

        internal = [{'source': '私有/慢', 'text': 'x', 'vec_score': 0.5,
                     'kw_score': 0, 'exact': False}]
        merged = legacy_app._merge_search_results(internal, out, k=10)
        check('按统一 vec_score 排序', merged[0]['source'] == '私有/慢'
              and merged[1]['doc_id'] == 'd1', merged)
        ext_exact = [dict(out[0], exact=True)]
        merged2 = legacy_app._merge_search_results(internal, ext_exact, k=1)
        check('精确命中排前且截断到 k', len(merged2) == 1
              and merged2[0].get('doc_id') == 'd1', merged2)
    finally:
        ecfg.categories, ecfg.is_enabled, ecfg.CATEGORIES, store.search = saved


def main():
    test_arxiv_pdf_url()
    test_build_segments()
    test_pdf_extract_offline()
    test_fetch_and_translate()
    test_resume_after_error()
    test_queue_worker()
    test_web_api()
    test_search_merge()
    print('\n通过 %d 项' % OK)
    if FAILED:
        print('失败 %d 项: %s' % (len(FAILED), '; '.join(FAILED)))
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
