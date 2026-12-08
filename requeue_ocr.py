#!/usr/bin/env python3
"""把因 PaddleOCR 缓存目录不可写而整批失败的扫描件，重新放回 OCR 队列。

背景：daemon 在 cron 环境下 HOME 指向 root 建的 /tmp/.cache，
paddle 半初始化失败（no attribute 'tensor'），801 份扫描件一次性全灭并
被写进 failed_docs.json（永久跳过）。缓存目录已在 ocr_engine.py 里钉死，
这里只负责把清单搬回队列。

用法：venv/bin/python requeue_ocr.py [--dry]
"""
import json, os, sys, time, shutil

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, 'data')
WORKDOCS = os.path.join(BASE, 'sources', 'workdocs')

FAILED = os.path.join(DATA, 'failed_docs.json')
QUEUE = os.path.join(DATA, 'ocr_queue.json')


def load(p, default):
    if not os.path.exists(p):
        return default
    with open(p, 'r', encoding='utf-8') as f:
        return json.load(f)


def save(p, obj):
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def main():
    dry = '--dry' in sys.argv
    failed = load(FAILED, {'version': 1, 'failed': {}})
    queue = load(QUEUE, {'version': 1, 'count': 0, 'items': {}})
    items = failed.get('failed', {})

    moved, missing = 0, 0
    for rel, rec in list(items.items()):
        err = str(rec.get('error', ''))
        if rec.get('stage') != 'ocr':
            continue
        # 只捞"环境问题"导致的失败，不动真正的脏文件
        if not ('paddle' in err or '/tmp/.cache' in err or 'Permission denied' in err):
            continue
        path = os.path.join(WORKDOCS, rel)
        if not os.path.exists(path):
            missing += 1
            continue
        if rel not in queue['items']:
            queue['items'][rel] = {
                'size': os.path.getsize(path),
                'pages': rec.get('pages', 0),
                'chars': 0,
                'added': time.strftime('%Y-%m-%dT%H:%M:%S'),
            }
        items.pop(rel)
        moved += 1

    queue['count'] = len(queue['items'])
    queue['updated'] = time.strftime('%Y-%m-%dT%H:%M:%S')
    failed['failed'] = items
    failed['count'] = len(items)
    failed['updated'] = time.strftime('%Y-%m-%dT%H:%M:%S')

    print(f'重新排队 {moved} 份，文件缺失 {missing} 份，'
          f'OCR 队列现有 {queue["count"]} 份，失败清单剩余 {failed["count"]} 条')
    if dry:
        print('（dry-run，未写盘）')
        return
    # 队列/失败清单可能正被入库进程写，先备份再原子替换
    for p in (FAILED, QUEUE):
        if os.path.exists(p):
            shutil.copy2(p, p + '.bak.requeue')
    save(QUEUE, queue)
    save(FAILED, failed)
    print('已写回 data/ocr_queue.json 与 data/failed_docs.json')


if __name__ == '__main__':
    main()
