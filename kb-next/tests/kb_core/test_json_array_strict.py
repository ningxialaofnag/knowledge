from __future__ import annotations

from kb_core.writing import audit as A


def test_json_array_parser_ignores_echo_and_uses_final_answer():
    text = '正文回显：["旧问题"]\n最终答案：["真正问题"]'
    data, error = A._json_array_checked(text)
    assert error == ''
    assert data == ['真正问题']

    fenced = '说明里出现坏括号 [not-json]\n```json\n["正确问题"]\n```'
    data, error = A._json_array_checked(fenced)
    assert error == ''
    assert data == ['正确问题']


def test_json_array_parser_accepts_empty_array_but_rejects_bad_json():
    data, error = A._json_array_checked('[]')
    assert data == [] and error == ''

    data, error = A._json_array_checked('{"not":"array"}')
    assert data is None
    assert 'JSON' in error
