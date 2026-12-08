#!/usr/bin/env python3
"""tools/purge_worklib.py — 从「素材与成稿」库里彻底删掉污染条目。

场景：一份稿子被修订环节写坏（例如混进了过时标准号），又被当定稿收进
「素材与成稿/成稿/」，下一轮写作会把它当 Tier1「过往定稿」召回。留着它就
等于让系统一直引用坏数据，所以要从四处一起删干净：

  索引（data/worklib/index.json）· 落盘正文（sources/workdocs/素材与成稿/...）
  向量块（wiki_engine）      · 知识页（data/knowledge_pages/<id>.json）

用法：

    # 先看要删什么，不动手
    ./venv/bin/python tools/purge_worklib.py --grep 2239 --dry-run

    # 按 id 删（id 从 --grep 或列表里拿）
    ./venv/bin/python tools/purge_worklib.py --id o13a49962

    # 删一条包含指定字样的（逐条明确确认，不批量误删）
    ./venv/bin/python tools/purge_worklib.py --grep 2239 --apply

删完打一行汇总，便于贴进提交说明当证据。
"""
from __future__ import annotations

import argparse
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)
os.chdir(BASE)

import config                     # noqa: E402
import work_library as WL         # noqa: E402


def _hits(pattern: str) -> list[dict]:
    """按正则找条目。用正则而不是字面包含：`2239` 会命中正确的 `22239`，
    直接按字面删会误伤好稿：`2239` 也出现在正确写法 `22239` 里面，
    要写成 `(?<!\\d)2239(?!\\d)` 才只命中那个笔误。命中片段一起打出来，
    删前能看清为什么命中。"""
    try:
        rx = re.compile(pattern)
    except re.error as e:
        print('  正则写错了：%s（%s）' % (pattern, e))
        return []
    out = []
    for x in WL.docs(limit=10_000):
        path = os.path.join(config.WORKDOCS_DIR, str(x.get('source') or ''))
        body = ''
        try:
            with open(path, encoding='utf-8') as f:
                body = f.read()
        except OSError:
            pass
        m = rx.search(str(x.get('title') or '')) or rx.search(body)
        if m:
            out.append({**x, '_path': path,
                        '_hit': '%s…' % body[max(0, m.start() - 12):m.end() + 12].replace('\n', ' ')})
    return out


def _show(x: dict) -> None:
    print('  %-10s %-14s %5s 字  %s  [%s]'
          % (x.get('id'), x.get('kind'), x.get('chars'),
             x.get('source'), x.get('created')))
    print('       知识页 %s  向量块 %s' % (x.get('kpage'), x.get('chunks')))
    if x.get('_hit'):
        print('       命中：%s' % x['_hit'])


def main() -> int:
    ap = argparse.ArgumentParser(description='从「素材与成稿」库删除污染条目')
    ap.add_argument('--id', action='append', default=[], help='条目 id，可多次给')
    ap.add_argument('--grep', default='', help='按正则挑条目（例如 (?<!\\d)2239(?!\\d) 避开正确的 22239）')
    ap.add_argument('--dry-run', action='store_true', help='只看不删（默认行为）')
    ap.add_argument('--apply', action='store_true', help='真的删')
    a = ap.parse_args()

    targets: list[dict] = []
    for doc_id in a.id:
        rec = WL.get(doc_id)
        if rec:
            targets.append(rec)
        else:
            print('  跳过：库里没有 %s' % doc_id)
    if a.grep:
        targets.extend(_hits(a.grep))

    seen, uniq = set(), []
    for x in targets:
        if x.get('id') not in seen:
            seen.add(x.get('id'))
            uniq.append(x)

    if not uniq:
        print('没有匹配的条目，什么都没做。')
        return 0

    print('将删除 %d 条：' % len(uniq))
    for x in uniq:
        _show(x)

    if not a.apply:
        print('\n（--dry-run：只列清单。确认无误后加 --apply 真删）')
        return 0

    print('\n开始删除：')
    errs = 0
    for x in uniq:
        try:
            r = WL.forget(x['id'])
            print('  ok  %s  %s  清理了 %s%s'
                  % (r['id'], r.get('title'), '、'.join(r['removed']),
                     ('  错误：' + str({k: v for k, v in r.items() if k.startswith('error')}))
                     if any(k.startswith('error') for k in r) else ''))
        except Exception as e:                    # noqa: BLE001
            errs += 1
            print('  FAIL %s  %s' % (x['id'], e))

    left = [x['id'] for x in uniq if WL.get(x['id'])]
    print('\n结果：删 %d 条，失败 %d 条，索引里残留 %d 条'
          % (len(uniq) - errs, errs, len(left)))
    return 1 if (errs or left) else 0


if __name__ == '__main__':
    sys.exit(main())
