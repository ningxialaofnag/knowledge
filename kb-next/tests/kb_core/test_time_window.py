from __future__ import annotations

from pathlib import Path

from kb_core.writing import convfetch as CF
from kb_core.writing import draft as D
from kb_core.writing import pack as P
from kb_core.writing import router as R


def _m(title: str, **extra) -> dict:
    item = {
        'lib': R.LIB_INTERNAL,
        'title': title,
        'source': title + '.md',
        'anchor': '#chunk=0',
        'text': title + ' 的正文',
    }
    item.update(extra)
    return item


def test_date_prefers_structured_date_then_impl_date():
    assert R._date_of(_m(
        title='2024-01-02', source='docs/2024-01-01/a.md',
        date='2026-12-06', impl_date='2026-12-07',
    )) == '2026-12-06'
    assert R._date_of(_m(
        title='2024-01-02', source='standards/2024-01-01/a.pdf',
        impl_date='2026-12-07',
    )) == '2026-12-07'
    assert R._date_of(_m('dated', source='docs/2026-12-05/a.md')) == '2026-12-05'


def test_time_window_is_strict_by_default():
    inside = _m('inside', date='2026-12-06')
    before = _m('before', date='2026-12-01')
    after = _m('after', date='2026-12-10')
    undated = _m('undated')
    submitted = _m('submitted', source='（用户提交）', anchor='#submitted')
    win = {'label': '2026-12-06 至 2026-12-07', 'since': '2026-12-06', 'until': '2026-12-07'}

    kept = R._apply_time_window([inside, before, after, undated, submitted], win)

    assert [item['title'] for item in kept] == ['inside', 'submitted']
    assert not any(item.get('out_of_window') for item in kept)
    assert win['in_window'] == 1
    assert win['submitted'] == 1
    assert win['topped_up'] == 0
    assert win['dropped'] == 2
    assert win['undated_dropped'] == 1


def test_explicit_min_keep_tops_up_outside_material_and_marks_it():
    inside = _m('inside', date='2026-12-06')
    outside = _m('outside', date='2026-12-08')
    submitted = _m('submitted', source='（用户提交）', anchor='#submitted')
    win = {'since': '2026-12-06', 'until': '2026-12-07', 'min_keep': 2}

    kept = R._apply_time_window([inside, outside, submitted], win, min_keep=2)

    assert [item['title'] for item in kept] == ['inside', 'outside', 'submitted']
    assert kept[1].get('out_of_window') is True
    assert kept[0].get('out_of_window') is None
    assert win['in_window'] == 1
    assert win['topped_up'] == 1
    assert win['fallback'] is True


def test_material_prompt_marks_out_of_window_material():
    normal = _m('inside', date='2026-12-06')
    outside = _m('outside', date='2026-12-08', out_of_window=True)

    block = D._materials_block([normal, outside])

    assert '区间外补料' in block
    assert '不得当作所选时间窗内的事实' in block
    assert block.count('区间外补料') == 1


def test_pack_materials_conv_fallback_never_claims_no_outside(tmp_path: Path):
    material = _m('outside', date='2026-12-08', out_of_window=True)
    spec = {'time_window': {
        'mode': 'conv', 'source': '对话/豆包', 'available': 0, 'docs': 0,
        'kept': 0, 'topped_up': 1, 'fallback': True,
    }}
    path = P._materials_md(
        [material], {'libs_used': [R.LIB_INTERNAL], 'libs_disabled': []},
        str(tmp_path), spec,
    )
    text = Path(path).read_text(encoding='utf-8')

    assert '未使用区间外素材' not in text
    assert '区间外补料 1 条' in text
    assert '不得当作时间窗内事实' in text
    assert '【区间外补料｜不得当作时间窗内事实】' in text


def test_pack_materials_strict_counts_and_no_match(tmp_path: Path):
    spec = {'time_window': {
        'since': '2026-12-06', 'until': '2026-12-07',
        'in_window': 1, 'submitted': 1, 'kept': 2, 'topped_up': 0,
        'dropped': 2, 'undated_dropped': 1,
    }}
    path = P._materials_md(
        [_m('inside', date='2026-12-06'), _m('submitted', source='（用户提交）', anchor='#submitted')],
        {'libs_used': [R.LIB_INTERNAL], 'libs_disabled': []}, str(tmp_path), spec,
    )
    text = Path(path).read_text(encoding='utf-8')
    assert '区间内命中 1 条' in text
    assert '用户提交 1 条' in text
    assert '区间外补足 0 条' in text
    assert '无日期 1 条未使用' in text

    empty = tmp_path / 'empty'
    empty.mkdir()
    conv_spec = {'time_window': {
        'mode': 'conv', 'source': '对话/豆包', 'available': 0, 'docs': 0,
        'kept': 0, 'topped_up': 0, 'fallback': False, 'no_match': True,
    }}
    empty_path = P._materials_md([], {'libs_used': [], 'libs_disabled': []}, str(empty), conv_spec)
    empty_text = Path(empty_path).read_text(encoding='utf-8')
    assert '区间内未取到可用素材' in empty_text
    assert '未使用区间外素材' not in empty_text


def test_route_conv_without_hits_is_strict_unless_min_keep_explicit(monkeypatch):
    win = {'since': '2026-12-06', 'until': '2026-12-07'}
    calls = []

    def nearest(*args, **kwargs):
        calls.append((args, kwargs))
        return [_m('outside', date='2026-12-08', out_of_window=True)]

    monkeypatch.setattr(CF, 'pick_source', lambda text: '对话/豆包')
    monkeypatch.setattr(CF, 'available', lambda *args: (0, 0))
    monkeypatch.setattr(CF, 'day_counts', lambda *args: [])
    monkeypatch.setattr(CF, 'full_text', lambda *args: '')
    monkeypatch.setattr(CF, 'fetch', lambda *args, **kwargs: [])
    monkeypatch.setattr(CF, 'nearest', nearest)

    res = R.route({
        'task_text': '用豆包这两天的对话写个方案',
        'time_window': win, 'keywords': [], 'sections': ['背景'],
    })
    assert res['materials'] == []
    assert calls == []
    assert win['kept'] == 0
    assert win['topped_up'] == 0
    assert win['fallback'] is False
    assert win['no_match'] is True

    res = R.route({
        'task_text': '用豆包这两天的对话写个方案',
        'time_window': {'since': '2026-12-06', 'until': '2026-12-07', 'min_keep': 3},
        'keywords': [], 'sections': ['背景'],
    })
    assert len(calls) == 1
    assert res['materials'][0]['out_of_window'] is True
    assert res['materials'][0]['title'] == 'outside'
