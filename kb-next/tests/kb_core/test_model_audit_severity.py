from __future__ import annotations

import json

import pytest

from kb_core.writing import agents as AG
from kb_core.writing import audit as A


@pytest.mark.parametrize(
    ('raw', 'expected'),
    [
        ('高', '高'), ('high', '高'), ('blocker', '高'), ('critical', '高'),
        ('P0', '高'), ('严重', '高'),
        ('中', '中'), ('medium', '中'), ('moderate', '中'),
        ('低', '低'), ('low', '低'), ('minor', '低'),
    ],
)
def test_model_severity_aliases_are_normalized(raw, expected):
    row = A._model_row({
        '原文片段': '某句', '规范原文': '某条规范', '不符合点': '措辞问题',
        '修改建议': '调整措辞', '来源库': '内部私有库', '严重程度': raw,
    })
    assert row['严重程度'] == expected


def test_unknown_or_missing_severity_fails_closed_to_high():
    for raw in ('未知', '', None):
        row = A._model_row({
            '原文片段': '某句', '规范原文': '某条规范', '不符合点': '一般问题',
            '修改建议': '调整', '严重程度': raw,
        })
        assert row['严重程度'] == '高'


def test_forced_omission_marked_medium_still_blocks_final_gate():
    row = A._model_row({
        '原文片段': '年度工作安排',
        '规范原文': '系统应当每年至少开展一次等级测评。',
        '不符合点': '漏写年度等级测评的强制性要求',
        '修改建议': '补写每年至少一次等级测评。',
        '严重程度': '中',
        '类型': '强制遗漏',
    })
    assert row['严重程度'] == '高'

    items = AG._det_items(
        '年度工作安排。', {'sections': []}, {'rows': [row]}
    )
    det_high = next(item for item in items if item['id'] == 'det-high')
    assert det_high['verdict'] == 'fail'


def test_forced_omission_inferred_from_normative_source_blocks():
    row = A._model_row({
        '原文片段': '年度工作安排',
        '规范原文': '系统必须每年至少开展一次等级测评。',
        '不符合点': '未写到年度测评要求',
        '修改建议': '补写年度测评。',
        '严重程度': '低',
    })
    assert row['严重程度'] == '高'


def test_legitimate_medium_and_low_items_are_not_escalated():
    rows = [
        A._model_row({
            '原文片段': '标题', '规范原文': '标题宜简洁',
            '不符合点': '标题略长，建议精简', '修改建议': '压缩标题',
            '严重程度': '中', '类型': '其他',
        }),
        A._model_row({
            '原文片段': '结语', '规范原文': '结语宜简短',
            '不符合点': '结语可更简洁', '修改建议': '精简结语',
            '严重程度': '低', '类型': '其他',
        }),
    ]
    assert [row['严重程度'] for row in rows] == ['中', '低']

    items = AG._det_items('正文。', {'sections': []}, {'rows': rows})
    det_high = next(item for item in items if item['id'] == 'det-high')
    assert det_high['verdict'] == 'pass'


def test_core_llm_rows_keeps_model_severity_not_always_medium(monkeypatch):
    payload = json.dumps([
        {
            '原文片段': 'A', '规范原文': '必须做A', '不符合点': '未写必须做A',
            '修改建议': '补A', '严重程度': '高', '类型': '强制遗漏',
        },
        {
            '原文片段': 'B', '规范原文': 'B宜清楚', '不符合点': 'B措辞略绕',
            '修改建议': '改顺', '严重程度': '低', '类型': '其他',
        },
    ], ensure_ascii=False)
    seen = []

    def fake_chat(*args, **kwargs):
        seen.append((args, kwargs))
        return payload

    monkeypatch.setattr(A.model_port, 'chat', fake_chat)
    rows = A._llm_rows('草稿', [{'text': '必须做A。B宜清楚。'}])

    assert [row['严重程度'] for row in rows] == ['高', '低']
    assert seen
