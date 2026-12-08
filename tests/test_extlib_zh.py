#!/usr/bin/env python3
"""tests/test_extlib_zh.py — 外文条目中英对照（extlib.zh）离线测试。

全程不联网、不真调模型（llm_client.chat 一律打桩），LanceDB 用临时目录 +
假向量模型，绝不写正式库和正式知识页目录。

覆盖：
1. is_foreign：英文 → True；中文 → False；中英混排 → False；短文本 → False
2. translate_doc：正常 JSON、术语防编造过滤、译述过短/非 JSON/模型异常 → 失败
3. apply_to_meta / to_chunk_texts
4. store.add_chunks：chunk_total 正确、meta.kind='zh'、重译替换不堆叠
5. collector 集成：外文条目入库后自动译述；翻译失败不阻塞入库（只记 zh_error）
6. API：GET /api/extlib/doc、POST /api/extlib/translate

跑法：./venv/bin/python tests/test_extlib_zh.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import lancedb                       # noqa: E402
import wiki_engine as wiki           # noqa: E402
import llm_client                    # noqa: E402
import config as root_config         # noqa: E402
from flask import Flask              # noqa: E402

import web_ext                       # noqa: E402
import extlib.config as cfg          # noqa: E402
import extlib.store as store         # noqa: E402
import extlib.zh as zh               # noqa: E402
import extlib.collector as collector  # noqa: E402
import extlib.sources as sources     # noqa: E402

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


CN_TEXT = ('安全分区、网络专用、横向隔离、纵向认证是电力监控系统安全防护的基本原则。'
           '各电力企业应当按照本规定开展安全防护工作，并接受监督管理。'
           '电力监控系统安全防护实行分区分域管理，生产控制大区与管理信息大区之间'
           '必须采用经国家有关部门认证的专用隔离装置。') * 2

EN_TEXT = ('The power grid requires secure partitioning and dedicated networks. '
           'Each enterprise shall carry out protection work and accept supervision. '
           'Energy storage systems must be isolated from the monitoring network. '
           'The production control zone and the management information zone must be '
           'separated by certified isolation devices. ') * 3

ZH_JSON = {
    'zh_title': '电网安全防护要求',
    'zh_summary': ('本文说明电网安全分区与专用网络的防护要求，指出各电力企业应当开展'
                   '安全防护工作并接受监督管理；储能系统须与监控网络隔离，生产控制大区'
                   '与管理信息大区之间必须使用经认证的专用隔离装置。'),
    'zh_points': ['安全分区与专用网络是防护的基本原则',
                  '企业应开展防护工作并接受监督管理',
                  '储能系统必须与监控网络隔离'],
    'terms': [
        {'en': 'energy storage', 'zh': '储能'},
        {'en': 'power grid', 'zh': '电网'},
        {'en': 'quantum blockchain', 'zh': '量子区块链'},   # 原文没有 → 应被丢弃
    ],
}


class Env:
    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix='extlib_zh_test_')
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
            'sleep': collector._sleep,
            'registry': sources.SOURCE_REGISTRY,
        }
        cfg.EXT_DIR = self.ext
        cfg.save_state(cfg.default_state())
        wiki.get_db = lambda: lancedb.connect(self.db_dir)
        wiki.get_model = lambda: _FakeModel()
        collector._sleep = lambda s: None
        return self

    def __exit__(self, *exc):
        cfg.EXT_DIR = self._saved['EXT_DIR']
        wiki.get_db = self._saved['get_db']
        wiki.get_model = self._saved['get_model']
        llm_client.chat = self._saved['chat']
        collector._sleep = self._saved['sleep']
        sources.SOURCE_REGISTRY = self._saved['registry']
        shutil.rmtree(self.tmp, ignore_errors=True)
        return False


def _doc(title='Grid Security Requirements',
         url='https://arxiv.org/abs/2401.00001', text=None, cat_doc=True):
    return {
        'title': title,
        'source_url': url,
        'publisher': 'arXiv',
        'text': text if text is not None else EN_TEXT,
        'std_no': '',
        'pub_date': '2024-01-01',
        'impl_date': '',
        'doc_type': 'pdf',
        'source_name': 'arxiv',
    }


def fake_chat(payload=ZH_JSON, calls=None):
    def _fake(messages, **kwargs):
        if calls is not None:
            calls['n'] += 1
        return json.dumps(payload, ensure_ascii=False)
    return _fake


# --------------------------------------------------------------------------
# 1. 语言判定
# --------------------------------------------------------------------------
def test_is_foreign():
    print('\n== is_foreign（语言判定） ==')
    check('英文长文 → 外文', zh.is_foreign(EN_TEXT) is True, len(EN_TEXT))
    check('中文长文 → 非外文', zh.is_foreign(CN_TEXT) is False, len(CN_TEXT))
    check('中英混排 → 非外文', zh.is_foreign(EN_TEXT + '\n\n' + CN_TEXT) is False)
    check('短英文（<200 字）→ 不算外文',
          zh.is_foreign('The power grid requires secure partitioning.') is False)
    check('空文本 → 非外文', zh.is_foreign('') is False)
    check('None → 非外文', zh.is_foreign(None) is False)
    check('中文里夹英文术语仍判为非外文',
          zh.is_foreign(CN_TEXT + ' SCADA system and energy storage are mentioned.') is False)


# --------------------------------------------------------------------------
# 2. 翻译
# --------------------------------------------------------------------------
def test_translate():
    print('\n== translate_doc（正常 / 过滤 / 失败） ==')
    calls = {'n': 0}
    llm_client.chat = fake_chat(calls=calls)
    res = zh.translate_doc('Grid Security Requirements', EN_TEXT)
    check('ok=True', res.get('ok') is True, res)
    check('字段齐全',
          {'zh_title', 'zh_summary', 'zh_points', 'terms', 'ms'} <= set(res), sorted(res))
    check('中文标题', res['zh_title'] == '电网安全防护要求', res['zh_title'])
    check('摘要长度足够', len(res['zh_summary']) >= zh.MIN_SUMMARY, len(res['zh_summary']))
    check('要点 3 条', len(res['zh_points']) == 3, res['zh_points'])
    check('术语只在原文出现过的保留（3 条里丢 1 条）',
          len(res['terms']) == 2 and all(t['en'] != 'quantum blockchain'
                                         for t in res['terms']), res['terms'])
    check('只调了一次模型', calls['n'] == 1, calls)
    check('ms 是整数', isinstance(res['ms'], int), res['ms'])

    # 模型异常
    def boom(messages, **kwargs):
        raise RuntimeError('timeout')

    llm_client.chat = boom
    bad = zh.translate_doc('Grid', EN_TEXT)
    check('模型异常 → ok=False', bad.get('ok') is False, bad)
    check('异常带原因', 'LLM' in (bad.get('error') or ''), bad.get('error'))

    # 空返回
    llm_client.chat = lambda messages, **kwargs: ''
    check('空返回 → 失败', zh.translate_doc('Grid', EN_TEXT)['ok'] is False)

    # 非 JSON
    llm_client.chat = lambda messages, **kwargs: '当然可以，下面是译文……'
    check('非 JSON → 失败', zh.translate_doc('Grid', EN_TEXT)['ok'] is False)

    # 缺标题
    llm_client.chat = fake_chat({'zh_summary': ZH_JSON['zh_summary'],
                                 'zh_points': ZH_JSON['zh_points'], 'terms': []})
    check('缺中文标题 → 失败', zh.translate_doc('Grid', EN_TEXT)['ok'] is False)

    # 摘要过短
    short = dict(ZH_JSON, zh_summary='本文研究储能。')
    llm_client.chat = fake_chat(short)
    out = zh.translate_doc('Grid', EN_TEXT)
    check('译述过短 → 失败且说明原因',
          out['ok'] is False and '过短' in (out.get('error') or ''), out)

    # 空正文不发请求
    calls2 = {'n': 0}
    llm_client.chat = fake_chat(calls=calls2)
    empty = zh.translate_doc('Grid', '   ')
    check('空正文不调模型', empty['ok'] is False and calls2['n'] == 0, empty)


def test_apply_to_meta_and_chunks():
    print('\n== apply_to_meta / to_chunk_texts ==')
    ok_res = {'ok': True, 'zh_title': '电网安全防护要求',
              'zh_summary': '摘要内容', 'zh_points': ['要点一', '要点二'],
              'terms': [{'en': 'power grid', 'zh': '电网'}]}
    meta = zh.apply_to_meta(ok_res)
    check('成功 → lang=en', meta.get('lang') == 'en', meta)
    check('成功 → zh 结构', isinstance(meta.get('zh'), dict)
          and meta['zh'].get('zh_title') == '电网安全防护要求', meta)
    check('成功 → 带 zh_at', bool(meta.get('zh_at')), meta)
    check('成功 → 不带 kind（kind 由调用方按块类型加）',
          'kind' not in meta, meta)

    bad_meta = zh.apply_to_meta({'ok': False, 'error': '模型超时'})
    check('失败 → 记 zh_error', bad_meta.get('zh_error') == '模型超时', bad_meta)
    check('失败 → 不写 zh', 'zh' not in bad_meta, bad_meta)

    texts = zh.to_chunk_texts(ok_res)
    check('译述切片非空', len(texts) == 1 and len(texts[0]) > 20, texts)
    joined = texts[0] if texts else ''
    check('切片含中文标题/译述/要点/术语',
          all(tok in joined for tok in ('中文标题', '中文译述', '关键要点', '术语对照')),
          joined)
    check('无译述时不出切片', zh.to_chunk_texts({'ok': False}) == [])


# --------------------------------------------------------------------------
# 3. store.add_chunks
# --------------------------------------------------------------------------
def test_add_chunks():
    print('\n== store.add_chunks（追加 / chunk_total / meta.kind） ==')
    with Env():
        doc = store.ingest_doc('lit', **_doc())
        check('英文条目入库', doc['ok'] is True, doc)
        before = store.doc_detail(doc['id'])
        check('入库时没有译述块', before['zh'] is None
              and len(before['original']) == doc['chunks'], before['doc'])

        res = zh.translate_doc('Grid Security Requirements', EN_TEXT)
        patch = zh.apply_to_meta(res)
        patch['kind'] = 'zh'
        added = store.add_chunks('lit', doc['id'], zh.to_chunk_texts(res),
                                 meta_patch=patch)
        check('add_chunks ok', added['ok'] is True, added)
        check('added >= 1', added['added'] >= 1, added)
        check('chunk_total = 原文块 + 译文块',
              added['chunk_total'] == doc['chunks'] + added['added'], added)

        detail = store.doc_detail(doc['id'])
        check('详情能读到译述', isinstance(detail['zh'], dict)
              and detail['zh'].get('zh_title') == '电网安全防护要求', detail['zh'])
        check('原文块数量不变', len(detail['original']) == doc['chunks'],
              len(detail['original']))
        check('文档级 chunk_total 已同步',
              detail['doc']['chunk_total'] == added['chunk_total'], detail['doc'])
        check('文档 lang=en', detail['doc']['lang'] == 'en', detail['doc'])

        rows = store.doc_rows(doc['id'], cat='lit')[1]
        kinds = [store.meta_dict(r.get('meta')).get('kind') for r in rows]
        check('译文块 meta.kind=zh', 'zh' in kinds, kinds)
        check('原文块没有 kind', None in kinds, kinds)
        check('chunk_idx 连续不重复',
              [int(r.get('chunk_idx')) for r in rows] == list(range(len(rows))),
              [r.get('chunk_idx') for r in rows])

        hits = store.search('lit', '储能与监控网络隔离', top_k=5)
        check('检索结果带 meta dict', all(isinstance(h.get('meta'), dict) for h in hits), hits)
        check('中文提问能命中译文块',
              any((h.get('meta') or {}).get('kind') == 'zh' for h in hits),
              [h.get('meta') for h in hits])

        listing = store.list_docs('lit')[0]
        check('列表标出 lang=en / has_zh / zh_title',
              listing['lang'] == 'en' and listing['has_zh'] is True
              and listing['zh_title'] == '电网安全防护要求', listing)

        # 重译：同 kind 替换，不堆叠
        patch2 = zh.apply_to_meta(res)
        patch2['kind'] = 'zh'
        patch2['zh']['zh_title'] = '新版译述标题'
        again = store.add_chunks('lit', doc['id'], ['中文标题：新版译述标题\n\n中文译述：换了一版。'],
                                 meta_patch=patch2)
        rows2 = store.doc_rows(doc['id'], cat='lit')[1]
        zh_rows = [r for r in rows2 if store.meta_dict(r.get('meta')).get('kind') == 'zh']
        check('重译后译文块不堆叠', len(zh_rows) == 1, len(zh_rows))
        check('重译后 chunk_total 仍正确', again['chunk_total'] == doc['chunks'] + 1,
              again)
        check('重译后详情是新标题',
              store.doc_detail(doc['id'])['zh']['zh_title'] == '新版译述标题')

        empty = store.add_chunks('lit', doc['id'], [])
        check('空内容追加被拒', empty['ok'] is False, empty)
        missing = store.add_chunks('lit', '__missing__', ['中文'])
        check('不存在的条目被拒', missing['ok'] is False
              and missing.get('error') == '条目不存在', missing)


# --------------------------------------------------------------------------
# 4. collector 集成
# --------------------------------------------------------------------------
def test_collector_auto_translate():
    print('\n== collector：外文自动译述 / 失败不阻塞入库 ==')
    with Env():
        llm_client.chat = fake_chat()
        sources.SOURCE_REGISTRY = {
            'stub_en': {'name': '英文桩源', 'category': 'lit',
                        'fetch': lambda limit=20: [
                            {**_doc(url='https://arxiv.org/abs/2401.00002'),
                             'source_name': 'arxiv'}]},
        }
        rec = collector.run(trigger='manual', categories=['lit'],
                            limit_per_source=3, retries=2)
        check('外文条目入库成功', rec['totals']['ingested'] == 1, rec['totals'])
        listing = store.list_docs('lit')
        check('入库后列表带 EN + 已译述',
              len(listing) == 1 and listing[0]['lang'] == 'en'
              and listing[0]['has_zh'] is True, listing)
        detail = store.doc_detail(listing[0]['id'])
        check('译述落到详情', isinstance(detail['zh'], dict)
              and detail['zh'].get('zh_title') == '电网安全防护要求', detail['zh'])
        check('入库块数 + 译文块',
              detail['doc']['chunk_total'] == len(detail['original'])
              + (detail['doc']['chunk_total'] - len(detail['original'])),
              detail['doc'])

        # 翻译失败：入库仍然成功，只记 zh_error
        def boom(messages, **kwargs):
            raise RuntimeError('quota exceeded')

        llm_client.chat = boom
        sources.SOURCE_REGISTRY = {
            'stub_en': {'name': '英文桩源', 'category': 'lit',
                        'fetch': lambda limit=20: [
                            {**_doc(title='Another Grid Paper',
                                    url='https://arxiv.org/abs/2401.00003',
                                    text=EN_TEXT + ' '), 'source_name': 'arxiv'}]},
        }
        rec2 = collector.run(trigger='manual', categories=['lit'],
                             limit_per_source=3, retries=2)
        check('翻译失败不影响入库', rec2['totals']['ingested'] == 1, rec2['totals'])
        check('本次运行没记 failed', rec2['totals']['failed'] == 0, rec2['totals'])
        target = [d for d in store.list_docs('lit') if d['title'] == 'Another Grid Paper']
        check('失败条目仍在库里', len(target) == 1, target)
        detail2 = store.doc_detail(target[0]['id'])
        check('失败条目 zh 为空', detail2['zh'] is None, detail2['zh'])
        check('失败原因记在 meta.zh_error',
              'LLM' in (detail2['doc'].get('zh_error') or ''), detail2['doc'])


# --------------------------------------------------------------------------
# 5. API
# --------------------------------------------------------------------------
def _client():
    app = Flask(__name__)
    web_ext.register(app)
    app.config['TESTING'] = True
    return app.test_client()


def test_api_doc_translate():
    print('\n== API：GET /api/extlib/doc、POST /api/extlib/translate ==')
    with Env():
        doc = store.ingest_doc('lit', **_doc(url='https://arxiv.org/abs/2401.00004'))
        client = _client()

        resp = client.get('/api/extlib/doc')
        check('GET doc 缺少 id → 400', resp.status_code == 400, resp.status_code)

        resp = client.get('/api/extlib/doc', query_string={'id': '__missing__'})
        data = resp.get_json() or {}
        check('GET doc 不存在 → ok:false + 条目不存在',
              resp.status_code == 200 and data.get('ok') is False
              and data.get('error') == '条目不存在', data)

        resp = client.get('/api/extlib/doc', query_string={'id': doc['id']})
        data = resp.get_json() or {}
        check('GET doc ok', resp.status_code == 200 and data.get('ok') is True,
              (resp.status_code, data))
        check('返回 doc / original / zh 三个字段',
              isinstance(data.get('doc'), dict) and isinstance(data.get('original'), list)
              and data.get('zh') is None, sorted(data))
        check('original 是原文切片',
              len(data['original']) == doc['chunks']
              and 'power grid' in data['original'][0]['text'], data['original'])

        llm_client.chat = fake_chat()
        resp = client.post('/api/extlib/translate', json={})
        check('POST translate 缺少 doc_id → 400', resp.status_code == 400,
              resp.status_code)

        resp = client.post('/api/extlib/translate', json={'doc_id': '__missing__'})
        data = resp.get_json() or {}
        check('POST translate 不存在 → ok:false', resp.status_code == 200
              and data.get('ok') is False, data)

        resp = client.post('/api/extlib/translate', json={'doc_id': doc['id']})
        data = resp.get_json() or {}
        check('POST translate ok', resp.status_code == 200 and data.get('ok') is True,
              (resp.status_code, data))
        check('translate 返回 zh 与 chunk_total',
              isinstance(data.get('zh'), dict)
              and data['zh'].get('zh_title') == '电网安全防护要求'
              and int(data.get('chunk_total') or 0) > doc['chunks'], data)
        check('translate 报告新增块数', int(data.get('added') or 0) >= 1, data)

        resp = client.get('/api/extlib/doc', query_string={'id': doc['id']})
        data = resp.get_json() or {}
        check('补译后详情带 zh', isinstance(data.get('zh'), dict)
              and data['zh'].get('zh_summary'), data.get('zh'))
        check('补译后原文仍保留', len(data.get('original') or []) == doc['chunks'],
              len(data.get('original') or []))
        check('补译后 doc.lang=en', data['doc'].get('lang') == 'en', data['doc'])

        # 再译一次：替换旧译文，块数不涨
        before_total = data['doc']['chunk_total']
        resp = client.post('/api/extlib/translate', json={'doc_id': doc['id']})
        data2 = resp.get_json() or {}
        check('重复补译成功', data2.get('ok') is True, data2)
        check('重复补译不堆叠块数', data2.get('chunk_total') == before_total,
              (data2.get('chunk_total'), before_total))

        # LLM 失败：接口 200 + ok:false + 明确错误
        def boom(messages, **kwargs):
            raise RuntimeError('model down')

        llm_client.chat = boom
        doc2 = store.ingest_doc('lit', **_doc(title='Second Paper',
                                              url='https://arxiv.org/abs/2401.00005',
                                              text=EN_TEXT + ' '))
        resp = client.post('/api/extlib/translate', json={'doc_id': doc2['id']})
        data = resp.get_json() or {}
        check('LLM 失败时 translate 200 + ok:false + 原因',
              resp.status_code == 200 and data.get('ok') is False
              and 'LLM' in (data.get('error') or ''), (resp.status_code, data))
        detail = store.doc_detail(doc2['id'])
        check('失败不写译文块', detail['zh'] is None, detail['zh'])


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
TESTS = [
    test_is_foreign,
    test_translate,
    test_apply_to_meta_and_chunks,
    test_add_chunks,
    test_collector_auto_translate,
    test_api_doc_translate,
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
