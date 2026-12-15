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

import hybrid_search as hs  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    check('单字「的」不值得检', hs.query_is_meaningful('的') is False)
    check('单字母「a」不值得检', hs.query_is_meaningful('a') is False)
    check('常规查询值得检', hs.query_is_meaningful('三条验证全部通过') is True)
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
    check('结果卡显示真实 vec_score', "_resultSim" in src and "vec_score" in src)
    check('检索页有示例', 'data-q="全量数据贯通的技术要求"' in src)
    check('检索页有最近检索', 'renderSearchHist' in src)
    check('空提交有提示', '请输入问题或关键词' in src)
    check('结果卡可打开原文', 'openSearchSource(' in src)
    check('结果卡可定位文档', 'locateSearchResult(' in src)
    check('结果卡可发给智能写作', "sessionStorage.setItem('kb_agent_prompt'" in src)
    agent = open(os.path.join(BASE, 'templates/agent.html'), encoding='utf-8').read()
    check('agent 页会接收检索片段', 'kb_agent_prompt' in agent)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
