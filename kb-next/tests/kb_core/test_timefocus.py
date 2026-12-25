from __future__ import annotations

import datetime

from kb_core.writing import timefocus


def test_explicit_cross_year_iso_range_keeps_both_years():
    got = timefocus.detect('2026-12-30 至 2027-01-02', today=datetime.date(2026, 12, 25))
    assert got == {
        'label': '2026-12-30 至 2027-01-02',
        'since': '2026-12-30',
        'until': '2027-01-02',
    }


def test_explicit_cross_year_iso_range_accepts_chinese_separators():
    got = timefocus.detect('2026年12月30日至2027年1月2日', today=datetime.date(2026, 12, 25))
    assert got is not None
    assert got['since'] == '2026-12-30'
    assert got['until'] == '2027-01-02'


def test_reversed_explicit_iso_range_is_rejected_not_collapsed():
    assert timefocus.detect('2027-01-02 至 2026-12-30') is None
    assert timefocus.detect('2026-12-30 至 2026-12-01') is None
    assert timefocus.detect('2026-12-30 至 1月2日') is None


def test_same_year_iso_range_and_invalid_dates():
    got = timefocus.detect('2026-12-05 到 2026-12-07')
    assert got is not None
    assert got['since'] == '2026-12-05'
    assert got['until'] == '2026-12-07'
    assert timefocus.detect('2026-02-30 至 2026-03-01') is None
