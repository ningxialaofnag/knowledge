#!/usr/bin/env python3
"""tests/test_libraries.py — 知识库列表 / 库内页面 / 文档下架 的回归测试。

背景（用户口径）：
  文档管理 = 知识库文档的「添加和删除」；
  Wiki知识 = 知识库的「列表」，额外知识库（外部采集）也在这张列表里，
  进去以后可以读该库的页面，并能触发 LLM 实时更新 / 重建关联。

这一组钉住四件事：
  1. /api/libraries 一定返回四套库（私有 / 对话 / 行业标准 / 学术文献），
     每套都带规模、页面数、可读落点，字段类型不许乱（前端直接 nfmt 渲染）。
  2. 外部库条目能按 id 取回正文（/api/library/ext_doc），参数非法时明确报错。
  3. 下架接口 /api/docs/delete 只接受相对路径：空请求、绝对路径、路径穿越
     一律 400/记失败，且不会误删别的文件。
  4. 刷新接口 /api/libraries/refresh 对未知库/未知方式/不支持的库直接拒绝，
     不偷偷起子进程。

跑法：./venv/bin/python tests/test_libraries.py
"""
from __future__ import annotations

import os
import sys
from unittest.mock import patch

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import app as app_mod  # noqa: E402
import config  # noqa: E402
import docroots  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    c = app_mod.app.test_client()

    # ── 1. 知识库列表 ────────────────────────────────────────────────
    r = c.get('/api/libraries')
    check('GET /api/libraries 200', r.status_code == 200, str(r.status_code))
    d = r.get_json() or {}
    libs = d.get('libraries') or []
    keys = [x.get('key') for x in libs]
    # 12-11 新增「素材与成稿」库（资料提供区的材料 + 据此写出的成稿），排在私有库之后
    check('七套库齐全（私有/素材成稿/对话/标准/文献/法规/规范）',
          keys == ['private', 'work', 'conv', 'std', 'lit', 'law', 'spec'], str(keys))
    need = ('key', 'name', 'kind', 'badge', 'desc', 'docs', 'chunks', 'pages',
            'detail', 'enabled', 'enter', 'refresh_hint')
    missing = [(x.get('key'), f) for x in libs for f in need if f not in x]
    check('每套库字段齐全', not missing, str(missing[:3]))
    numeric = all(isinstance(x.get('docs'), int) and isinstance(x.get('pages'), int)
                  and isinstance(x.get('chunks'), int) for x in libs)
    check('规模字段都是整数', numeric, str([(x['key'], type(x['docs']).__name__) for x in libs]))
    kinds = {x['key']: x['kind'] for x in libs}
    check('外部库标成 external', kinds.get('std') == 'external' and kinds.get('lit') == 'external',
          str(kinds))
    check('汇总字段存在', isinstance(d.get('total_pages'), int) and isinstance(d.get('total_docs'), int),
          str({k: d.get(k) for k in ('total_docs', 'total_pages')}))
    # 私有库页面目录只保留属于私有资料的页面；不带 scope 的老调用保持原样。
    fake_pages = [
        {'id': 'doc-a', 'title': 'A', 'source': 'docs/a.docx', 'category': '项目'},
        {'id': 'conv-b', 'title': 'B', 'source': '对话/xiaomi/2026-12-18.md', 'category': '项目'},
    ]
    with patch.object(app_mod.insights, 'load_kpages', return_value=fake_pages), \
            patch.object(app_mod.insights, 'inventory',
                         return_value={'docs': [{'path': 'docs/a.docx'}]}), \
            patch.object(app_mod.insights, 'kpage_summary',
                         return_value={'categories': [], 'total': 2}):
        pd = (c.get('/api/kpages?scope=private').get_json() or {})
        pd_all = (c.get('/api/kpages').get_json() or {})
    check('私有库页面目录只保留私有资料',
          pd.get('all_total') == 1 and [p['id'] for p in (pd.get('pages') or [])] == ['doc-a'],
          str(pd)[:160])
    check('不带 scope 的知识页接口保持原样',
          pd_all.get('all_total') == 2 and len(pd_all.get('pages') or []) == 2,
          str(pd_all)[:160])
    ext = next(x for x in libs if x['key'] == 'std')
    check('外部库带启用状态', 'enabled' in ext and isinstance(ext['enabled'], bool), str(ext.get('enabled')))
    check('外部库不支持重建关联入口', 'can_edit' in ext, str(ext.get('can_edit')))

    # 缓存：第二次必须快，且内容一致
    import time as _t
    t0 = _t.time()
    d2 = (c.get('/api/libraries').get_json() or {})
    cost = _t.time() - t0
    check('列表走缓存(<1.5s)', cost < 1.5, f'{cost:.2f}s')
    check('缓存内容一致', [x['key'] for x in d2.get('libraries') or []] == keys)

    # ── 2. 外部库正文 ────────────────────────────────────────────────
    r = c.get('/api/library/ext_doc?cat=std')
    check('缺 id 报 400', r.status_code == 400, str(r.status_code))
    r = c.get('/api/library/ext_doc?cat=xxx&id=abc')
    check('未知分类报 400', r.status_code == 400, str(r.status_code))
    r = c.get('/api/library/ext_doc?cat=std&id=__no_such_doc__')
    check('不存在的条目 404/404语义', r.status_code in (404, 200) and (r.get_json() or {}).get('ok') is False,
          str(r.status_code))
    r = c.get('/api/extlib/docs?cat=std&limit=1')
    docs = ((r.get_json() or {}).get('docs') or []) if r.status_code == 200 else []
    if docs:
        did = docs[0]['id']
        r2 = c.get(f'/api/library/ext_doc?cat=std&id={did}')
        dd = r2.get_json() or {}
        check('能取回外部条目正文', r2.status_code == 200 and dd.get('ok') and 'text' in dd,
              str(r2.status_code))
        doc = dd.get('doc') or {}
        check('正文带题目与出处', bool(doc.get('title') is not None) and 'chunks' in doc, str(list(doc)[:4]))
    else:
        print('  skip 外部库暂无条目，跳过正文用例')

    # ── 3. 文档下架：参数校验 ────────────────────────────────────────
    r = c.post('/api/docs/delete', json={})
    check('空请求 400', r.status_code == 400, str(r.status_code))
    r = c.post('/api/docs/delete', json={'paths': ['/etc/passwd']})
    body = r.get_json() or {}
    check('绝对路径被拒', body.get('deleted') == 0 and body.get('failed'),
          str(body)[:120])
    r = c.post('/api/docs/delete', json={'paths': ['../../etc/passwd']})
    body = r.get_json() or {}
    check('路径穿越被拒', body.get('deleted') == 0 and body.get('failed'), str(body)[:120])
    # 合法路径但不存在：允许（幂等下架），不能报 500
    r = c.post('/api/docs/delete', json={'paths': ['__nonexistent__/x.docx']})
    check('不存在路径幂等通过', r.status_code == 200 and (r.get_json() or {}).get('ok') is True,
          str(r.status_code))

    # ── 4. 刷新入口：只允许已知库与已知方式 ──────────────────────────
    r = c.post('/api/libraries/refresh', json={'key': 'nope', 'mode': 'update'})
    check('未知库 400', r.status_code == 400, str(r.status_code))
    r = c.post('/api/libraries/refresh', json={'key': 'private', 'mode': 'boom'})
    check('未知方式 400', r.status_code == 400, str(r.status_code))
    r = c.post('/api/libraries/refresh', json={'key': 'std', 'mode': 'links'})
    check('外部库不支持重建关联', r.status_code == 400, str(r.status_code))

    # ── 5. 下架名单：删了不会在下一轮被灌回来 ────────────────────────
    import tempfile as _tf
    import unlisted as unl
    # 下架名单写到临时文件，绝不污染正式 data/unlisted.json
    _unl_dir = _tf.mkdtemp(prefix='unl-')
    _unl_old = unl.UNLISTED_FILE
    unl.UNLISTED_FILE = os.path.join(_unl_dir, 'unlisted.json')
    unl._cache.update({'ts': 0.0, 'data': None, 'mtime': 0.0})
    r = c.post('/api/docs/delete', json={'paths': ['__probe__/gone.docx']})
    check('删除成功', (r.get_json() or {}).get('deleted') == 1, str(r.get_json())[:100])
    check('自动进下架名单', unl.is_unlisted('__probe__/gone.docx'), str(unl.load()))
    rows = (c.get('/api/docs/unlisted').get_json() or {}).get('rows') or []
    check('下架清单能查回', any(x['source'] == '__probe__/gone.docx' for x in rows), str(rows)[:120])
    r = c.post('/api/docs/restore', json={'paths': ['__probe__/gone.docx']})
    check('恢复后出名单', (r.get_json() or {}).get('ok') and not unl.is_unlisted('__probe__/gone.docx'))
    r = c.post('/api/docs/restore', json={})
    check('恢复空请求 400', r.status_code == 400, str(r.status_code))

    # 入库扫描真的会跳过名单里的文件（否则「删了又回来」）
    import tempfile
    import bulk_ingest as bi
    tmp = tempfile.mkdtemp(prefix='unl-scan-')
    try:
        open(os.path.join(tmp, 'keep.docx'), 'w').write('x')
        open(os.path.join(tmp, 'gone.docx'), 'w').write('x')
        unl.add(['gone.docx'], by='test')
        # 扫描的根目录现在由 docroots 统一解析（它读 config.WORKDOCS_DIR），
        # 只改模块里的 bi.WORKDOCS 已经不管用了 —— 两处都改，跑完再还原。
        old = bi.WORKDOCS
        old_cfg = config.WORKDOCS_DIR
        bi.WORKDOCS = tmp
        config.WORKDOCS_DIR = tmp
        docroots.reset()
        try:
            files = [os.path.basename(p) for p, _e, _s in bi.BulkIngest.scan_files(object())]
        finally:
            bi.WORKDOCS = old
            config.WORKDOCS_DIR = old_cfg
            docroots.reset()
        check('扫描跳过已下架文件', files == ['keep.docx'], str(files))
        check('扫描保留其它文件', 'keep.docx' in files, str(files))
    finally:
        unl.remove(['gone.docx'])
        import shutil as _sh
        _sh.rmtree(tmp, ignore_errors=True)
        unl.UNLISTED_FILE = _unl_old
        unl._cache.update({'ts': 0.0, 'data': None, 'mtime': 0.0})
        _sh.rmtree(_unl_dir, ignore_errors=True)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
