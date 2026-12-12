#!/usr/bin/env python3
"""2026-12-12 审计修掉的四处回归点。

1) `bulk_ingest.release_paddle()` 不能弹 sys.modules —— 弹完再 get_ocr() 必炸
   `No module named 'paddle.base.libpaddle.pir'`，等于「释放内存」把本进程之后的
   OCR 全判死（扫描件返回空串 → 知识页「内容不足」）。
2) `ocr_engine._ocr_budget()` 按页给 OCR 超时：固定 180 秒对 30~40 页扫描件必然不够。
3) `night_worker.PAGE_RETRY_S` 存在：知识页搁置必须能到期复查，不能永久判死。
4) `doc_pipeline` 不再把「markitdown 失败」当 INFO 刷屏（.doc 随后由 catdoc 解析成功）。

跑法：./venv/bin/python tests/test_audit_1212.py
"""
from __future__ import annotations

import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    print('\n== [1] release_paddle 只丢实例，不弹 sys.modules ==')
    import bulk_ingest as bi

    fake = [types.ModuleType('paddle'),
            types.ModuleType('paddle.base'),
            types.ModuleType('paddleocr'),
            types.ModuleType('paddlex')]
    for m in fake:
        sys.modules[m.__name__] = m
    released = {'n': 0}

    def fake_release():
        released['n'] += 1

    import ocr_engine
    saved = ocr_engine.release_ocr
    ocr_engine.release_ocr = fake_release
    try:
        bi.release_paddle()
    finally:
        ocr_engine.release_ocr = saved
    present = [m.__name__ in sys.modules for m in fake]
    for m in fake:
        sys.modules.pop(m.__name__, None)
    check('调了 ocr_engine.release_ocr()', released['n'] == 1, released)
    check('没有弹掉 paddle 模块', all(present), present)
    # 真正的断言在源码里：release_paddle 不得再调 reset_paddle()
    src = open(os.path.join(ROOT, 'bulk_ingest.py'), encoding='utf-8').read()
    seg = src[src.find('def release_paddle'):]
    seg = seg[:seg.find('\ndef ', 10)]
    check('release_paddle 里没有 reset_paddle()', 'reset_paddle()' not in seg, seg[:120])

    print('\n== [2] OCR 超时按页放宽 ==')
    saved_env = {k: os.environ.get(k) for k in
                 ('RAG_OCR_TIMEOUT', 'RAG_OCR_PER_PAGE', 'RAG_OCR_TIMEOUT_MAX')}
    try:
        for k in saved_env:
            os.environ.pop(k, None)
        check('40 页 > 180 秒（原固定值）', ocr_engine._ocr_budget(40) > 180,
              ocr_engine._ocr_budget(40))
        check('30 页扫描件能跑满（>= 900 秒）', ocr_engine._ocr_budget(30) >= 900,
              ocr_engine._ocr_budget(30))
        check('5 页仍是 180 秒起步', ocr_engine._ocr_budget(5) == 180,
              ocr_engine._ocr_budget(5))
        check('有 1200 秒上限', ocr_engine._ocr_budget(5000) <= 1200,
              ocr_engine._ocr_budget(5000))
        os.environ['RAG_OCR_TIMEOUT'] = '0'
        check('RAG_OCR_TIMEOUT=0 表示不限时', ocr_engine._ocr_budget(40) == 0)
        os.environ.pop('RAG_OCR_TIMEOUT')
    finally:
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    print('\n== [3] 知识页搁置会到期复查 ==')
    import night_worker
    check('PAGE_RETRY_S 已定义且 > 0', getattr(night_worker, 'PAGE_RETRY_S', 0) > 0,
          getattr(night_worker, 'PAGE_RETRY_S', None))
    check('默认一周（604800 秒）', getattr(night_worker, 'PAGE_RETRY_S', 0) == 7 * 86400,
          getattr(night_worker, 'PAGE_RETRY_S', None))
    src = open(os.path.join(ROOT, 'night_worker.py'), encoding='utf-8').read()
    check('搁置判断带时间戳（page_fail_at）', 'page_fail_at' in src)
    check('补成功的会清掉搁置记录', '_failed_now' in src)

    print('\n== [4] .doc 解析日志不再刷屏 ==')
    dsrc = open(os.path.join(ROOT, 'doc_pipeline.py'), encoding='utf-8').read()
    check('不再把 markitdown 异常当 INFO 记', "ru.log.info('markitdown 失败" not in dsrc)
    check('只在真没正文时记一条「解析不出正文」', '解析不出正文' in dsrc)
    import doc_pipeline
    check('convert_to_md 仍可调用', callable(doc_pipeline.convert_to_md))

    print('\n== [5] 白天不跑 OCR 的「内容不足」不能记成搁置 ==')
    import graph_tools as gt
    import knot
    calls = []

    def fake_gen_page(p):
        raise ValueError('内容不足')

    saved_gp = knot.gen_page
    knot.gen_page = fake_gen_page
    try:
        made, failed, stopped = gt.ensure_pages(['/tmp/scan.pdf'], allow_ocr=False,
                                                on_fail=lambda p: calls.append(p))
    finally:
        knot.gen_page = saved_gp
    check('没记成失败', (made, failed) == (0, 0), (made, failed))
    check('没回调 on_fail（不累加搁置次数）', calls == [], calls)

    print()
    if FAILS:
        print('FAILED %d: %s' % (len(FAILS), FAILS))
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
