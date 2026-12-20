# 由 scripts/extract_kb_core.py 从 rag-stack/tools/doc_image.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/doc_image.py — 方案配图：画图 + 插进 Word（Q-16）。

技术方案、汇报材料里最缺的就是图。以前只能留「（此处插入架构图）」占位，
等于把活推回给用户。这里给两个工具：

  diagram_make  按结构化描述画图（arch 分层架构 / flow 流程 / timeline 进度），
                输出 PNG 到 exports/figures/
  doc_add_image 把图插进已有 docx（指定插在某章标题之后，自动编图号），
                或者现场画一张再插进去

为什么不做「AI 画示意图」：架构图讲究的是层次、归属、箭头方向，这些都是
结构信息，用绘图代码画出来比生成式图片准确，而且能改（改一行参数重画）。
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kb_core import config  # noqa: E402
from kb_core.tools.registry import PERM_WRITE, ToolError, tool  # noqa: E402

FIG_DIR = os.path.join(config.KB_OUTPUT_ROOT, 'figures')


def _safe(name: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\s]+', '_', str(name or 'figure')).strip('_')
    return (s[:60] or 'figure')


def make_diagram(kind: str, spec, title: str = '', filename: str = '') -> str:
    from kb_core.tools import diagram
    os.makedirs(FIG_DIR, exist_ok=True)
    name = _safe(filename or title or kind) + '.png'
    out = os.path.join(FIG_DIR, name)
    n = 1
    while os.path.exists(out):                     # 同名不覆盖，加序号
        n += 1
        out = os.path.join(FIG_DIR, f'{_safe(filename or title or kind)}_{n}.png')
    return diagram.render(kind, spec, title=title, out=out)


def _next_fig_no(doc) -> int:
    """文档里已经有「图 3」，下一张就从 4 开始。"""
    mx = 0
    for p in doc.paragraphs:
        m = re.match(r'^图\s*(\d+)', (p.text or '').strip())
        if m:
            mx = max(mx, int(m.group(1)))
    return mx + 1


def insert_image(docx_path: str, image_path: str, after: str = '',
                 caption: str = '', width_cm: float | None = None) -> dict:
    """把图插到 docx 里 `after` 命中的标题之后；after 为空则追加到文末。"""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    if not os.path.exists(docx_path):
        raise ToolError(f'文档不存在：{docx_path}')
    if not os.path.exists(image_path):
        raise ToolError(f'图片不存在：{image_path}')

    doc = Document(docx_path)
    target = None
    if after and after.strip():
        key = after.strip()
        for p in doc.paragraphs:
            if key in (p.text or ''):
                target = p
                break
        if target is None:      # 标题没找到就退回追加，但要说清楚
            target = None
    # 版心宽 = 页宽 - 左右边距（按该文档自己的页面设置算）
    sec = doc.sections[-1]
    max_w = (sec.page_width - sec.left_margin - sec.right_margin) / 360000.0
    w = Cm(float(width_cm)) if width_cm else Cm(max_w)

    pic_p = doc.add_paragraph()
    pic_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pic_p.paragraph_format.space_before = Pt(6)
    pic_p.paragraph_format.space_after = Pt(2)
    pic_p.add_run().add_picture(image_path, width=w)

    cap_p = None
    if caption and caption.strip():
        from kb_core.tools.docx_kit import set_run_font
        cap_p = doc.add_paragraph()
        cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap_p.paragraph_format.space_after = Pt(10)
        no = _next_fig_no(doc)
        r = cap_p.add_run(f'图 {no}　{caption.strip()}')
        set_run_font(r, '宋体', 10.5)

    if target is not None:
        if cap_p is not None:
            target._p.addnext(cap_p._p)
            target._p.addnext(pic_p._p)
        else:
            target._p.addnext(pic_p._p)

    doc.save(docx_path)
    return {'docx': os.path.abspath(docx_path),
            'image': os.path.abspath(image_path),
            'width_cm': round(float(w.cm), 2) if hasattr(w, 'cm') else None,
            'inserted_after': (after or '').strip() or '（文末）',
            'caption_no': _next_fig_no(doc) - 1 if (caption and caption.strip()) else 0}


# --- 工具注册 -------------------------------------------------------------

