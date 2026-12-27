#!/usr/bin/env python3
"""tests/test_search_relevance.py — B8 检索可信/可操作回归。

钉住：
  1. 单字/虚词/无意义查询直接返回空 + reason，不拿向量最近邻当答案；
  2. 原句在块里（S-133「三条验证全部通过」）时，exact 命中排第一；
  3. 结果卡不再把 RRF 分数当「相似度」（不再出现 1.010）；
  4. 检索页示例/历史/空提交提示，结果卡有打开原文/定位/发给智能写作。

跑法：./venv/bin/python tests/test_search_relevance.py
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import numpy as np  # noqa: E402
import hybrid_search as hs  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def test_single_chunk_negative_bm25_exact():
    """S-709：单块语料 BM25 IDF 全为负时，原文精确词不能被过滤。"""
    text = "机房夜间巡检复核口令：青松九号。夜间值班负责人：周宁。"

    class NegativeBM25:
        def __len__(self):
            return 1

        def get_scores(self, tokens):
            return np.array([-0.5493])

    saved = (hs.wiki.search, hs._current_fingerprint, hs._in_quiet_window, hs._STATE)
    hs.wiki.search = lambda q, k: [{
        'source': 'kbqa-standard-user-a10.txt', 'text': text, 'score': 0.99,
    }]
    hs._current_fingerprint = lambda: 'fp-test'
    hs._in_quiet_window = lambda: False
    hs._STATE = {
        'bm25': NegativeBM25(),
        'meta': [{'source': 'kbqa-standard-user-a10.txt', 'text': text}],
        'fingerprint': 'fp-test',
        'built_at': 0,
    }
    try:
        r = hs.search_hybrid_ex('青松九号', 3, use_cache=False)
    finally:
        hs.wiki.search, hs._current_fingerprint, hs._in_quiet_window, hs._STATE = saved
    top = (r.get('results') or [{}])[0]
    check('S-709 单块负 BM25 精确词仍命中', len(r.get('results') or []) == 1, r)
    check('S-709 exact 为真', top.get('exact') is True, top)
    check('S-709 保留负关键词分', (top.get('kw_score') or 0) < 0, top)
    check('S-709 标为向量+关键词', top.get('matched') == '向量+关键词', top)


def main():
    check('单字「的」不值得检', hs.query_is_meaningful('的') is False)
    check('单字母「a」不值得检', hs.query_is_meaningful('a') is False)
    check('常规查询值得检', hs.query_is_meaningful('三条验证全部通过') is True)
    test_single_chunk_negative_bm25_exact()
    r = hs.search_hybrid_ex('的', 5, use_cache=False)
    check('虚词查询返回空且有原因',
          r['results'] == [] and '输入更具体' in (r.get('reason') or ''), r)

    # 有真实索引时验证 S-133；没有该语料到机器上就跳过（不误报）
    try:
        hs.warm_sync()
        metas = hs._STATE.get('meta') or []
        has_phrase = any('三条验证全部通过' in (m.get('text') or '') for m in metas)
    except Exception:
        has_phrase = False
    if has_phrase:
        r = hs.search_hybrid_ex('三条验证全部通过', 5, use_cache=False)
        top = (r.get('results') or [{}])[0]
        check('S-133 原句命中排第一', top.get('exact') is True, top.get('source'))
        check('命中块确实含原句', '三条验证全部通过' in (top.get('text') or ''))
    else:
        print('  skip 当前索引无 S-133 原句语料，跳过原句命中用例')

    src = open(os.path.join(BASE, 'templates/main.html'), encoding='utf-8').read()
    check('结果卡不再用 1-score 当相似度', '相似度 ${(1-(r.score' not in src)
    check('结果卡显示真实 vec_score', "_resultMatch" in src and "vec_score" in src)
    check('检索页有示例', 'data-q="全量数据贯通的技术要求"' in src)
    check('检索页有最近检索', 'renderSearchHist' in src)
    check('空提交有引导（输入问题或关键词）',
          '检索结果会显示在这里' in src and '输入问题或关键词' in src)
    check('结果卡可打开原文', 'openSearchSource(' in src)
    check('结果卡可定位文档', 'locateSearchResult(' in src)
    check('结果卡可发给智能写作', "sessionStorage.setItem('kb_agent_prompt'" in src)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
