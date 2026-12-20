# 由 scripts/extract_kb_core.py 从 rag-stack/tools/pdf_textfix.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/pdf_textfix.py — 修 Chromium 打印中文 PDF 的文本层。

## 问题
`chromium --headless --print-to-pdf` 配 Noto CJK 字体打出来的中文 PDF，
**看着是对的，文字层是坏的**：`extract_text()` / 复制 / 全文搜索拿到的是
`⼀ ⽤ ⽂ ⼿ ⻜ ⻚`（康熙部首 U+2F00 区、部首补充 U+2E80 区），而不是
`一 用 文 手 飞 页`。手册 PDF 里 12926 个字中有 691 个（5.3%）、包括「一」
出现 108 次的地方都是这样。

原因：Noto CJK 是一个大 CJK 字体，多个码位（正字与部首）共用同一个 glyph，
Chromium 生成 ToUnicode CMap 时挑了部首那个码位。字形和排版没问题，坏的只有
「PDF 说我画的是什么字」这一层。

## 做法
逐页遍历字体的 `/ToUnicode` CMap，把部首码位改写成真正的汉字码位：

* 康熙部首 U+2F00–U+2FD5：Unicode 有兼容分解，用 NFKC；
  少数「字形是简体、分解给繁体」的例外用 OVERRIDES 覆盖（如 ⼾ 画的是「户」，
  分解却是「戶」——已逐字比对字形确认）；
* 中日韩部首补充 U+2E80–U+2EFF：Unicode **没有**兼容分解，只能列表。表里只收
  已经在我们自己的文档里出现过的字，并且逐字比对过字形（见 SUPPLEMENT）；
  以后出现新字时，`fix_text_layer()` 会把它放进 `leftovers`，
  `tests/test_t46_pdftext.py` 会因此失败，提示把新条目补进 SUPPLEMENT。
* 只改文本层，不动绘制指令：修过的 PDF 与原文件逐像素一致（实测 page1 diff
  为空），页数不变。

