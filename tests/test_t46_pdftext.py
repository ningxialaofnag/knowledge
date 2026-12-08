#!/usr/bin/env python3
"""tests/test_t46_pdftext.py — PDF 文本层：复制/搜索出来得是汉字，不是部首。

背景（2026-12-05 发现）：`chromium --print-to-pdf` 配 Noto CJK 打出的中文 PDF，
**看着对，文字层是坏的**。手册 12926 个字里 691 个（5.3%）拿出来是康熙部首
（`⼀⽤⽂⼿⻜⻚`），「一」出现 108 次的地方全是 `⼀`。后果：手册 PDF 复制/全文搜索
失效，用 `doc_read` 读回自己生成的 PDF 会读进一堆部首。

修法在 `tools/pdf_textfix.py`（只改 ToUnicode CMap，不动绘制，页数与渲染逐像素不变），
挂在 `tools/pdf_write.py::_render_chromium()` 后面，所以生成 PDF 的所有路径都过一遍。

这个测试管三件事：
    1. 映射表本身对不对（每条都映射到不同的汉字、落在正确的码位区）；
    2. 真打一份含棘手字的 PDF，抽出来的文本必须是原字（不是部首）；
    3. 幂等：修过的再修一次不该有变化，页数/渲染不能变。

跑法：
    ./venv/bin/python tests/test_t46_pdftext.py
"""
from __future__ import annotations

import os
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from tools import pdf_textfix as tf                  # noqa: E402

OK = 0
FAIL = 0

# 手册里实际踩到的棘手字（都在 PDF 里出现过，见 PLAN ADR-62）
TRICKY = '一用文手自里网飞入行人口目页面己生心见示用户手册第一份'


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}' + (f'\n       {detail}' if detail else ''))


def _suspects(text):
    return [c for c in text
            if (0x2E80 <= ord(c) <= 0x2FDF) or (0xF900 <= ord(c) <= 0xFAFF)]


def main() -> int:
    print('[1] 映射表')
    check('康熙部首区覆盖到 一/用/文/手',
          all(tf.map_char(c) != c for c in '⼀⽤⽂⼿'),
          {c: tf.map_char(c) for c in '⼀⽤⽂⼿'})
    check('部首补充区覆盖到 飞/页/见/门',
          all(tf.map_char(c) != c for c in '⻜⻚⻅⻔'),
          {c: tf.map_char(c) for c in '⻜⻚⻅⻔'})
    check('非部首字原样返回', tf.map_char('知') == '知' and tf.map_char('a') == 'a')
    for o, ch in tf.SUPPLEMENT.items():
        check(f'补充区 U+{o:04X} → {ch}',
              tf.map_char(chr(o)) == ch and 0x2E80 <= o <= 0x2EFF)
    for o, ch in tf.OVERRIDES.items():
        check(f'覆盖 U+{o:04X} → {ch}', tf.map_char(chr(o)) == ch)
    check('覆盖不跟 NFKC 冲突（户 不是 戶）',
          tf.map_char('\u2f3e') == '户' and
          unicodedata.normalize('NFKC', '\u2f3e') == '戶')

    print('[2] CMap 补丁只动目标码位、长度不变')
    cmap = (b'begincmap\n1 beginbfchar\n<0001> <2F00>\nendbfchar\n'
            b'1 beginbfrange\n<0002> <0003> <4E00>\nendbfrange\nendcmap')
    new, n = tf._patch_cmap(cmap)
    check('找到并改写 1 个目标', n == 1, f'n={n}')
    check('长度不变', len(new) == len(cmap), f'{len(cmap)} → {len(new)}')
    check('改写后的码位是 一', b'<4E00>' in new, new)

    print('[3] 真打一份 PDF：抽出来必须是汉字')
    from tools import pdf_write
    out = None
    try:
        sections = [
            {'heading': '文本层测试',
             'paragraphs': [f'这些字以前会变成部首：{TRICKY}'],
             'bullets': ['一份方案', '用户手册', '备份与恢复']},
        ]
        import config
        msg = pdf_write.pdf_write('PDF 文本层测试', sections,
                                  filename='t46-pdftext')
        out = msg.split('已生成 PDF：')[1].split('\n')[0].strip()
        check('生成成功且文件存在', os.path.isfile(out), msg[:160])
        import pypdf
        reader = pypdf.PdfReader(out)
        text = ''.join((p.extract_text() or '') for p in reader.pages)
        bad = _suspects(text)
        check('没有部首码位残留', not bad, f'{len(bad)} 个：{"".join(bad)}')
        check('棘手字原样抽得出来', TRICKY in text.replace('\n', ''),
              text[:120].replace('\n', ' '))
        check('页面上的常见句仍可检索', '一份方案' in text.replace('\n', ''),
              text[:120].replace('\n', ' '))
        n_before = len(reader.pages)
        r2 = tf.fix_text_layer(out)
        check('修第二遍是空操作（幂等）', r2.get('ok') and r2.get('chars') == 0, str(r2))
        check('页数没变', len(pypdf.PdfReader(out).pages) == n_before)
    except Exception as e:
        check('PDF 生成/校验不抛异常', False, repr(e)[:200])
    finally:
        if out and os.path.isfile(out):
            try:
                os.unlink(out)
            except OSError:
                pass

    print('[4] 手册 PDF（存在就查）')
    manual = os.path.join(ROOT, 'dist', '用户手册.pdf')
    if os.path.isfile(manual):
        import pypdf
        text = ''.join((p.extract_text() or '') for p in pypdf.PdfReader(manual).pages)
        bad = _suspects(text)
        check('手册 PDF 没有部首码位', not bad, f'{len(bad)} 个：{"".join(bad[:20])}')
        check('手册里的「用户手册」可检索', '用户手册' in text.replace('\n', ''))
        check('手册里的「备份与恢复」可检索',
              '备份' in text and '恢复' in text)
    else:
        print('  --   没有 dist/用户手册.pdf，跳过')

    print(f'\n{OK} 通过 / {FAIL} 失败')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