@tool(
    name='diagram_make',
    description='画方案配图并输出 PNG：arch=分层架构图（层名+组件），'
                'flow=流程图（步骤+箭头），timeline=进度时间轴（阶段+时间+要点）。'
                '技术方案需要「系统架构」「业务流程」「进度安排」图时用它，'
                '再把返回的路径作为 doc_write 的 image.path 传进去。',
    parameters={
        'type': 'object',
        'properties': {
            'kind': {'type': 'string', 'enum': ['arch', 'flow', 'timeline'],
                     'description': 'arch 分层架构 / flow 流程 / timeline 进度'},
            'spec': {'description': 'arch: [{"name":"应用层","items":["巡检管理","缺陷管理"]}]；'
                                    'flow: ["提交申请",{"name":"技术评审","note":"3 个工作日"}]；'
                                    'timeline: [{"name":"第一阶段","period":"2026年1-3月","items":["调研"]}]'},
            'title': {'type': 'string', 'description': '图标题（画在图上方）', 'default': ''},
            'filename': {'type': 'string', 'description': '文件名（默认按标题）', 'default': ''},
        },
        'required': ['kind', 'spec'],
    },
    permission=PERM_WRITE,
    timeout=90,
)
def diagram_make(kind: str, spec, title: str = '', filename: str = '') -> str:
    try:
        out = make_diagram(kind, spec, title=title, filename=filename)
    except ValueError as e:
        raise ToolError(str(e)) from e
    except RuntimeError as e:      # 没装中文字体
        raise ToolError(str(e)) from e
    return (f'已生成图：{out}\n'
            '要用在文档里：doc_write 的章节里加 {"image": {"path": "' + out +
            '", "caption": "图题"}}，或者用 doc_add_image 插到已有文档。')


@tool(
    name='doc_add_image',
    description='把图片插进已有的 docx（插在指定章节标题之后，自动编图号「图 N」）。'
                '可以直接给 image_path，也可以给 kind+spec 现场画一张再插进去。'
                '用户说「第三章配个架构图」「把这张图插到方案里」时用它。',
    parameters={
        'type': 'object',
        'properties': {
            'docx_path': {'type': 'string', 'description': '要插图的 docx 路径'},
            'image_path': {'type': 'string', 'description': '已有图片路径（与 kind+spec 二选一）', 'default': ''},
            'kind': {'type': 'string', 'enum': ['arch', 'flow', 'timeline'],
                     'description': '现场画图时用：arch/flow/timeline', 'default': ''},
            'spec': {'description': '现场画图的结构化描述（同 diagram_make）', 'default': None},
            'title': {'type': 'string', 'description': '图标题（现场画图时用）', 'default': ''},
            'after': {'type': 'string', 'description': '插在哪一章标题之后（标题里的字，可只写关键部分）；空=文末', 'default': ''},
            'caption': {'type': 'string', 'description': '图题（会自动加「图 N」）', 'default': ''},
            'width_cm': {'type': 'number', 'description': '图宽（厘米），默认按版心宽', 'default': None},
        },
        'required': ['docx_path'],
    },
    permission=PERM_WRITE,
    timeout=180,
)
def doc_add_image(docx_path: str, image_path: str = '', kind: str = '',
                  spec=None, title: str = '', after: str = '',
                  caption: str = '', width_cm: float | None = None) -> str:
    from kb_core.tools.doc_read import safe_path
    p = safe_path(docx_path)
    # 交付目录铁律：只往 OUTPUT_DIR 里写。用户从资料库/附件里点了一份现成文档，
    # 不能就地改原件（改完那文件仍躺在 sources/ 里，用户找不到，原件也被动了）。
    # 在交付目录做一份副本再插图，原件一个字不动。
    note = ''
    if not config.in_output_dir(p):
        os.makedirs(config.ensure_output_dir(), exist_ok=True)
        stem = os.path.splitext(os.path.basename(p))[0]
        work = os.path.join(config.KB_OUTPUT_ROOT,
                            f'{stem}_插图_{time.strftime("%Y%m%d_%H%M%S")}.docx')
        shutil.copy2(p, work)
        note = (f'\n原稿未改动；插好图的是副本（交付目录里）：{work}')
        p = work
    if kind:
        if not spec:
            raise ToolError('现场画图需要 spec（arch/flow/timeline 的结构化描述）')
        image_path = make_diagram(kind, spec, title=title, filename=title or after)
    if not image_path:
        raise ToolError('要么给 image_path，要么给 kind+spec')
    r = insert_image(p, image_path, after=after, caption=caption,
                     width_cm=width_cm)
    return (f'已插入到《{os.path.basename(r["docx"])}》'
            f'（插在「{r["inserted_after"]}」之后，图宽 {r["width_cm"]} cm'
            + (f'，图号 {r["caption_no"]}' if r['caption_no'] else '') + '）\n'
            f'文档：{r["docx"]}\n图片：{r["image"]}' + note)
