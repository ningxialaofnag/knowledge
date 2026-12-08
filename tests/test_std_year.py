#!/usr/bin/env python3
"""标准年代号的合理性校验（writing_v2.audit._std_year）。

背景（2026-12-08 12:33）：审稿给出「改用现行有效版本 GB/T22239—2239」——2239 是上一轮
建议里的笔误，被当成成稿入库、这轮又当素材召回，于是把笔误当现行标准推荐给用户。
年代号超出常识范围的一律不认，宁可不去比版本。

跑法：./venv/bin/python tests/test_std_year.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from writing_v2.audit import _std_year, _std_base, _check_unverifiable_std  # noqa: E402

_failed = []


def check(name, cond, extra=''):
    print(('  ok  ' if cond else '  FAIL') + f'  {name}' + (f'  {extra}' if extra and not cond else ''))
    if not cond:
        _failed.append(name)


check('正常年代号保留', _std_year('GB/T22239—2019') == '2019', _std_year('GB/T22239—2019'))
check('2239 当作没有年代号', _std_year('GB/T22239—2239') == '', _std_year('GB/T22239—2239'))
check('9999 当作没有年代号', _std_year('GB/T9999-9999') == '')
check('老标准仍认', _std_year('GB 50168-1992') == '1992')
check('去掉年代号取主干', _std_base('GB/T 22239—2019') == 'GB/T22239', _std_base('GB/T 22239—2019'))

MATS = [{'lib': '内部私有库', 'title': '安全要求', 'source': 'x.md', 'anchor': '#1',
         'std_no': 'GB/T22239—2019',
         'text': 'GB/T 22239—2019 信息安全技术 网络安全等级保护基本要求。'}]
rows = _check_unverifiable_std('按 GB/T22239—2239 执行，详见附件。', MATS)
check('不会拿 2239 去比版本', all('2239' not in str(r.get('修改建议') or '') for r in rows),
      str(rows))

print()
if _failed:
    print('FAIL: %d 项  %s' % (len(_failed), '、'.join(_failed)))
    sys.exit(1)
print('OK: 全部通过')
