#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清理「必然入不了库」的废文件：0 字节空文件 + 已消失的失败记录。

背景（Issue S-23）：入库队列里有 10 条永久失败，其中 8 条备注「空文件(0字节)」。
这些文件既解析不出内容，也不该继续占着失败名单——留着只会让每次跑批都白跳一遍。

口径（用户定：废文件直接删，不进 attic、不保留）：
  * sources/ 下 0 字节的普通文件 -> 物理删除；删除清单写 data/cleanup_empty.log 留痕
  * data/failed_docs.json 里指向「磁盘上已不存在」的记录 -> 移除（否则永久跳过名单只增不减）
  * 有内容但解析失败的文件 -> **不动**（那是真数据，属于重试范畴，不是垃圾）

用法:
    venv/bin/python tools/cleanup_empty_docs.py            # 预演，只打印
    venv/bin/python tools/cleanup_empty_docs.py --apply    # 真删
    venv/bin/python tools/cleanup_empty_docs.py --apply --json
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = os.path.join(ROOT, 'sources')
FAILED = os.path.join(ROOT, 'data', 'failed_docs.json')
LOG = os.path.join(ROOT, 'data', 'cleanup_empty.log')


def scan_zero_files():
    """返回 sources/ 下所有 0 字节普通文件的绝对路径（跳过隐藏与临时文件）。"""
    out = []
    for dirpath, dirnames, filenames in os.walk(SOURCES):
        dirnames[:] = [d for d in dirnames if not d.startswith('.')]
        for fn in filenames:
            if fn.startswith('.'):
                continue
            p = os.path.join(dirpath, fn)
            try:
                if os.path.isfile(p) and not os.path.islink(p) and os.path.getsize(p) == 0:
                    out.append(p)
            except OSError:
                continue
    return sorted(out)


def _db_sources():
    """向量库里已有的来源集合（相对 sources/workdocs 的路径）；取不到就返回空集。"""
    try:
        sys.path.insert(0, ROOT)
        import wiki_engine
        return {str(s).lstrip('./') for s in wiki_engine.all_sources()}
    except Exception:
        return set()


def prune_failed(dry_run=True):
    """移除 failed_docs.json 里的死记录。

    只保留「文件还在、而且确实还没入库」的记录；其余全清：
      * 原路径已不存在（文件被删/被重整到别的目录）-> 死记录
      * 文件还在，但同名来源已在向量库 -> 早就进去了，留着只会永久跳过
    """
    if not os.path.exists(FAILED):
        return {'removed': [], 'kept': 0}
    with open(FAILED, encoding='utf-8') as f:
        data = json.load(f)
    failed = data.get('failed') or {}
    db = _db_sources()
    removed, kept = [], {}
    for key, meta in failed.items():
        plain = os.path.normpath(key)
        exists = any(os.path.exists(os.path.join(SOURCES, root, plain))
                     for root in ('workdocs', 'inbox', ''))
        ingested = plain in db or ('workdocs/' + plain) in db
        if exists and not ingested:
            kept[key] = meta
        else:
            removed.append(key)
    if not dry_run and removed:
        data['failed'] = kept
        data['count'] = len(kept)
        data['updated'] = time.strftime('%Y-%m-%dT%H:%M:%S')
        tmp = FAILED + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, FAILED)
    return {'removed': removed, 'kept': len(kept)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='真的删除（默认只预演）')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()
    dry = not args.apply

    zeros = scan_zero_files()
    deleted, failed_del = [], 0
    stamp = time.strftime('%Y-%m-%d %H:%M:%S')
    lines = []
    for p in zeros:
        rel = os.path.relpath(p, ROOT)
        # 双保险：必须是 sources/ 下、必须仍是 0 字节
        real = os.path.realpath(p)
        if not real.startswith(os.path.realpath(SOURCES) + os.sep):
            lines.append('SKIP 越界 %s' % rel)
            continue
        if os.path.getsize(real) != 0:
            lines.append('SKIP 已非空 %s' % rel)
            continue
        if dry:
            deleted.append(rel)
            continue
        try:
            os.remove(real)
            deleted.append(rel)
            failed_del += 1
        except OSError as e:
            lines.append('FAIL 删除 %s: %s' % (rel, e))

    pr = prune_failed(dry_run=dry)

    if not dry and deleted:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, 'a', encoding='utf-8') as f:
            for rel in deleted:
                f.write('%s\tDEL_EMPTY\t%s\n' % (stamp, rel))
            for k in pr['removed']:
                f.write('%s\tDEL_FAILED_REC\t%s\n' % (stamp, k))

    report = {'dry_run': dry, 'zero_files': len(zeros), 'deleted': deleted,
              'failed_records_removed': pr['removed'], 'failed_records_kept': pr['kept'],
              'notes': lines}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print('模式: %s' % ('预演（不删）' if dry else '执行删除'))
        print('0 字节文件: %d 个' % len(zeros))
        for rel in deleted:
            print('   删 %s' % rel)
        print('失败记录: 移除 %d 条, 保留 %d 条' % (len(pr['removed']), pr['kept']))
        for k in pr['removed']:
            print('   清记录 %s' % k)
        for n in lines:
            print('   %s' % n)
    return 0


if __name__ == '__main__':
    sys.exit(main())
