#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""补齐「磁盘上有、向量库里没有」的文档。

背景（2026-12-07）：
    tools/reingest_legacy_doc.py 旧版里先 wiki.delete_source() 再 wiki.ingest()，
    而 ingest 的编码器加载偶发 "Could not import module 'PreTrainedModel'"。
    结果旧数据被删、新数据没写进去，文档从检索里消失（进度条从 100% 掉到 97%）。
    修法是去掉那行多余的删除（ingest 内部本来就是原子覆盖写）。

本脚本只做「补」：对磁盘有、库里缺的来源执行 ingest，不删任何东西。
    缺 = insights.inventory() 里 status 为 pending / processing 的文档。

用法:
    ./venv/bin/python tools/recover_missing.py --dry-run        # 只列出要补什么
    ./venv/bin/python tools/recover_missing.py --limit 20       # 补 20 篇
    ./venv/bin/python tools/recover_missing.py                  # 全补
    --sleep 0.2                                                   # 每篇之间歇一下，别占满 CPU
"""
import os
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)
sys.path.insert(0, BASE)

# 直接跑 `python tools/xxx.py` 时，sys.path[0] 是 tools/ —— 而 tools/profile.py
# 会顶掉标准库的 profile，导致 torch 一加载 cProfile 就
# `AttributeError: module 'profile' has no attribute 'run'`，
# 再往上就报成 "Could not import module 'PreTrainedModel'"。
# 把脚本目录从 sys.path 摘掉，只留仓库根（tools 包仍可 `import tools.xxx`）。
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path
               if os.path.abspath(p or os.getcwd()) != _HERE]

import config
import doc_pipeline
import wiki_engine as wiki

MIN_TEXT = 80


def main():
    limit = 0
    dry = False
    sleep_s = 0.0
    include_failed = False
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == '--limit' and i + 1 < len(args):
            limit = int(args[i + 1])
        if a == '--sleep' and i + 1 < len(args):
            sleep_s = float(args[i + 1])
        if a in ('--dry-run', '--dry'):
            dry = True
        # 被 night_state 标成 failed 的来源，很多其实现在能解析（老解析器时代留下的），
        # 默认不动它们；要一起补就显式加这个开关。
        if a == '--include-failed':
            include_failed = True

    import insights
    inv = insights.inventory(force=True)
    want = ('pending', 'processing') + (('failed',) if include_failed else ())
    todo = [d for d in inv['docs'] if d['status'] in want]
    print('[recover] 待补: %d 篇（状态: %s）' % (len(todo), '/'.join(want)), flush=True)
    if not todo:
        return

    ok = fail = skip = 0
    for i, d in enumerate(todo, 1):
        if limit and i > limit:
            print('[recover] 达到本轮上限 %d' % limit, flush=True)
            break
        rel = d['path']
        path = os.path.join(config.WORKDOCS_DIR, rel)
        ext = os.path.splitext(rel)[1].lstrip('.').lower()
        if not os.path.isfile(path):
            skip += 1
            print('[%d/%d] - 文件不存在 %s' % (i, len(todo), rel[:60]), flush=True)
            continue
        try:
            text = doc_pipeline.convert_to_md(path, allow_ocr=False)
            if len((text or '').strip()) < MIN_TEXT:
                skip += 1
                print('[%d/%d] - 文本过短(%d) %s' % (i, len(todo), len((text or '').strip()),
                                                    os.path.basename(rel)[:50]), flush=True)
                continue
            if dry:
                print('[%d/%d] [dry] %d 字 | %s' % (i, len(todo), len(text.strip()),
                                                    rel[:70]), flush=True)
                ok += 1
                continue
            r = wiki.ingest(text, rel, ext, {'original': path,
                                             'filename': os.path.basename(path)})
            ok += 1
            print('[%d/%d] ✓ %d 块 %s' % (i, len(todo), r['chunks'],
                                          os.path.basename(rel)[:50]), flush=True)
        except Exception as e:                  # noqa: BLE001
            fail += 1
            print('[%d/%d] ✗ %s %s' % (i, len(todo), os.path.basename(rel)[:40],
                                       str(e)[:100]), flush=True)
        if sleep_s:
            time.sleep(sleep_s)

    print('[recover] 结束 成功%d 失败%d 跳过%d' % (ok, fail, skip), flush=True)


if __name__ == '__main__':
    main()
