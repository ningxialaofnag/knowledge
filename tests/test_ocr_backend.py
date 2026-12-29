#!/usr/bin/env python3
"""tests/test_ocr_backend.py — 扫描件 OCR 引擎分派的回归（2026-12-29，S-731）。

钉住：
  1. macOS 默认 Vision；Linux aarch64/arm64 默认 RapidOCR（Paddle 3.x 在飞牛 ARM
     上实测加载/推理 SIGSEGV）；其余仍走 PaddleOCR；
  2. KB_OCR_BACKEND 显式覆盖生效；
  3. RapidOCR 适配器把 [[box, text, score], ...] 转成 PaddleOCR.predict 的
     [{'rec_texts': [...]}] 结构，空结果不炸。

跑法：./venv/bin/python tests/test_ocr_backend.py
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import ocr_engine  # noqa: E402
import plat  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    saved_mac, saved_linux = plat.IS_MAC, plat.IS_LINUX
    saved_override = os.environ.pop('KB_OCR_BACKEND', None)
    saved_machine = ocr_engine.platform.machine
    try:
        plat.IS_MAC, plat.IS_LINUX = True, False
        ocr_engine.platform.machine = lambda: 'arm64'
        check('macOS 走 Vision', ocr_engine.ocr_backend() == 'vision', ocr_engine.ocr_backend())

        plat.IS_MAC, plat.IS_LINUX = False, True
        for m in ('aarch64', 'arm64'):
            ocr_engine.platform.machine = lambda m=m: m
            check(f'Linux {m} 走 RapidOCR', ocr_engine.ocr_backend() == 'rapidocr', ocr_engine.ocr_backend())
        ocr_engine.platform.machine = lambda: 'x86_64'
        check('Linux x86_64 走 PaddleOCR', ocr_engine.ocr_backend() == 'paddle', ocr_engine.ocr_backend())

        os.environ['KB_OCR_BACKEND'] = 'rapidocr'
        check('KB_OCR_BACKEND 覆盖为 rapidocr', ocr_engine.ocr_backend() == 'rapidocr')
        os.environ['KB_OCR_BACKEND'] = 'paddle'
        ocr_engine.platform.machine = lambda: 'aarch64'
        check('KB_OCR_BACKEND 覆盖为 paddle', ocr_engine.ocr_backend() == 'paddle')
        os.environ.pop('KB_OCR_BACKEND', None)

        seen = {}

        def fake_engine(path):
            seen['path'] = path
            return [[[[0, 0], [1, 1]], '  第一行  ', 0.99], [[[0, 1], [1, 2]], '第二行', 0.9]], 0.2

        ad = ocr_engine._RapidOCRAdapter(fake_engine)
        out = ad.predict('/x/y.png')
        check('适配器返回 rec_texts', out == [{'rec_texts': ['第一行', '第二行']}], out)
        check('适配器把路径传给引擎', seen.get('path') == '/x/y.png')
        ad2 = ocr_engine._RapidOCRAdapter(lambda p: (None, 0.1))
        check('空结果返回空 rec_texts', ad2.predict('/x/y.png') == [{'rec_texts': []}])
    finally:
        plat.IS_MAC, plat.IS_LINUX = saved_mac, saved_linux
        ocr_engine.platform.machine = saved_machine
        if saved_override is not None:
            os.environ['KB_OCR_BACKEND'] = saved_override
        else:
            os.environ.pop('KB_OCR_BACKEND', None)

    if FAILS:
        print(f'\nFAILED: {FAILS}')
        return 1
    print('\nALL OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
