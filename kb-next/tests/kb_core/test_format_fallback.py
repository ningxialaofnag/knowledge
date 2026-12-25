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
