from __future__ import annotations

from langbot.pkg.product.writing import _brief


def test_writer_brief_marks_out_of_window_material():
    materials = [{
        'lib': '内部私有库',
        'title': '区间外旧对话',
        'source': '对话/豆包/2026-12-01.md',
        'anchor': '#chunk=0',
        'text': '这是时间窗外的旧内容',
        'date': '2026-12-01',
        'out_of_window': True,
    }]

    prompt = _brief(
        {'task_text': '用最近两天的对话写方案', 'sections': ['背景']},
        {'name': '通用写作'},
        materials,
    )

    assert '区间外旧对话' in prompt
    assert '【区间外补料｜不得当作所选时间窗内的事实】' in prompt
