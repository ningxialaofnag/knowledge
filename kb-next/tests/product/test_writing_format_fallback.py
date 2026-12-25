from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from kb_core.writing import pack as legacy_pack
from langbot.pkg.product.writing import ProductWritingService, WritingCaseStore


def _service(tmp_path) -> ProductWritingService:
    service = ProductWritingService(
        SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases')
    )

    def register(path, case):
        path = Path(path)
        suffix = path.suffix.lstrip('.').lower()
        return {
            'path': str(path.resolve()), 'name': path.name, 'kind': suffix,
            'artifact_id': 'art-' + path.stem, 'size': path.stat().st_size, 'sha256': '',
        }

    service._register_file = register  # type: ignore[method-assign]
    return service


def test_pack_pass_uses_true_fallback_keys_and_prominent_summary(tmp_path, monkeypatch):
    run_dir = tmp_path / 'run'
    run_dir.mkdir()
    files = {}
    for key, name, text in (
        ('docx_fallback_md', '定稿.md', '# 定稿'),
        ('audit_xlsx_fallback_csv', '核查表.csv', '序号,问题\n'),
        ('pending_md', '待人工确认疑点清单.md', '# 待确认'),
        ('materials_md', '素材索引清单.md', '# 素材'),
    ):
        path = run_dir / name
        path.write_text(text, encoding='utf-8')
        files[key] = str(path)

    captured = {}

    def fake_pack(*args, **kwargs):
        captured['args'] = args
        captured['kwargs'] = kwargs
        return {
            'title': '通知',
            'outputs': {**files, 'dir': str(run_dir)},
            'fallback_warnings': ['Word/Excel 生成失败'],
        }

    monkeypatch.setattr(legacy_pack, 'pack', fake_pack)
    service = _service(tmp_path)
    case = {
        'case_id': 'case-pass-fallback', 'conversation_id': 'conv-1',
        'task_text': '写一份通知', 'profile_id': 'notice',
        'profile': {'id': 'notice', 'doc': '通知'},
        'spec': {'task_text': '写一份通知'}, 'prep': {}, 'draft': {'text': '正文'},
        'route': {}, 'materials': [], 'audit': {},
        'revisions': {'1': {'changes': [], 'skipped': [{'row': 2, 'reason': '人工确认'}]}},
        'round': 1, 'draft_history': {'1': {'text': '正文'}},
        'finals': {'1': {'items': [{'name': '终审警告项', 'verdict': 'warn'}], 'warns': ['终审警告项']}},
    }

    result = asyncio.run(service._pack_pass(case, legacy_pack))

    deliverables = result['deliverables']
    assert set(deliverables) == {
        'docx_fallback_md', 'audit_xlsx_fallback_csv', 'pending_md',
        'materials_md', 'history_md',
    }
    assert 'docx' not in deliverables and 'audit_xlsx' not in deliverables
    assert '注意（格式回退）' in result['summary']
    assert '不是 Word 文件' in result['summary']
    assert '不是 Excel 文件' in result['summary']
    assert case['format_fallback_warnings']
    assert case['deliverables'] == deliverables
    assert captured['kwargs']['final_res']['warns'] == ['终审警告项']
    assert captured['args'][5]['skipped'] == [{'row': 2, 'reason': '人工确认'}]


def test_pack_pass_format_failure_is_explicitly_not_deliverable(tmp_path, monkeypatch):
    run_dir = tmp_path / 'blocked-run'
    run_dir.mkdir()
    files = {}
    for key, name in (
        ('docx', '定稿.docx'), ('audit_xlsx', '核查表.xlsx'),
        ('pending_md', '待人工确认疑点清单.md'), ('materials_md', '素材索引清单.md'),
    ):
        path = run_dir / name
        path.write_text('x', encoding='utf-8')
        files[key] = str(path)

    def fake_pack(*args, **kwargs):
        return {
            'title': '通知', 'outputs': {**files, 'dir': str(run_dir)},
            'format_audit': {'pass': False, 'issues': ['页边距不符', '字体不符']},
        }

    monkeypatch.setattr(legacy_pack, 'pack', fake_pack)
    service = _service(tmp_path)
    case = {
        'case_id': 'case-format-blocked', 'conversation_id': 'conv-1',
        'task_text': '写一份通知', 'profile_id': 'notice',
        'profile': {'id': 'notice', 'doc': '通知'},
        'spec': {'task_text': '写一份通知'}, 'prep': {}, 'draft': {'text': '正文'},
        'route': {}, 'materials': [], 'audit': {}, 'revisions': {},
        'round': 1, 'draft_history': {'1': {'text': '正文'}}, 'finals': {'1': {'all_pass': True}},
    }

    result = asyncio.run(service._pack_pass(case, legacy_pack))

    assert result['summary'].startswith('不可交付：')
    assert '页边距不符' in result['summary']
    assert '不是定稿' in result['summary']
    assert '已通过起草、初审、详审、终审门禁并完成交付' not in result['summary']
    assert case['status'] == 'not_passed'
    assert case['delivery_blocked'] is True
    assert case['format_audit']['pass'] is False


@pytest.mark.parametrize(
    ('task', 'expected_key', 'forbidden_key'),
    [
        ('revise', 'revised_docx_fallback_md', 'revised_docx'),
        ('polish', 'polished_docx_fallback_md', 'polished_docx'),
    ],
)
def test_task_changed_docx_failure_uses_markdown_fallback_key(
    tmp_path, monkeypatch, task, expected_key, forbidden_key
):
    import kb_core.tools.doc_write as doc_write_module

    def fake_doc_write(*args, **kwargs):
        raise RuntimeError('docx renderer down')

    monkeypatch.setattr(doc_write_module, 'doc_write', fake_doc_write)
    service = _service(tmp_path)
    case = {
        'case_id': f'case-{task}', 'task_text': '修改这份稿子',
        'original_draft': '原文第一段。', 'draft': {'text': '新文第一段。'},
        'profile': {'doc_style': 'default'}, 'spec': {}, 'prep': {},
        'task_roles': ['A1', 'A4', 'A7', 'A8'], 'revisions': {}, 'round': 1,
    }

    result = asyncio.run(service._pack_task_changed(case, task))

    assert expected_key in result['deliverables']
    assert forbidden_key not in result['deliverables']
    assert result['deliverables'][expected_key]['kind'] == 'md'
    assert '注意（格式回退）' in result['summary']
    assert '不是 Word 文件' in result['summary']
    assert Path(result['deliverables'][expected_key]['path']).is_file()
    assert case['format_fallback_warnings']
