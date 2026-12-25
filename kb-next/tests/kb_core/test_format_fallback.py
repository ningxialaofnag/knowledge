from __future__ import annotations

from kb_core.writing import pack as P


def test_pack_reports_markdown_csv_fallbacks_with_real_keys(tmp_path, monkeypatch):
    out_dir = tmp_path / 'out'
    out_dir.mkdir()
    md_path = out_dir / '定稿.md'
    md_path.write_text('# 回退稿\n\n正文', encoding='utf-8')
    csv_path = out_dir / '核查表.csv'
    csv_path.write_text('序号,问题\n1,示例\n', encoding='utf-8-sig')

    def fake_docx(*args, **kwargs):
        return str(md_path)

    def fake_xlsx(*args, **kwargs):
        return str(csv_path)

    monkeypatch.setattr(P, '_docx', fake_docx)
    monkeypatch.setattr(P, '_xlsx', fake_xlsx)
    record = P.pack(
        'fallback-run',
        {'task_text': '写通知', 'task_type': 'write', 'genre': '通知', 'sections': ['事项']},
        {'materials': [], 'libs_used': [], 'libs_disabled': [], 'conflicts': []},
        {'sections': [], 'unsupported': [], 'gate_failed': [], 'gate_warns': []},
        {'rows': [], 'score': 100, 'by_lib': {}},
        {'text': '', 'changes': [], 'skipped': []},
        out_dir=str(out_dir),
        run_root=str(tmp_path / 'runs'),
    )

    outputs = record['outputs']
    assert outputs['docx_fallback_md'] == str(md_path)
    assert outputs['audit_xlsx_fallback_csv'] == str(csv_path)
    assert 'docx' not in outputs and 'audit_xlsx' not in outputs
    assert record['fallback_warnings']
    assert any('Markdown' in item and '不是 Word' in item for item in record['fallback_warnings'])
    assert any('CSV' in item and '不是 Excel' in item for item in record['fallback_warnings'])


def _pending_pack(tmp_path, monkeypatch, *, final_res, audit_rows, skipped):
    out_dir = tmp_path / 'out'
    out_dir.mkdir(exist_ok=True)
    md = out_dir / '定稿.md'
    md.write_text('# 稿', encoding='utf-8')
    xlsx = out_dir / '核查表.xlsx'
    xlsx.write_text('x', encoding='utf-8')
    monkeypatch.setattr(P, '_docx', lambda *a, **k: str(md))
    monkeypatch.setattr(P, '_xlsx', lambda *a, **k: str(xlsx))
    return P.pack(
        'pending-run',
        {'task_text': '写通知', 'task_type': 'write', 'genre': '通用', 'sections': ['事项']},
        {'materials': [], 'libs_used': [], 'libs_disabled': [], 'conflicts': []},
        {'sections': [], 'unsupported': [], 'gate_failed': [], 'gate_warns': []},
        {'rows': audit_rows, 'score': 90, 'by_lib': {}},
        {'text': '', 'changes': [], 'skipped': skipped},
        out_dir=str(out_dir), run_root=str(tmp_path / 'runs'), final_res=final_res,
    )


def test_pending_lists_final_warnings_all_audit_rows_and_skipped(tmp_path, monkeypatch):
    record = _pending_pack(
        tmp_path, monkeypatch,
        final_res={
            'items': [{'name': '低风险待核对', 'verdict': 'warn', 'note': '建议人工核对'}],
            'warns': ['低风险待核对'],
        },
        audit_rows=[{
            '原文片段': '原文里的数字', '不符合点': '与规范口径不一致',
            '修改建议': '改为规范表述', '严重程度': '中',
        }],
        skipped=[{'row': 2, 'frag': '某段未改', 'reason': '需人工确认'}],
    )
    text = open(record['outputs']['pending_md'], encoding='utf-8').read()
    assert '低风险待核对' in text and '建议人工核对' in text
    assert '合规差异（中）' in text
    assert '原文里的数字' in text and '与规范口径不一致' in text
    assert '某段未改' in text and '需人工确认' in text
    assert '本轮未发现需要人工确认的疑点' not in text


def test_pending_is_clean_when_no_warnings_or_audit_rows(tmp_path, monkeypatch):
    record = _pending_pack(
        tmp_path, monkeypatch,
        final_res={'items': [{'name': '终审项', 'verdict': 'pass'}], 'warns': []},
        audit_rows=[], skipped=[],
    )
    text = open(record['outputs']['pending_md'], encoding='utf-8').read()
    assert '本轮未发现需要人工确认的疑点' in text
    assert '终审警告' not in text and '合规差异（' not in text
