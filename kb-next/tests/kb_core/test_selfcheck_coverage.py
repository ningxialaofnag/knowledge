from __future__ import annotations

import json

from kb_core.writing import audit as A


def _material_row(fragment: str) -> str:
    return json.dumps([{
        '原文片段': fragment, '规范原文': '素材依据',
        '不符合点': '尾部内容未写到', '修改建议': '补写尾部',
        '严重程度': '低', '类型': '其他',
    }], ensure_ascii=False)


def test_long_draft_tail_is_checked_and_coverage_ranges_are_recorded(monkeypatch):
    prefix = 'A' * 7000
    text = prefix + 'TAIL_CLAIM'
    prompts = []

    def fake_chat(*args, **kwargs):
        prompt = args[0][-1]['content']
        prompts.append(prompt)
        return _material_row('TAIL_CLAIM') if 'TAIL_CLAIM' in prompt else '[]'

    monkeypatch.setattr(A.model_port, 'chat', fake_chat)
    result = A.audit(
        text, [{'text': '素材依据'}],
        {'sections': [], 'constraints': []}, [], use_llm=True,
    )

    assert len(prompts) == 2
    assert any(row.get('原文片段') == 'TAIL_CLAIM' for row in result['rows'])
    assert result['model_checked'] is True
    assert result['model_status'] == 'checked'
    assert result['model_attempts'] == 2
    coverage = result['model_coverage']
    assert coverage['text_ranges'] == [[0, 7000], [7000, len(text)]]
    assert coverage['covered_text_ranges'] == [[0, 7000], [7000, len(text)]]
    assert coverage['covered_text_chars'] == len(text)
    assert coverage['truncated'] is False


def test_long_material_tail_is_checked_not_only_first_7000(monkeypatch):
    text = '正文'
    materials = [{'text': 'M' * 8000 + 'MATERIAL_TAIL'}]
    prompts = []

    def fake_chat(*args, **kwargs):
        prompt = args[0][-1]['content']
        prompts.append(prompt)
        return _material_row('正文') if 'MATERIAL_TAIL' in prompt else '[]'

    monkeypatch.setattr(A.model_port, 'chat', fake_chat)
    result = A.audit(
        text, materials, {'sections': [], 'constraints': []}, [], use_llm=True,
    )

    assert len(prompts) >= 2
    assert any('MATERIAL_TAIL' in prompt for prompt in prompts)
    assert result['model_checked'] is True
    coverage = result['model_coverage']
    assert coverage['covered_material_chars'] == coverage['material_chars']
    assert coverage['material_ranges'][-1][1] == coverage['material_chars']


def test_model_failure_is_not_reported_as_checked(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError('model down')

    monkeypatch.setattr(A.model_port, 'chat', fail)
    result = A.audit(
        '短文。', [{'text': '素材'}],
        {'sections': [], 'constraints': []}, [], use_llm=True,
    )

    assert result['model_checked'] is False
    assert result['model_status'] == 'failed'
    assert result['model_attempts'] == 1
    assert result['model_errors']
    assert 'model down' in result['model_errors'][0]['error']
    assert result['model_coverage']['covered_text_chars'] == 0
    assert result['model_coverage']['truncated'] is True


def test_bad_json_is_not_the_same_as_checked_clean(monkeypatch):
    monkeypatch.setattr(A.model_port, 'chat', lambda *args, **kwargs: 'not a json')
    bad = A.audit(
        '短文。', [{'text': '素材'}],
        {'sections': [], 'constraints': []}, [], use_llm=True,
    )
    assert bad['model_checked'] is False
    assert bad['model_status'] == 'failed'
    assert bad['model_errors']
    assert 'JSON' in bad['model_errors'][0]['error']

    monkeypatch.setattr(A.model_port, 'chat', lambda *args, **kwargs: '[]')
    clean = A.audit(
        '短文。', [{'text': '素材'}],
        {'sections': [], 'constraints': []}, [], use_llm=True,
    )
    assert clean['model_checked'] is True
    assert clean['model_status'] == 'checked'
    assert clean['model_attempts'] == 1
    assert clean['model_errors'] == []
