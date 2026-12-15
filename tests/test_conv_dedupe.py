#!/usr/bin/env python3
"""tests/test_conv_dedupe.py — 对话去重回归（B5）。

钉住：
  1. 同一消息两种 datetime（naive / aware）生成同一个 seq（审计 DATA-03 的根因）；
  2. 标题前缀、--- 分隔线、图片临时标记不造成重复；
  3. merge_days 按内容身份去重，老 seq 也能挡住；
  4. 去重迁移只删重复项，唯一消息一条不少，且能留备份。

跑法：./venv/bin/python tests/test_conv_dedupe.py
"""
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config  # noqa: E402
import rag_utils as ru  # noqa: E402
import conv_import_doubao as imp  # noqa: E402
import conv_dedupe as cd  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix='conv_dedupe_')
    old_conv, old_data = config.CONV_DIR, config.DATA_DIR
    try:
        config.CONV_DIR = os.path.join(tmp, 'conversations')
        config.DATA_DIR = os.path.join(tmp, 'data')
        os.makedirs(config.CONV_DIR, exist_ok=True)
        os.makedirs(config.DATA_DIR, exist_ok=True)

        naive = datetime.fromtimestamp(1797210530.310)
        aware = datetime.fromtimestamp(1797210530.310, tz=timezone.utc).astimezone()
        e1 = imp._entry('assistant', naive, '我先把方案文档下载下来读一遍，再动手改。')
        e2 = imp._entry('assistant', aware, '我先把方案文档下载下来读一遍，再动手改。')
        check('naive/aware 同 seq', e1['seq'] == e2['seq'], f"{e1['seq']} != {e2['seq']}")
        check('同一毫秒', e1['ts'] == e2['ts'], f"{e1['ts']} != {e2['ts']}")

        title = imp._entry('user', aware, '这是原话')
        titled = dict(title, text='【会话标题】\n这是原话')
        sep = dict(title, text='这是原话\n\n---\n\n<image_local_path>/tmp/x</image_local_path>')
        check('标题前缀不影响内容身份', imp.message_key(title) == imp.message_key(titled))
        check('分隔线/图片标记不影响内容身份', imp.message_key(title) == imp.message_key(sep))

        day = '2026-12-14'
        path = os.path.join(config.CONV_DIR, day + '.json')
        extra = {'session': 'xiaomi:69bb2cec', 'seq': 999, 'role': 'user',
                 'time': '09:00:00', 'ts': 1797210000000, 'text': '另一条唯一消息'}
        rows = [dict(e1, session='xiaomi:69bb2cec'), dict(e2, session='xiaomi:69bb2cec',
                                                         seq=123456789),
                dict(e1, session='xiaomi:69bb2cec', text='【标题】\n' + e1['text']), extra]
        ru.write_json(path, rows)
        report = cd.scan()
        check('扫描发现 2 条重复', report['removed'] == 2, report)
        check('唯一消息数 2', report['unique'] == 2, report)

        # 合并时旧 seq 不同也应挡住
        before = len(ru.read_json(path, []))
        added = imp.merge_days({day: [dict(e1, session='xiaomi:69bb2cec', seq=55)]})
        check('merge_days 按内容挡住旧 seq', added == 0, added)
        check('合并后文件不变', len(ru.read_json(path, [])) == before)

        r = cd.apply(verbose=False)
        after = ru.read_json(path, []) or []
        check('去重后剩 2 条', len(after) == 2, len(after))
        check('唯一消息未丢', any(m['text'] == '另一条唯一消息' for m in after), after)
        check('重复正文只留一条',
              sum(1 for m in after if imp.norm_text(m['text']) == imp.norm_text(e1['text'])) == 1)
        check('保留更完整的标题版本',
              any(m['text'].startswith('【标题】') for m in after), [m['text'][:20] for m in after])
        check('生成备份', bool(r.get('backup')) and os.path.isfile(r['backup']), r.get('backup'))
        check('备份含被删的 2 条', len((ru.read_json(r['backup'], {}) or {}).get('removed', [])) == 2)
    finally:
        config.CONV_DIR, config.DATA_DIR = old_conv, old_data
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
