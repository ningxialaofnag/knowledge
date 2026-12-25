from __future__ import annotations

from kb_core.writing import draft as D


def test_ordinary_fabricated_claim_is_marked():
    text = '系统采用国密算法加密存储，由信息中心负责日常运维。'
    materials = [{'text': '本单位采用自主架构。'}]

    marked, unsupported = D.mark_unsupported(text, materials)

    assert D.MARK in marked
    assert len(unsupported) == 1
    assert unsupported[0]['sentence'].endswith(D.MARK)
    assert '依据' in unsupported[0]['reason']
    assert unsupported[0]['kind'] == 'ungrounded'

    paraphrased, extra = D.mark_unsupported(
        '本单位采用自主架构。', materials
    )
    assert D.MARK not in paraphrased
    assert extra == []


def test_ref_stripping_does_not_swallow_plain_text_numbers():
    kept = D._strip_refs('系统 A/BC架构承载1000台设备。')
    assert 'A/BC架构' in kept
    assert '1000' in kept

    cleaned = D._strip_refs(
        '依据 /Users/kevin/docs/2026-12-06.md 与 2026-12-06，系统承载1000台设备。'
    )
    assert '/Users' not in cleaned
    assert '2026-12-06' not in cleaned
    assert '1000' in cleaned
    assert 'system' not in cleaned.lower()

    removed_date = D._strip_refs('依据2026-12-06记录，运行正常。')
    assert '2026-12-06' not in removed_date
    assert '运行正常' in removed_date


def test_grounded_claim_with_material_terms_passes():
    materials = [{
        'text': '主送各生产单位。定于2026年12月22日上午9:00在办公楼三楼会议室举办培训。'
                '请于2026年12月20日前报送名单。联系人：张工；联系电话：020-12345678。'
    }]
    text = '一、培训时间地点：2026年12月22日上午9:00，办公楼三楼会议室。'

    marked, unsupported = D.mark_unsupported(text, materials)
    assert marked == text
    assert unsupported == []


def test_removed_stale_mark_is_recomputed():
    material = [{'text': '本单位采用自主架构。'}]
    grounded_with_old_mark = '本单位采用自主架构。' + D.MARK

    marked, unsupported = D.mark_unsupported(grounded_with_old_mark, material)

    assert marked == '本单位采用自主架构。'
    assert unsupported == []


def test_headings_and_short_directives_are_not_claims():
    marked, unsupported = D.mark_unsupported(
        '【小节】通知缘由\n请按时参加。', [{'text': '定于本周举办培训。'}]
    )
    assert D.MARK not in marked
    assert unsupported == []
