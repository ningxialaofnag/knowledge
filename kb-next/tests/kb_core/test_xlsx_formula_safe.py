from __future__ import annotations

from openpyxl import load_workbook

from kb_core.tools import xlsx_write as xw
from kb_core.writing import pack as P


def _reload(path):
    return load_workbook(path, data_only=False)


def test_untrusted_text_cells_are_forced_text_and_content_is_preserved(tmp_path):
    columns = ['=表头公式', '列2', '列3', '列4', '列5', '列6', '列7', '列8']
    rows = [[
        '=HYPERLINK("http://example.invalid/a","x")',
        '+SUM(1,2)', '-1+1', '@cmd', '正常文字', '00123', 123, 45.6,
    ]]
    wb, n_sheets, n_rows = xw.build_workbook(
        [{'name': '核查', 'columns': columns, 'rows': rows}], force_text=True
    )
    path = tmp_path / 'forced.xlsx'
    wb.save(path)
    ws = _reload(path).active

    assert n_sheets == 1 and n_rows == 1
    assert ws['A1'].value == '=表头公式'
    assert ws['A1'].data_type == 's'
    expected = [
        '=HYPERLINK("http://example.invalid/a","x")',
        '+SUM(1,2)', '-1+1', '@cmd', '正常文字', '00123', 123, 45.6,
    ]
    for index, value in enumerate(expected, 1):
        cell = ws.cell(row=2, column=index)
        assert cell.value == value
        if isinstance(value, str):
            assert cell.data_type == 's'
        else:
            assert cell.data_type == 'n'


def test_trusted_formula_default_still_formula(tmp_path):
    wb, _, _ = xw.build_workbook([{
        'columns': ['合计', 'A', 'B'],
        'rows': [['=SUM(B2:B3)', 1, 2]],
    }])
    path = tmp_path / 'trusted-formula.xlsx'
    wb.save(path)
    cell = _reload(path).active['A2']
    assert cell.data_type == 'f'
    assert cell.value == '=SUM(B2:B3)'


def test_audit_pack_xlsx_forces_untrusted_text(tmp_path, monkeypatch):
    monkeypatch.setattr(xw, 'EXPORT_DIR', str(tmp_path / 'exports'))
    audit = {'rows': [{
        '原文片段': '=HYPERLINK("http://example.invalid","x")',
        '规范原文': '+1+1',
        '不符合点': '-1+1',
        '修改建议': '@cmd',
        '来源库': '=evil',
        '严重程度': '高',
    }]}
    path = P._xlsx(audit, str(tmp_path / 'out'))
    assert path.endswith('.xlsx')
    ws = _reload(path).active
    values = [cell.value for cell in ws[2]]
    assert values[0] == 1
    assert values[1] == '=HYPERLINK("http://example.invalid","x")'
    assert values[2] == '+1+1'
    assert values[3] == '-1+1'
    assert values[4] == '@cmd'
    assert values[5] == '=evil'
    for index in range(2, 8):
        cell = ws.cell(row=2, column=index)
        assert cell.data_type == 's'
        assert cell.value is not None
