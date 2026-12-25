# 由 scripts/extract_kb_core.py 从 rag-stack/tools/xlsx_write.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/xlsx_write.py — 生成 Excel 表格。

排版原则：
  - 表头深蓝底白字加粗，冻结首行，开筛选
  - 列宽按内容自动算（中文按 2 个字符宽）
  - 数字居右、文字居左、表头居中
  - 支持公式（以 = 开头的字符串原样写入）
"""
from __future__ import annotations

import os
import re
import time

from kb_core import config
from kb_core.tools.registry import PERM_WRITE, ToolError, tool

EXPORT_DIR = config.KB_OUTPUT_ROOT   # Q-57：一处配置，测试用 RAG_EXPORT_DIR 指到临时目录

HEAD_FILL = '1F4E79'
HEAD_FONT = 'FFFFFF'
ALT_FILL = 'F5F8FC'
BORDER_COLOR = 'C7D2E0'


def _disp_len(v) -> int:
    """显示宽度：中文 2，其他 1。"""
    s = '' if v is None else str(v)
    n = 0
    for ch in s:
        n += 2 if ord(ch) > 0x2E80 else 1
    return n


def _sheet_title(name: str, idx: int) -> str:
    n = re.sub(r'[\[\]\*:/\\\?]', '', (name or '')).strip()
    return (n or f'Sheet{idx}')[:31]


def _force_text_cell(cell) -> None:
    """展示型不可信文本写成字符串单元格，不让 Excel 当公式执行。"""
    if not isinstance(cell.value, str):
        return
    cell.data_type = 's'
    if cell.value[:1] in ('=', '+', '-', '@', '\t', '\r'):
        cell.quotePrefix = True


def build_workbook(sheets: list, *, force_text: bool = False) -> tuple[object, int, int]:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)

    thin = Side(style='thin', color=BORDER_COLOR)
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_fill = PatternFill('solid', fgColor=HEAD_FILL)
    alt_fill = PatternFill('solid', fgColor=ALT_FILL)
    head_font = Font(name='微软雅黑', size=10.5, bold=True, color=HEAD_FONT)
    body_font = Font(name='微软雅黑', size=10)

    total_rows = 0
    used = 0
    for idx, sh in enumerate(sheets, 1):
        if not isinstance(sh, dict):
            continue
        cols = [str(c).strip() for c in (sh.get('columns') or [])]
        rows = [list(r) for r in (sh.get('rows') or []) if r]
        if not cols and not rows:
            continue
        if not cols:
            cols = [f'列{i + 1}' for i in range(len(rows[0]))]
        ws = wb.create_sheet(_sheet_title(sh.get('name') or '', idx))
        used += 1

        ws.append(cols)
        for j in range(1, len(cols) + 1):
            c = ws.cell(row=1, column=j)
            if force_text:
                _force_text_cell(c)
            c.fill = head_fill
            c.font = head_font
            c.alignment = Alignment(horizontal='center', vertical='center',
                                    wrap_text=True)
            c.border = border
        ws.row_dimensions[1].height = 26

        for ri, row in enumerate(rows, start=2):
            cells = [row[i] if i < len(row) else '' for i in range(len(cols))]
            ws.append(cells)
            for j in range(1, len(cols) + 1):
                c = ws.cell(row=ri, column=j)
                if force_text:
                    _force_text_cell(c)
                val = c.value
                c.font = body_font
                c.border = border
                if ri % 2 == 0:
                    c.fill = alt_fill
                if isinstance(val, str) and c.data_type == 'f':
                    c.alignment = Alignment(horizontal='right', vertical='center')
                elif isinstance(val, (int, float)):
                    c.alignment = Alignment(horizontal='right', vertical='center')
                    c.number_format = '#,##0.00' if isinstance(val, float) else '#,##0'
                else:
                    c.alignment = Alignment(horizontal='left', vertical='center',
                                            wrap_text=True)
            total_rows += 1

        # 列宽自适应（上限 60）
        for j in range(1, len(cols) + 1):
            width = _disp_len(cols[j - 1])
            for ri in range(2, min(len(rows) + 2, 200)):
                width = max(width, _disp_len(ws.cell(row=ri, column=j).value))
            ws.column_dimensions[get_column_letter(j)].width = min(60, max(8, width + 3))

        if rows:
            ws.freeze_panes = 'A2'
            ws.auto_filter.ref = f'A1:{get_column_letter(len(cols))}{len(rows) + 1}'

    if used == 0:
        raise ToolError('没有可写入的工作表：columns 和 rows 都为空')
    return wb, used, total_rows


_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _safe(name: str) -> str:
    """文件名清洗（Q-57：与 docx/xlsx/pdf 共用 tools/naming 一份）。"""
    from kb_core.tools.naming import safe_name
    return safe_name(name, '未命名表格', exts=('.xlsx',))


@tool(
    name='xlsx_write',
    description=(
        '生成 Excel 工作簿（xlsx）。参数 sheets 是工作表数组，每项：\n'
        '  {name:"表名", columns:["列1","列2"], rows:[["值1","值2"], ...]}\n'
        '单元格以 = 开头会当公式写入，数字自动右对齐并加千分位。'
        '做台账、清单、统计分析、进度表、对比表时用它。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'sheets': {
                'type': 'array',
                'description': '工作表数组',
                'items': {
                    'type': 'object',
                    'properties': {
                        'name': {'type': 'string', 'description': '工作表名'},
                        'columns': {'type': 'array', 'items': {'type': 'string'},
                                    'description': '表头'},
                        'rows': {'type': 'array',
                                 'description': '数据行',
                                 'items': {'type': 'array',
                                           'items': {'type': ['string', 'number', 'integer']}}},
                    },
                    'required': ['columns'],
                },
            },
            'filename': {'type': 'string', 'description': '文件名', 'default': ''},
        },
        'required': ['sheets'],
    },
    permission=PERM_WRITE,
)
def xlsx_write(sheets: list, filename: str = '', *, force_text: bool = False) -> str:
    if not isinstance(sheets, list) or not sheets:
        raise ToolError('sheets 不能为空')
    wb, n_sheets, n_rows = build_workbook(sheets, force_text=force_text)
    os.makedirs(EXPORT_DIR, exist_ok=True)
    first = ''
    for sh in sheets:
        if isinstance(sh, dict) and (sh.get('columns') or sh.get('rows')):
            first = str(sh.get('name') or sh.get('columns', [''])[0] or '')
            break
    out = os.path.join(EXPORT_DIR, f'{_safe(filename or first or "表格")}_'
                                   f'{time.strftime("%Y%m%d_%H%M%S")}.xlsx')
    wb.save(out)
    return (f'已生成 Excel：{out}\n'
            f'{n_sheets} 个工作表，共 {n_rows} 行数据')
