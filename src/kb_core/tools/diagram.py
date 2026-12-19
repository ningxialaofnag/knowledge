# 由 scripts/extract_kb_core.py 从 rag-stack/tools/diagram.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/diagram.py — 用 PIL 画方案里的图（Q-16）。

技术方案缺了架构图和流程图，读起来就是一篇长文字：读者得自己在脑子里
把「三层两中心」拼出来。以前只能留「（此处插入架构图）」占位，等于让用户
自己画。

这里给三类最常见、也最容易画错的图：
  arch     分层架构（自下而上 / 自上而下的层次 + 每层组件）
  flow     流程（步骤 + 箭头，按顺序）
  timeline 进度（时间轴 + 阶段）

为什么用 PIL 而不是 matplotlib：本机没装 matplotlib，PIL 本来就在（OCR 依赖），
画方块和箭头用不上绘图库。字体必须用 Noto Sans CJK，否则中文全是豆腐块。
"""
from __future__ import annotations

import os
import re
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 一套素色：深蓝做主色（公文/方案通用），浅灰底做层次，避免花哨配色
C_BG = (255, 255, 255)
C_TITLE = (31, 78, 121)
C_BOX = (234, 240, 250)
C_BOX_B = (74, 111, 165)
C_TEXT = (26, 26, 26)
C_SUB = (89, 89, 89)
C_LINE = (140, 160, 190)

FONT_CANDIDATES = [
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf',
    '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
    '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc',
]

SCALE = 2                    # 画布放大 2 倍再插进 Word，打印才清楚
BASE_W = 900                 # 逻辑宽度（px），乘 SCALE 得实际像素


def _font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:  # noqa: BLE001
                continue
    raise RuntimeError('找不到中文字体（Noto Sans CJK / 文泉驿），图会全是方框')


def _text_size(draw, text: str, font) -> tuple[int, int]:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]


def _wrap(draw, text: str, font, max_w: int) -> list[str]:
    """按显示宽度折行（中英混排不能按字符数切）。"""
    lines, cur = [], ''
    for ch in str(text):
        if ch == '\n':
            lines.append(cur)
            cur = ''
            continue
        if _text_size(draw, cur + ch, font)[0] > max_w and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def _new(w: int, h: int):
    img = Image.new('RGB', (int(w * SCALE), int(h * SCALE)), C_BG)
    return img, ImageDraw.Draw(img)


def _title(draw, text: str, w: int, y: int = 18) -> int:
    if not text:
        return y
    f = _font(int(30 * SCALE))
    tw, th = _text_size(draw, text, f)
    draw.text(((w * SCALE - tw) / 2, y * SCALE), text, font=f, fill=C_TITLE)
    return y + th / SCALE + 18


# --- 分层架构 -------------------------------------------------------------

def draw_arch(layers: list, title: str = '', out: str = '') -> str:
    """layers: [{'name': '应用层', 'items': ['巡检管理', '缺陷管理']}, ...] 自上而下。"""
    if not layers:
        raise ValueError('arch 至少要一层')
    pad, gap = 40, 18
    w = BASE_W
    img, draw = _new(w, 200)
    f_name = _font(int(26 * SCALE))
    f_item = _font(int(22 * SCALE))

    y = _title(draw, title, w)
    boxes = []
    for layer in layers:
        name = str(layer.get('name') or '')
        items = [str(x) for x in (layer.get('items') or []) if str(x).strip()]
        rows = max(1, (len(items) + 2) // 3)          # 每行最多 3 个组件
        h = 64 + rows * 42
        boxes.append((name, items, h))
        y += h + gap
    total_h = y + 24
    img, draw = _new(w, total_h)

    y = _title(draw, title, w)
    x0, x1 = pad, w - pad
    for name, items, h in boxes:
        # 层框
        draw.rounded_rectangle((x0 * SCALE, y * SCALE, x1 * SCALE, (y + h) * SCALE),
                               radius=8 * SCALE, fill=C_BOX[:3], outline=C_BOX_B,
                               width=2 * SCALE)
        # 层名（左竖条 + 文字）
        draw.rectangle((x0 * SCALE, y * SCALE, (x0 + 8) * SCALE, (y + h) * SCALE),
                       fill=C_BOX_B)
        draw.text(((x0 + 20) * SCALE, (y + 18) * SCALE), name, font=f_name, fill=C_TITLE)
        # 组件（横向排列）
        if items:
            cw = (x1 - x0 - 40) / 3
            for i, it in enumerate(items):
                cx = x0 + 20 + (i % 3) * cw
                cy = y + 56 + (i // 3) * 42
                draw.rounded_rectangle((cx * SCALE, cy * SCALE,
                                        (cx + cw - 14) * SCALE, (cy + 32) * SCALE),
                                       radius=5 * SCALE, fill=(255, 255, 255),
                                       outline=C_LINE, width=SCALE)
                lines = _wrap(draw, it, f_item, int((cw - 26) * SCALE))
                draw.text(((cx + 8) * SCALE, (cy + 7) * SCALE), lines[0],
                          font=f_item, fill=C_TEXT)
        y += h + gap

    return _save(img, out)


# --- 流程 -----------------------------------------------------------------

def draw_flow(steps: list, title: str = '', out: str = '') -> str:
    """steps: ['需求提出', '技术评审', ...] 竖排，箭头连接；支持 {'name','note'} 带说明。"""
    if not steps:
        raise ValueError('flow 至少要一个步骤')
    pad, gap = 40, 34
    w = BASE_W
    img, draw = _new(w, 200)
    f_step = _font(int(24 * SCALE))
    f_note = _font(int(19 * SCALE))

    y = _title(draw, title, w)
    blocks = []
    for s in steps:
        if isinstance(s, dict):
            name, note = str(s.get('name') or ''), str(s.get('note') or '')
        else:
            name, note = str(s), ''
        h = 52 + (26 if note else 0)
        blocks.append((name, note, h))
        y += h + gap
    total_h = y + 16
    img, draw = _new(w, total_h)
    y = _title(draw, title, w)

    cx = w / 2
    bw = w - 2 * pad
    for i, (name, note, h) in enumerate(blocks):
        x0, y0 = pad, y
        draw.rounded_rectangle((x0 * SCALE, y0 * SCALE, (x0 + bw) * SCALE,
                                (y0 + h) * SCALE), radius=6 * SCALE,
                               fill=C_BOX, outline=C_BOX_B, width=2 * SCALE)
        # 步骤序号小圆
        draw.ellipse(((x0 + 12) * SCALE, (y0 + h / 2 - 14) * SCALE,
                      (x0 + 40) * SCALE, (y0 + h / 2 + 14) * SCALE),
                     fill=C_BOX_B)
        nf = _font(int(20 * SCALE))
        nw, nh = _text_size(draw, str(i + 1), nf)
        draw.text(((x0 + 26 - nw / SCALE / 2) * SCALE,
                   (y0 + h / 2 - nh / SCALE / 2) * SCALE), str(i + 1), font=nf,
                  fill=(255, 255, 255))
        draw.text(((x0 + 56) * SCALE, (y0 + (12 if note else (h - 30) / 2)) * SCALE),
                  name, font=f_step, fill=C_TEXT)
        if note:
            draw.text(((x0 + 56) * SCALE, (y0 + 38) * SCALE), note,
                      font=f_note, fill=C_SUB)
        # 箭头
        if i < len(blocks) - 1:
            ax = cx
            draw.line((ax * SCALE, (y0 + h) * SCALE, ax * SCALE,
                       (y0 + h + gap - 8) * SCALE), fill=C_BOX_B, width=3 * SCALE)
            draw.polygon([((ax - 7) * SCALE, (y0 + h + gap - 10) * SCALE),
                          ((ax + 7) * SCALE, (y0 + h + gap - 10) * SCALE),
                          (ax * SCALE, (y0 + h + gap) * SCALE)], fill=C_BOX_B)
        y += h + gap
    return _save(img, out)


# --- 进度时间轴 -----------------------------------------------------------

def draw_timeline(phases: list, title: str = '', out: str = '') -> str:
    """phases: [{'name': '第一阶段', 'period': '2026年1-3月', 'items': [...]}, ...]"""
    if not phases:
        raise ValueError('timeline 至少要一个阶段')
    pad = 40
    w = BASE_W
    img, draw = _new(w, 200)
    f_name = _font(int(23 * SCALE))
    f_small = _font(int(18 * SCALE))

    y = _title(draw, title, w)
    n = len(phases)
    colw = (w - 2 * pad) / n

    # 行高按最长的一栏算：阶段名可能折两行、还要放时间和要点，
    # 写死 150 的话要点会被画到画布外面（截掉）。
    probe, pdraw = _new(w, 100)
    need = 0
    for ph in phases:
        ty = 0
        ty += 30 * max(1, len(_wrap(pdraw, str(ph.get('name') or ''), f_name,
                                    int((colw - 24) * SCALE))))
        if ph.get('period'):
            ty += 24
        ty += 22 * len([x for x in (ph.get('items') or [])[:3]])
        need = max(need, ty)
    rowh = max(120, need + 20)
    total_h = y + 26 + rowh + 40
    img, draw = _new(w, total_h)
    y = _title(draw, title, w)

    axis_y = y + 26
    draw.line((pad * SCALE, axis_y * SCALE, (w - pad) * SCALE, axis_y * SCALE),
              fill=C_BOX_B, width=3 * SCALE)
    for i, ph in enumerate(phases):
        cx = pad + colw * (i + 0.5)
        draw.ellipse(((cx - 7) * SCALE, (axis_y - 7) * SCALE,
                      (cx + 7) * SCALE, (axis_y + 7) * SCALE), fill=C_BOX_B)
        name = str(ph.get('name') or '')
        period = str(ph.get('period') or '')
        lines = _wrap(draw, name, f_name, int((colw - 24) * SCALE))
        ty = axis_y + 24
        for ln in lines:
            tw, _ = _text_size(draw, ln, f_name)
            draw.text(((cx * SCALE - tw / 2), ty * SCALE), ln, font=f_name, fill=C_TITLE)
            ty += 30
        if period:
            tw, _ = _text_size(draw, period, f_small)
            draw.text(((cx * SCALE - tw / 2), ty * SCALE), period, font=f_small,
                      fill=C_SUB)
            ty += 24
        for it in (ph.get('items') or [])[:3]:
            ls = _wrap(draw, '· ' + str(it), f_small, int((colw - 20) * SCALE))
            for ln in ls:
                tw, _ = _text_size(draw, ln, f_small)
                draw.text(((cx * SCALE - tw / 2), ty * SCALE), ln, font=f_small,
                          fill=C_TEXT)
                ty += 22
    return _save(img, out)


def _save(img: Image.Image, out: str) -> str:
    if not out:
        import tempfile
        out = os.path.join(tempfile.gettempdir(), 'diagram.png')
    os.makedirs(os.path.dirname(os.path.abspath(out)) or '.', exist_ok=True)
    img.save(out, 'PNG', dpi=(220, 220))
    return os.path.abspath(out)


KINDS = {'arch': draw_arch, 'flow': draw_flow, 'timeline': draw_timeline}


def render(kind: str, spec, title: str = '', out: str = '') -> str:
    fn = KINDS.get(str(kind or '').strip())
    if fn is None:
        raise ValueError(f'不支持的图类型：{kind}（可选 {"/".join(KINDS)}）')
    return fn(spec, title=title, out=out)


def _safe_name(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', '_', str(name or 'diagram')).strip('_')[:60] or 'diagram'


if __name__ == '__main__':
    import json
    kind = sys.argv[1] if len(sys.argv) > 1 else 'arch'
    spec = json.loads(sys.argv[2]) if len(sys.argv) > 2 else []
    print(render(kind, spec, title=sys.argv[3] if len(sys.argv) > 3 else ''))
