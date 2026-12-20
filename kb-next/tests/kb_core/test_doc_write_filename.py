"""doc_write 的文件名日期剥离只认像公历日期的尾部，不误删随机数字后缀。"""

from __future__ import annotations

from kb_core.tools import doc_write as doc_write_module


def test_tail_date_strip_only_plausible_dates() -> None:
    pattern = doc_write_module._TAIL_DATE_RE
    assert pattern.sub('', 'host-tool-real-04037880') == 'host-tool-real-04037880'
    assert pattern.sub('', '通知_20261205') == '通知'
    assert pattern.sub('', '通知_20261205_172606') == '通知'