## 调用点
`tools/pdf_write.py::_render_chromium()` 打印成功后立刻调用，
所以 `pdf_write`（T2.8 生成 PDF）和 `tools/manual_pdf.py`（手册）都会过一遍。
"""
import os
import re
import tempfile
import unicodedata
from collections import Counter

# 中日韩部首补充（U+2E80–U+2EFF）：Unicode 没有兼容分解，这张表是唯一来源。
# 每条都做过字形比对（把两个码位各打一张 200pt 的图，裁剪后逐像素比），
# 不是按「看着像」猜的。要加新条目，请同样先比对再登记。
SUPPLEMENT = {
    0x2EC5: '见',
    0x2EC6: '角',
    0x2ECB: '车',
    0x2ED3: '长',
    0x2ED4: '门',
    0x2EDA: '页',
    0x2EDC: '飞',
    0x2EEC: '齐',
}

# 康熙部首里「分解给繁体、但实际画的是简体」的例外（同样比对过字形）。
OVERRIDES = {
    0x2F3E: '户',   # 字形同「户」，NFKC 却给「戶」
}

KANGXI_LO, KANGXI_HI = 0x2F00, 0x2FD5
SUPP_LO, SUPP_HI = 0x2E80, 0x2EFF
COMPAT_LO, COMPAT_HI = 0xF900, 0xFAFF

_HEX = re.compile(rb'<([0-9A-Fa-f]{4,})>')


def map_char(ch: str) -> str:
    """部首码位 → 真正的汉字；本来就不是部首的原样返回。"""
    o = ord(ch)
    if o in OVERRIDES:
        return OVERRIDES[o]
    if o in SUPPLEMENT:
        return SUPPLEMENT[o]
    if (KANGXI_LO <= o <= KANGXI_HI) or (COMPAT_LO <= o <= COMPAT_HI):
        return unicodedata.normalize('NFKC', ch)
    return ch


def _patch_cmap(data: bytes) -> tuple[bytes, int]:
    """CMap 里所有 <UTF-16BE> 目标都过一遍 map_char；长度不变，结构不动。"""
    count = 0

    def repl(m):
        nonlocal count
        h = m.group(1)
        if len(h) % 4:            # 单字节码（几乎不会有）不动
            return m.group(0)
        out = bytearray()
        changed = False
        for i in range(0, len(h), 4):
            ch = chr(int(h[i:i + 4], 16))
            nc = map_char(ch)
            if nc != ch:
                changed = True
                count += 1
            out += nc.encode('utf-16-be')
        return b'<' + out.hex().upper().encode() + b'>' if changed else m.group(0)

    return _HEX.sub(repl, data), count


def _fonts_of(page):
    res = page.get('/Resources')
    if not res:
        return []
    res = res.get_object()
    fonts = res.get('/Font')
    if not fonts:
        return []
    fonts = fonts.get_object()
    out = []
    for key in list(fonts.keys()):
        try:
            f = fonts[key].get_object()
        except Exception:
            continue
        if f is None:
            continue
        out.append(f)
    return out


def fix_text_layer(path: str, *, verbose: bool = False) -> dict:
    """就地修 PDF 文本层。

    返回 {'ok': bool, 'pages': int, 'cmaps': int, 'chars': int,
          'leftovers': {部首: 次数}, 'error': str}。
    任何异常都不抛出（PDF 已经生成好了，不能因为修文本层把成品弄坏）。
    """
    res = {'ok': False, 'pages': 0, 'cmaps': 0, 'chars': 0,
           'leftovers': {}, 'error': ''}
    try:
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import DecodedStreamObject, NameObject
    except Exception as e:                          # pragma: no cover
        res['error'] = f'没有 pypdf：{e}'
        return res
    if not os.path.isfile(path):
        res['error'] = '文件不存在'
        return res

    try:
        reader = PdfReader(path)
        writer = PdfWriter(clone_from=reader)
        res['pages'] = len(writer.pages)
        patched = set()
        for page in writer.pages:
            for f in _fonts_of(page):
                tu = f.get('/ToUnicode')
                if tu is None:
                    continue
                try:
                    stream = tu.get_object()
                    key = id(stream)
                    if key in patched:
                        continue
                    patched.add(key)
                    data = stream.get_data()
                except Exception:
                    continue
                if b'begincmap' not in data[:4096]:
                    continue
                new, n = _patch_cmap(data)
                res['cmaps'] += 1
                if not n:
                    continue
                ns = DecodedStreamObject()
                ns.set_data(new)
                ns[NameObject('/Type')] = NameObject('/CMap')
                f[NameObject('/ToUnicode')] = writer._add_object(ns)
                res['chars'] += n

        if not res['chars']:
            res['ok'] = True
            return res

        # 先写临时文件再替换：写坏了也不能把已经生成好的 PDF 覆盖成半截
        fd, tmp = tempfile.mkstemp(prefix='pdftextfix_', suffix='.pdf',
                                   dir=os.path.dirname(os.path.abspath(path)) or None)
        os.close(fd)
        try:
            with open(tmp, 'wb') as fh:
                writer.write(fh)
            # 自检：页数没变、确实读得回来，才替换
            chk = PdfReader(tmp)
            if len(chk.pages) != res['pages']:
                raise RuntimeError('修补后页数变了')
            leftovers = Counter()
            for p in chk.pages:
                for ch in (p.extract_text() or ''):
                    o = ord(ch)
                    if (SUPP_LO <= o <= SUPP_HI) or (KANGXI_LO <= o <= KANGXI_HI):
                        leftovers[ch] += 1
            res['leftovers'] = dict(leftovers)
            os.replace(tmp, path)
            res['ok'] = True
            if verbose:
                print(f'[pdf_textfix] {os.path.basename(path)}: '
                      f'{res["pages"]} 页 / {res["cmaps"]} 个 CMap / '
                      f'修 {res["chars"]} 个字'
                      + (f'，仍有未映射 {sum(leftovers.values())} 个' if leftovers else ''))
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    except Exception as e:
        res['error'] = str(e)[:300]
    return res


if __name__ == '__main__':
    import sys
    for p in sys.argv[1:]:
        r = fix_text_layer(p, verbose=True)
        if not r['ok']:
            print(f'[pdf_textfix] 失败：{r["error"]}', file=sys.stderr)
