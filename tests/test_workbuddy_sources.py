#!/usr/bin/env python3
"""S-620 WorkBuddy 本机版本/目录选择：默认发现、保存选择、空选择、环境覆盖。"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import wb_conv_export as wbx  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='kb-wb-sources-test-'))
    old_cands = wbx._wb_candidates
    old_file = wbx.SELECTION_FILE
    old_env = {k: os.environ.get(k) for k in ('WB_HOME', 'RAG_WB_HOME')}
    try:
        old_home = os.path.join(tmp, '.workbuddy')
        new_home = os.path.join(tmp, '.workbuddy-ai')
        for h in (old_home, new_home):
            os.makedirs(os.path.join(h, 'projects', 'x'), exist_ok=True)
            with open(os.path.join(h, 'projects', 'x', 's.jsonl'), 'w', encoding='utf-8') as f:
                f.write('{}\n')
        wbx._wb_candidates = lambda: [old_home, new_home]
        wbx.SELECTION_FILE = os.path.join(tmp, 'config', 'workbuddy_sources.json')
        os.environ.pop('WB_HOME', None)
        os.environ.pop('RAG_WB_HOME', None)

        info = wbx.workbuddy_candidates()
        check('自动发现两个本机版本', len(info['candidates']) == 2 and not info['selection_saved'], info)
        check('未保存时默认两个都选', set(info['selected']) == {old_home, new_home}, info)
        check('老的/新版名称能区分',
              any('老版' in c['name'] for c in info['candidates']) and
              any('AI 新版' in c['name'] for c in info['candidates']))

        wbx.save_workbuddy_selection([new_home])
        info2 = wbx.workbuddy_candidates()
        check('保存选择只选新版', info2['selection_saved'] and info2['selected'] == [new_home], info2)
        check('导出只读选中目录', wbx.wb_homes() == [new_home], wbx.wb_homes())

        wbx.save_workbuddy_selection([])
        check('允许一个都不选 = 不读任何本机目录', wbx.wb_homes() == [], wbx.wb_homes())
        check('空选择不会回退自动发现', wbx.workbuddy_candidates()['selected'] == [])

        os.environ['WB_HOME'] = old_home
        info3 = wbx.workbuddy_candidates()
        check('手动 WB_HOME 仍优先', wbx.wb_homes() == [old_home] and info3['env_override'], info3)
    finally:
        wbx._wb_candidates = old_cands
        wbx.SELECTION_FILE = old_file
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
