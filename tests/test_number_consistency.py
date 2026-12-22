#!/usr/bin/env python3
"""tests/test_number_consistency.py — B2b 数字口径回归。

钉住四件事：
  1. 「文档」在首页/文档管理/设置/私有库/健康接口都是同一份有效资料清单（inventory.total）；
  2. 向量索引来源另算 index_sources，不冒充文档数；星云总览的「来源」仍取 index_sources；
  3. 知识页覆盖率只用相对路径口径，所有接口同一个 5,517/5,547，不再按 basename 算成 5,960；
  4. 私有库的文档/页面/知识块只算本库来源，不再把对话/素材库的块算进来。

跑法：./venv/bin/python tests/test_number_consistency.py
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import app as app_mod  # noqa: E402
import insights  # noqa: E402
import nebula_data  # noqa: E402
import wiki_engine as wiki  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    c = app_mod.app.test_client()
    # 各入口的缓存 TTL 不同（inventory 30s / 库列表 60s / kpage 20s / eval 120s /
    # 星云图 3min）。实时库在后台入库时这些快照会读到不同时刻的数字；比较前
    # 先全部清掉缓存，让所有入口都按同一份当前数据计算。
    with insights._lock:
        insights._kpage_cache['ts'] = 0
        insights._eval_cache['data'] = None
    app_mod._LIB_CACHE['ts'] = 0.0
    nebula_data._cache.update({'ts': 0.0, 'data': None})
    inv = insights.inventory(force=True)
    stats = c.get('/api/stats').get_json() or {}
    docs = c.get('/api/docs?limit=1').get_json() or {}
    libs = c.get('/api/libraries').get_json() or {}
    priv = next((x for x in (libs.get('libraries') or []) if x.get('key') == 'private'), {})
    meta = c.get('/api/nebula/meta').get_json() or {}
    ev = c.get('/api/eval').get_json() or {}
    settings = c.get('/api/settings/status').get_json() or {}

    check('测试库有有效资料', inv.get('total', 0) > 0, str(inv.get('total')))
    same = {
        'inventory.total': inv.get('total'),
        'stats.docs': stats.get('docs'),
        'stats.workdocs': stats.get('workdocs'),
        'docs.workdocs_total': docs.get('workdocs_total'),
        'docs.workdocs': docs.get('workdocs'),
        'private.docs': priv.get('docs'),
        'private.files': priv.get('files'),
        'settings.inventory.total': (settings.get('inventory') or {}).get('total'),
        'eval.facts.docs': (ev.get('facts') or {}).get('docs'),
    }
    vals = set(same.values())
    check('「文档」所有入口同一数字', len(vals) == 1, str(same))

    idx = {
        'stats.index_sources': stats.get('index_sources'),
        'docs.index_sources': docs.get('index_sources'),
        'docs.total': docs.get('total'),
        'nebula.meta.docs': meta.get('docs'),
    }
    check('索引来源所有入口同一数字', len(set(idx.values())) == 1, str(idx))
    check('索引来源不冒充文档', (stats.get('index_sources') or 0) >= (stats.get('docs') or 0),
          f"{stats.get('index_sources')} < {stats.get('docs')}")

    cov = {
        'inventory.kpage_covered': inv.get('kpage_covered'),
        'stats.kpage_covered': stats.get('kpage_covered'),
        'docs.kpage_covered': docs.get('kpage_covered'),
        'private.detail.kpage_covered': (priv.get('detail') or {}).get('kpage_covered'),
        'settings.inventory.kpage_covered': (settings.get('inventory') or {}).get('kpage_covered'),
        'eval.facts.kpage_covered': (ev.get('facts') or {}).get('kpage_covered'),
    }
    check('知识页覆盖率六处一致', len(set(cov.values())) == 1, str(cov))
    total = {
        'inventory.kpage_total': inv.get('kpage_total'),
        'stats.kpages': stats.get('kpages'),
        'docs.kpage_total': docs.get('kpage_total'),
        'private.detail.kpage_total': (priv.get('detail') or {}).get('kpage_total'),
        'settings.inventory.kpage_total': (settings.get('inventory') or {}).get('kpage_total'),
    }
    check('知识页总数五处一致', len(set(total.values())) == 1, str(total))
    check('覆盖率不超过有效资料', (stats.get('kpage_covered') or 0) <= (stats.get('docs') or 0),
          f"{stats.get('kpage_covered')} > {stats.get('docs')}")

    check('私有库知识块不含对话/素材库',
          (priv.get('chunks') or 0) == wiki.chunk_count(exclude_prefixes=('对话/', '素材与成稿/')),
          f"{priv.get('chunks')} vs {wiki.chunk_count(exclude_prefixes=('对话/', '素材与成稿/'))}")
    check('私有库知识块不超过全库',
          (priv.get('chunks') or 0) <= (stats.get('chunks') or 0),
          f"{priv.get('chunks')} > {stats.get('chunks')}")
    check('私有库页面只算自己的知识页',
          (priv.get('pages') or 0) <= (stats.get('kpages') or 0),
          f"{priv.get('pages')} > {stats.get('kpages')}")
    labs = dict((x.get('key'), x.get('docs')) for x in (libs.get('libraries') or []))
    check('total_docs 字段与库求和一致',
          (libs.get('total_docs') or 0) == sum(int(x.get('docs') or 0)
                                               for x in (libs.get('libraries') or [])),
          f"{libs.get('total_docs')} vs {labs}")

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
