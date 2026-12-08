#!/usr/bin/env python3
"""OCR 队列预计时间（tools/ocr_eta.py）的单元测试。

背景（台账 Q-52）：`doctor` 早先按「份/小时」外推，队列里 1 页发票 65 秒、
10 页扫描件 11 分钟，按份算会说 4.4 小时，按页算才是 8 小时量级 —— 估错了
用户就判断不了「今晚能不能跑完」。

跑法：./venv/bin/python tests/test_ocr_eta.py
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import ocr_eta

FAIL = []


def check(name, ok, detail=''):
    if ok:
        print('  ✓ ' + name)
    else:
        print('  ✗ ' + name + ('  ' + str(detail) if detail else ''))
        FAIL.append(name)


def state(pages, minutes, status='running'):
    return {'status': status,
            'started_at': (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec='seconds'),
            'ocr_pages': pages}


def main():
    print('[1] 单文件页数按上限截断')
    check('10 页上限下 30 页只算 10', ocr_eta.capped_pages({'pages': 30}, 10) == 10)
    check('5 页照实算', ocr_eta.capped_pages({'pages': 5}, 10) == 5)
    check('缺 pages 字段按 1 页', ocr_eta.capped_pages({}, 10) == 1)
    check('pages=0 也按 1 页（占位不值得为 0 排队）',
          ocr_eta.capped_pages({'pages': 0}, 10) == 1)
    check('上限为 0 表示不截断', ocr_eta.capped_pages({'pages': 30}, 0) == 30)

    print('[2] 剩余页数只算还没入库的')
    q = {'a.pdf': {'pages': 2}, 'b.pdf': {'pages': 10},
         'c.pdf': {'pages': 30}, 'd.pdf': {'pages': 1}}
    check('全部待办', ocr_eta.pending_pages(q, 10) == 2 + 10 + 10 + 1)
    check('已入库的不算', ocr_eta.pending_pages(q, 10, indexed=['b.pdf']) == 2 + 10 + 1)

    print('[3] 速率：页/分钟，刚起步不外推')
    est = ocr_eta.estimate([state(60, 10)], {'a.pdf': {'pages': 60}}, 0)  # 0=不截页
    check('60 页 / 10 分钟 = 6 页/分', abs(est['rate_pages_per_min'] - 6) < 0.6,
          est['rate_pages_per_min'])
    check('剩 60 页 → 约 0.17 小时', abs((est['eta_hours'] or 0) - 60 / 6 / 60) < 0.02,
          est['eta_hours'])
    check('模式是按页外推', est['mode'] == 'pages')

    est = ocr_eta.estimate([state(2, 1)], {'a.pdf': {'pages': 60}}, 10)
    check('刚起 1 分钟不报预计', est['eta_hours'] is None and est['mode'] == 'starting',
          est)

    print('[4] 多分片速率相加（并行，不是取最大）')
    est = ocr_eta.estimate([state(60, 10), state(30, 10)], {'a.pdf': {'pages': 180}}, 10)
    check('6 + 3 = 9 页/分', abs(est['rate_pages_per_min'] - 9) < 0.6,
          est['rate_pages_per_min'])
    check('两分片都算在跑', est['shards_running'] == 2)

    print('[5] 边界：空队列 / 没在跑 / 状态不完整')
    est = ocr_eta.estimate([state(60, 10)], {}, 10)
    check('队列空 → empty', est['mode'] == 'empty' and ocr_eta.describe(est) == '已清空')
    est = ocr_eta.estimate([state(0, 10, status='done')], {'a.pdf': {'pages': 5}}, 10)
    check('没在跑 → idle 且说「等守护接手」', est['mode'] == 'idle'
          and '守护接手' in ocr_eta.describe(est))
    est = ocr_eta.estimate([{'started_at': '坏时间', 'status': 'running', 'ocr_pages': 5}],
                           {'a.pdf': {'pages': 5}}, 10)
    check('时间字段坏掉不炸', est['mode'] == 'starting' and est['rate_pages_per_min'] == 0)
    est = ocr_eta.estimate([None, {}], {'a.pdf': {'pages': 5}}, 10)
    check('状态列表有脏数据不炸', est['pending_pages'] == 5)

    print('[6] 人话输出里带页数、份数和分片数')
    est = ocr_eta.estimate([state(600, 10)],
                           {'a.pdf': {'pages': 600}, 'b.pdf': {'pages': 600}}, 0)
    txt = ocr_eta.describe(est)
    check('写了「页/分」', '页/分' in txt, txt)
    check('写了剩余页数', '1200 页' in txt, txt)
    check('写了分片数', '1 分片' in txt, txt)
    check('超过一天用「天」', '天' in ocr_eta.describe(
        ocr_eta.estimate([state(60, 10)], {'a.pdf': {'pages': 60000}}, 0)), txt)

    print()
    if FAIL:
        print('失败 %d 项: %s' % (len(FAIL), ', '.join(FAIL)))
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
