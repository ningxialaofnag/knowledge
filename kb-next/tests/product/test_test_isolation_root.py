"""B-28：pytest 的 LANGBOT_DATA_ROOT 必须落在测试临时根内。"""
from __future__ import annotations

import os
from pathlib import Path


def test_langbot_data_root_is_under_test_root():
    root = Path(os.environ['KB_TEST_ROOT']).resolve()
    langbot = Path(os.environ['LANGBOT_DATA_ROOT']).resolve()
    assert root in langbot.parents
    assert langbot.exists()
