from __future__ import annotations

from kb_core.writing import audit as A
from kb_core.writing import router as R


def _current_2019() -> list[dict]:
    return [{
        'lib': R.LIB_STD,
        'title': 'GB/T 22239—2019 网络安全等级保护基本要求',
        'source': 'https://example.org/gb22239',
        'anchor': '#chunk=0',
        'std_no': 'GB/T 22239—2019',
        'status': 'current',
        'impl_date': '2019-12-01',
        'text': 'GB/T 22239—2019 规定第三级系统每年至少测评一次。',
    }]


def test_current_standard_with_year_is_not_flagged():
    materials = _current_2019()
    text = '按 GB/T 22239—2019 执行。'

    assert A._check_superseded(text, materials) == []
    assert A._check_unverifiable_std(text, materials) == []
    result = A.audit(text, materials, {'sections': [], 'constraints': []}, [], use_llm=False)
    assert result['rows'] == []


def test_missing_year_only_warns_once_and_suggests_canonical_number():
    materials = _current_2019()
    materials[0]['impl_date'] = '2026-12-25'
    text = '按 GB/T 22239 执行。'

    rows = A._check_superseded(text, materials)
    assert len(rows) == 1
    assert rows[0]['严重程度'] == '高'
    assert '未标注年代号' in rows[0]['不符合点']
    assert 'GB/T 22239—2019' in rows[0]['修改建议']
    assert '2026-12-25' not in rows[0]['修改建议']
    assert A._check_unverifiable_std(text, materials) == []


def test_old_year_warns_once_and_suggests_current_number_not_impl_date():
    materials = _current_2019()
    materials[0]['impl_date'] = '2026-12-25'
    text = '按 GB/T 22239—2008 执行。'

    assert A._check_superseded(text, materials) == []
    rows = A._check_unverifiable_std(text, materials)
    assert len(rows) == 1
    assert rows[0]['严重程度'] == '高'
    assert 'GB/T 22239—2019' in rows[0]['修改建议']
    assert '2026-12-25' not in rows[0]['修改建议']

    result = A.audit(text, materials, {'sections': [], 'constraints': []}, [], use_llm=False)
    all_rows = result['rows']
    version_rows = [r for r in all_rows if '改用现行有效版本' in r.get('修改建议', '')]
    assert len(version_rows) == 1


def test_correct_and_missing_standards_in_same_text():
    materials = _current_2019()
    text = '依据 GB/T 22239—2019 执行。\n另参考 GB/T 22239。'

    rows = A._check_superseded(text, materials)
    assert len(rows) == 1
    assert rows[0]['原文片段'] == '另参考 GB/T 22239。'
