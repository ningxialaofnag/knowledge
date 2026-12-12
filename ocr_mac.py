#!/usr/bin/env python3
"""ocr_mac.py — macOS 上的 OCR：用系统自带的 Vision 框架，不装 paddle。

为什么换引擎
------------
NAS 版用 paddleocr。paddlepaddle 官方**没有** macOS arm64 的轮子，源码编译要
一整套 C++ 工具链与大量补丁，装到用户机器上的成功率接近于零；就算装上，
一份 1.1GB 的模型常驻内存也不适合桌面应用。

macOS 自带的 Vision 框架正好解决这事：
- 系统组件，离线，不占额外磁盘（不用下载模型）；
- 中文识别质量对扫描件/截图足够（VNRecognizeTextRequest 支持 zh-Hans）；
- 走 Apple 的硬件加速，比 CPU 版 paddle 快。

这里是「能力层」，只提供 ocr_image(path) -> str，和 ocr_engine.ocr_image 同签名，
所以上层（ocr_pdf / ocr_docx / bulk_ingest）一行都不用改。

坐标系：Vision 的 boundingBox 是归一化的，原点在**左下角**；同行按 y 从上到下、
行内按 x 从左到右排序，才能还原阅读顺序。不同引擎返回顺序不一致是常见坑，
这里显式排序，不依赖框架的默认顺序。
"""
from __future__ import annotations

import os

import rag_utils as ru

# Vision 的识别语种：简体中文优先，英文兜底（纯英文文件也能认）。
_LANGS = ['zh-Hans', 'zh-Hant', 'en-US']
_MIN_CONF = 0.0        # 先都收，后续按需过滤低置信（实测 0.3 以下基本是噪声）


def _cgimage(path):
    """把图片文件读成 CGImage。用 CGImageSource 而不是 NSImage：
    前者不做屏幕色彩/DPI 重采样，扫描件的原始像素直接进识别，字更清楚。"""
    import Quartz
    from Foundation import NSURL
    url = NSURL.fileURLWithPath_(os.path.abspath(path))
    src = Quartz.CGImageSourceCreateWithURL(url, None)
    if src is None:
        raise ValueError(f'不是可识别的图片: {path}')
    img = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
    if img is None:
        raise ValueError(f'图片解码失败: {path}')
    return img


def ocr_image(path, langs=None, min_conf=None):
    """识别单张图片，返回按阅读顺序拼好的文本（行间 \\n）。"""
    import Vision

    img = _cgimage(path)
    req = Vision.VNRecognizeTextRequest.alloc().init()
    # accurate 对中文/小字明显更准，代价是慢一些；扫描件入库是一次性的，值得。
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    req.setRecognitionLanguages_(list(langs or _LANGS))
    req.setUsesLanguageCorrection_(True)

    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(img, None)
    ok, err = handler.performRequests_error_([req], None)
    if not ok:
        raise RuntimeError(f'Vision 识别失败: {err}')

    rows = []
    for obs in (req.results() or []):
        cands = obs.topCandidates_(1)
        if not cands:
            continue
        top = cands[0]
        text = (top.string() or '').strip()
        if not text:
            continue
        conf = float(top.confidence())
        if min_conf is not None and conf < min_conf:
            continue
        bb = obs.boundingBox()
        # 原点左下：y 越大越靠上，所以排序时取负。
        cx = bb.origin.x + bb.size.width / 2
        cy = bb.origin.y + bb.size.height / 2
        rows.append((round(-cy, 4), round(cx, 4), text, conf, round(bb.size.height, 4)))

    # 同一行的不同片段 y 会差一点点：容差按**这份图里行高的中位数**取，而不是写死常数
    # —— 整页大标题和密集小字的行高差好几倍，写死 0.012 会把两行并成一行。
    heights = [r[4] for r in rows] or [0.02]
    heights.sort()
    tol = max(0.006, heights[len(heights) // 2] * 0.6)
    rows.sort(key=lambda r: (r[0], r[1]))
    lines, cur_y, cur = [], None, []
    for y, x, text, _c, _h in rows:
        if cur_y is None or abs(y - cur_y) <= tol:
            cur.append((x, text))
            cur_y = y if cur_y is None else cur_y
        else:
            cur.sort(key=lambda t: t[0])
            lines.append(' '.join(t for _x, t in cur))
            cur, cur_y = [(x, text)], y
    if cur:
        cur.sort(key=lambda t: t[0])
        lines.append(' '.join(t for _x, t in cur))
    return '\n'.join(lines)


def available() -> bool:
    """这台机器能不能用 Vision OCR（打包时体检用）。"""
    try:
        import Vision  # noqa: F401
        import Quartz  # noqa: F401
        return bool(Vision.VNRecognizeTextRequest)
    except Exception:      # noqa: BLE001
        return False


if __name__ == '__main__':
    import sys
    if len(sys.argv) < 2:
        print('用法: ocr_mac.py <图片路径>')
        raise SystemExit(2)
    out = ocr_image(sys.argv[1])
    print(f'--- {len(out.splitlines())} 行 ---')
    print(out[:2000])
