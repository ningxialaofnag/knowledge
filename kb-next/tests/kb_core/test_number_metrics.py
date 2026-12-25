from __future__ import annotations

from kb_core.writing import audit as A
from kb_core.writing import router as R


def _materials(*texts: str) -> list[dict]:
    return [
        {
            'lib': R.LIB_INTERNAL,
            'title': f'材料{i}',
            'source': f'材料{i}.md',
            'anchor': f'#chunk={i}',
            'text': text,
        }
        for i, text in enumerate(texts, 1)
    ]


def test_merged_facts_from_separate_material_sentences_pass():
    materials = _materials('项目A的经费预算为500万元。项目B的工期为30天。')
    text = '项目A的经费预算为500万元，项目B的工期为30天。'

    assert A._check_numbers(text, materials) == []


def test_real_metric_mismatch_is_still_high():
    materials = _materials('项目A的经费预算为500万元。项目B的工期为30天。')
    text = '项目A的经费预算为300万元，项目B的工期为30天。'

    rows = A._check_numbers(text, materials)

    assert len(rows) == 1
    assert rows[0]['严重程度'] == '高'
    assert '300' in rows[0]['不符合点']
    assert '不一致' in rows[0]['不符合点']


def test_same_metric_across_multiple_material_sentences_passes():
    materials = _materials(
        '项目A的经费预算为500万元。',
        '项目B的经费预算为300万元。',
    )
    text = '项目A的经费预算为500万元，项目B的经费预算为300万元。'

    assert A._check_numbers(text, materials) == []


def test_swapped_metric_values_are_caught():
    materials = _materials('项目A的经费预算为500万元。项目B的工期为30天。')
    text = '项目A的经费预算为30万元，项目B的工期为500天。'

    rows = A._check_numbers(text, materials)

    assert rows
    assert all(row['严重程度'] == '高' for row in rows)
    assert any('30' in row['不符合点'] for row in rows)
    assert any('500' in row['不符合点'] for row in rows)


def test_non_metric_number_found_anywhere_in_material_passes():
    materials = _materials('验证批次共 2026 项。', '系统承载 1000 台设备。')
    text = '系统承载1000台设备。'
    assert A._check_numbers(text, materials) == []

    bad = A._check_numbers('系统承载2000台设备。', materials)
    assert bad
    assert '2000' in bad[0]['不符合点']
