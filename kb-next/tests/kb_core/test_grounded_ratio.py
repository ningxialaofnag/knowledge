from __future__ import annotations

from kb_core.writing import agents as AG
from kb_core.writing import workflows as W

TEXT = '第一句正确。第二句正确。第三句有依据。第四句正确。'


def _grounded_check(gate: dict) -> dict:
    return next(check for check in gate['checks'] if check['id'] == 'grounded')


def test_draft_gate_ratio_uses_sentences_not_characters():
    gate = W.draft_gate(TEXT, {'sections': []}, unsupported=2)
    check = _grounded_check(gate)

    assert check['ok'] is False
    assert '实际 50%' in check['name']
    assert gate['pass'] is True
    assert gate['warns']

    below = W.draft_gate(TEXT, {'sections': []}, unsupported=1)
    below_check = _grounded_check(below)
    assert below_check['ok'] is True
    assert '实际 25%' in below_check['name']
    assert below['warns'] == []


def test_final_det_items_passes_real_ungrounded_count_to_ratio():
    gate = W.draft_gate(TEXT, {'sections': []}, unsupported=2)
    assert gate['warns']
    assert _grounded_check(gate)['ok'] is False

    items = AG._det_items(
        TEXT, {'sections': []}, {'rows': [], 'ungrounded': 2}
    )
    grounded = next(item for item in items if item['id'] == 'det-grounded')
    assert '实际 50%' in grounded['name']
    assert grounded['verdict'] == 'warn'

    ok_items = AG._det_items(
        TEXT, {'sections': []}, {'rows': [], 'ungrounded': 1}
    )
    ok_grounded = next(item for item in ok_items if item['id'] == 'det-grounded')
    assert '实际 25%' in ok_grounded['name']
    assert ok_grounded['verdict'] == 'pass'
