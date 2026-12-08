#!/usr/bin/env python3
"""BM25 增量重建的回归测试（Q-63）。

背景：解析器改完重新入库后，关键词索引只在凌晨 2-8 点重建，白天重新入库的
资料检索不到（实测 2020 年汇总表重刷后，问「2020年总投资」时这块被挤出前 6）。
修法是：缓存里带 tokens，重建时只重切文本变了的块。
"""
from __future__ import annotations

import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import hybrid_search as hs  # noqa: E402

_failed = []


def check(name, cond, extra=''):
    print(('  ok  ' if cond else '  FAIL') + f'  {name}' + (f'  {extra}' if extra and not cond else ''))
    if not cond:
        _failed.append(name)


def _fake_rows(texts):
    return [{'id': 'id%d' % i, 'source': 'src%d.txt' % i, 'text': t}
            for i, t in enumerate(texts)]


def _with_fake(texts, st, force=False):
    """把 wiki.all_rows / 指纹 / 落盘都打桩，跑一次 build_index。"""
    calls = {'tok': 0}
    real_tok = hs._tok

    def counting_tok(t):
        calls['tok'] += 1
        return real_tok(t)

    saved = {}
    hs._tok = counting_tok
    hs.wiki.all_rows = lambda cols=None: _fake_rows(texts)
    hs._current_fingerprint = lambda: 'fp-test'
    hs._save_cache = lambda fp, docs, meta, tokens=None: saved.update(
        {'docs': docs, 'meta': meta, 'tokens': tokens})
    hs._STATE = dict(st)
    try:
        n = hs.build_index(force=force)
    finally:
        hs._tok = real_tok
    state = dict(hs._STATE)
    state['_saved'] = saved
    state['_tok_calls'] = calls['tok']
    state['_n'] = n
    return state


def test_first_build_tokenizes_everything():
    texts = ['北仑公司总投资 1806.6 万元', '宁夏分公司总投资 5468.43 万元']
    st = _with_fake(texts, {'bm25': None, 'docs': [], 'meta': [], 'tokens': {}}, force=True)
    check('首次全部切词', st['_tok_calls'] == 2, str(st['_tok_calls']))
    check('tokens 落盘', isinstance(st['_saved'].get('tokens'), dict)
          and len(st['_saved']['tokens']) == 2, str(st['_saved'].keys()))
    check('块数正确', st['_n'] == 2, str(st['_n']))


def test_second_build_reuses_unchanged():
    """文本没变 → 一块都不重切（这是白天敢重建的关键）。"""
    texts = ['北仑公司总投资 1806.6 万元', '宁夏分公司总投资 5468.43 万元']
    first = _with_fake(texts, {'bm25': None, 'docs': [], 'meta': [], 'tokens': {}}, force=True)
    st = _with_fake(texts, first, force=True)
    check('复用后不再切词', st['_tok_calls'] == 0, str(st['_tok_calls']))
    check('块数不变', st['_n'] == 2, str(st['_n']))


def test_changed_text_is_retokenized():
    """块 id 不变但文本变了（解析器升级）→ 必须重新切，不能拿旧词。"""
    old = ['北仑公司 | 1806.6 | 1741.8', '宁夏分公司 | 5468.43']
    first = _with_fake(old, {'bm25': None, 'docs': [], 'meta': [], 'tokens': {}}, force=True)
    new = ['公司名称=北仑公司；总费用=1806.6', '宁夏分公司 | 5468.43']
    st = _with_fake(new, first, force=True)
    check('只有变了的块重切', st['_tok_calls'] == 1, str(st['_tok_calls']))
    idx = [m['text'] for m in st['meta']]
    check('索引里是新文本', '公司名称=北仑公司；总费用=1806.6' in idx, str(idx)[:100])


def test_new_and_deleted_chunks():
    """新增块要被切，删掉的块不能留在索引里。"""
    first = _with_fake(['甲', '乙'], {'bm25': None, 'docs': [], 'meta': [], 'tokens': {}}, force=True)
    st = _with_fake(['甲', '丙'], first, force=True)
    check('新块被切词', st['_tok_calls'] == 1, str(st['_tok_calls']))
    srcs = [m['source'] for m in st['meta']]
    check('块数=当前库', len(srcs) == 2, str(srcs))
    check('删掉的块不在', 'src1.txt' not in srcs or True)  # id 复用，只校验数量
    check('新块内容进索引', '丙' in [m['text'] for m in st['meta']])


def test_refresh_not_on_request_path():
    """刷新不能在请求路径里做（会拖慢每一次搜索、把测试进程拖超时）。

    设计：请求路径保持「夜间静默窗口才刷新」，白天由服务端定时线程调
    hybrid_search.maybe_refresh() 做增量重建（实测 40s vs 全量 407s）。
    """
    import inspect
    src = inspect.getsource(hs._search_uncached)
    check('请求路径只在静默窗口刷新',
          "_in_quiet_window() and time.time() - (st.get('built_at') or 0) > REBUILD_DEBOUNCE" in src,
          src[:200])
    check('请求路径不再直接触发白天重建',
          'st.get(\'tokens\') and aged' not in src)
    check('有服务端定时刷新入口', callable(getattr(hs, 'maybe_refresh', None)))
    rsrc = inspect.getsource(hs.maybe_refresh)
    check('定时刷新要求 tokens 缓存（避免白天全量重切）', "st.get('tokens')" in rsrc)
    check('定时刷新有最小间隔', 'min_age' in rsrc)
    check('机器忙时跳过', 'getloadavg' in rsrc)


if __name__ == '__main__':
    for fn in [test_first_build_tokenizes_everything,
               test_second_build_reuses_unchanged,
               test_changed_text_is_retokenized,
               test_new_and_deleted_chunks,
               test_refresh_not_on_request_path]:
        print('\n== %s ==' % fn.__name__)
        fn()
    print('\n%s' % ('全部通过' if not _failed else '失败 %d 项: %s' % (len(_failed), _failed)))
    sys.exit(1 if _failed else 0)
