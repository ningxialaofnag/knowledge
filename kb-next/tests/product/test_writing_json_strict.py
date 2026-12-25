from __future__ import annotations

import json

import pytest

from kb_core.writing import workflows as W
from langbot.pkg.product.writing import (
    _final_rows,
    _issue_rows_checked,
    _parse_json_object,
    _severity,
)


def _issue_payload(loc: str, severity: str = 'high') -> dict:
    return {'issues': [{
        'loc': loc, 'problem': '问题-' + loc, 'severity': severity, 'fix': '改法',
    }]}


def test_review_json_ignores_echoed_object_and_uses_final_answer():
    response = (
        '正文回显：' + json.dumps(_issue_payload('echo', 'low'), ensure_ascii=False)
        + '\n最终答案：' + json.dumps(_issue_payload('real', 'high'), ensure_ascii=False)
    )
    rows, error = _issue_rows_checked(response)
    assert error == ''
    assert [row['loc'] for row in rows] == ['real']
    assert rows[0]['severity'] == 'high'


def test_final_json_ignores_echoed_object_and_uses_final_answer():
    response = (
        '正文回显：' + json.dumps({
            'items': [{'name': 'echo', 'verdict': 'fail', 'note': '旧'}],
            'verdict': 'needs_revision',
        }, ensure_ascii=False)
        + '\n最终答案：' + json.dumps({
            'items': [{'name': 'real', 'verdict': 'pass', 'note': '新'}],
            'verdict': 'pass',
        }, ensure_ascii=False)
    )
    items, verdict, error = _final_rows(response)
    assert error is None
    assert verdict == 'pass'
    assert [item['name'] for item in items] == ['real']


@pytest.mark.parametrize(
    ('raw', 'expected'),
    [
        ('critical', 'blocker'), ('P0', 'blocker'), ('严重', 'blocker'),
        ('blocker', 'blocker'), ('高', 'high'), ('high', 'high'),
        ('中', 'medium'), ('medium', 'medium'), ('低', 'low'), ('low', 'low'),
    ],
)
def test_review_severity_normalizes_aliases(raw, expected):
    rows, error = _issue_rows_checked(json.dumps(_issue_payload('x', raw), ensure_ascii=False))
    assert error == ''
    assert rows[0]['severity'] == expected


@pytest.mark.parametrize('raw', ['未知等级', '', 'P9'])
def test_unknown_severity_fails_closed_to_blocker(raw):
    assert _severity(raw) == 'blocker'
    payload = _issue_payload('x', raw)
    rows, error = _issue_rows_checked(json.dumps(payload, ensure_ascii=False))
    assert error == ''
    assert rows[0]['severity'] == 'blocker'
    gate = W.review_gate(rows, [], '正文。')
    assert gate['pass'] is False


def test_missing_severity_fails_closed_to_blocker():
    response = json.dumps({'issues': [{
        'loc': 'x', 'problem': '问题', 'fix': '改法',
    }]}, ensure_ascii=False)
    rows, error = _issue_rows_checked(response)
    assert error == ''
    assert rows[0]['severity'] == 'blocker'
    assert W.review_gate(rows, [], '正文。')['pass'] is False


def test_parser_prefers_fenced_final_object_and_keeps_old_legal_format():
    fenced = '里有坏花括号 {不是 JSON}\n```json\n' + json.dumps(
        _issue_payload('fenced', 'high'), ensure_ascii=False
    ) + '\n```\n结束。'
    parsed = _parse_json_object(fenced)
    assert isinstance(parsed, dict)
    rows, error = _issue_rows_checked(fenced)
    assert error == ''
    assert rows[0]['loc'] == 'fenced'
