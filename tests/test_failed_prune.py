#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""失败名单自愈的回归测试（S-24）。

2026-12-10 实测问题：night_state.failed 有 266 条，其中 262 份早已在向量库里、
2 份文件已被删除，真正失败的只有 2 份 —— 名单只增不减，首页「失败」数字虚高，
每天的补跑还得把这几百条死记录排一遍。

判定口径（本测试盯的四条）：
  1. 文件不存在            -> 从名单里摘掉
  2. 文件在、且已入库      -> 摘掉（成功了就别再挂失败）
  3. 文件在、没入库        -> 保留（这才是真失败，要重试）
  4. workdocs/ 前缀的写法  -> 同样认得出「已入库」
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import config
import night_worker as nw

fails = []


def check(name, cond, detail=''):
    if cond:
        print('  ok   %s' % name)
    else:
        print('  FAIL %s  %s' % (name, detail))
        fails.append(name)


def main():
    with tempfile.TemporaryDirectory() as td:
        def mk(rel):
            p = os.path.join(td, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, 'wb').write(b'x')
            return p

        gone = os.path.join(td, 'gone.docx')
        done = mk('已入库.docx')
        bad = mk('真失败.docx')
        archived = mk('对话/xiaomi/附件/附件.pdf')

        ingested = {
            os.path.relpath(done, config.WORKDOCS_DIR),
            'workdocs/' + os.path.relpath(done, config.WORKDOCS_DIR),
            os.path.relpath(archived, config.WORKDOCS_DIR),
        }
        kept, dropped = nw.prune_failed_set([gone, done, bad, archived], ingested)

        print('kept=%s' % [os.path.basename(p) for p in kept])
        print('dropped=%s' % [os.path.basename(p) for p in dropped])
        check('文件消失 -> 摘掉', gone in dropped)
        check('已入库 -> 摘掉', done in dropped)
        check('归档附件已入库 -> 摘掉', archived in dropped)
        check('真失败 -> 保留', bad in kept)
        check('保留数量正确', len(kept) == 1, kept)
        check('一个都没重复处理', len(kept) + len(dropped) == 4)

        # B-05：已向量入库但未编译成功（不在 compiled）的失败记录必须保留 attempts。
        k4, d4 = nw.prune_failed_set([done, bad], ingested, compiled=set())
        check('已入库但未编译 -> 保留', done in k4 and bad in k4, (k4, d4))
        k5, d5 = nw.prune_failed_set([done, bad], ingested, compiled={done})
        check('已编译 -> 摘掉', done in d5 and bad in k5, (k5, d5))

        # 名单为空时不该炸
        k2, d2 = nw.prune_failed_set([], ingested)
        check('空名单', k2 == [] and d2 == [])

        # 相对路径写法也要认（老状态文件里有相对路径）
        k3, d3 = nw.prune_failed_set([os.path.relpath(done, config.WORKDOCS_DIR)], ingested)
        check('相对路径已入库 -> 摘掉', d3 == [os.path.relpath(done, config.WORKDOCS_DIR)])

        # 2026-12-23：正文过短试满次数后转入 short_skipped，不再算死信。
        short = mk('正文过短.docx')
        short_wait = mk('还差一次.docx')
        other = mk('其他失败.docx')
        st = {
            'failed': [short, short_wait, other],
            'failed_attempts': {short: nw.MAX_ATTEMPTS, short_wait: 1, other: nw.MAX_ATTEMPTS},
            'failed_sha': {short: 'sha-short', short_wait: 'sha-wait', other: 'sha-other'},
            'fail_reason': {short: 'short', short_wait: 'short', other: 'json'},
            'short_skipped': {},
        }
        moved = nw.migrate_short_dead(st)
        check('short 死信 -> 永久跳过', moved == [short], moved)
        check('跳过记录带内容指纹', st['short_skipped'].get(short) == 'sha-short', st['short_skipped'])
        check('short 未满次数 -> 保留', short_wait in st['failed_attempts'])
        check('非 short 死信 -> 不算短文档跳过', other in st['failed_attempts'])
        check('short 已从失败名单移出', short not in st['failed'])

    print('FAIL: %d' % len(fails))
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
