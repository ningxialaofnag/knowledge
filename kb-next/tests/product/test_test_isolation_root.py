"""B-28：pytest 的 LANGBOT_DATA_ROOT 必须指向测试临时目录，不能落进生产仓库。"""
from __future__ import annotations

import os
from pathlib import Path


def test_langbot_data_root_is_not_production():
    repo = Path(__file__).resolve().parents[2]
    langbot = Path(os.environ['LANGBOT_DATA_ROOT']).resolve()
    root = Path(os.environ['KB_TEST_ROOT']).resolve()
    # 其它用例可能切到自己的 pytest 临时目录，但绝不能落在生产仓库内。
    assert repo not in langbot.parents, langbot
    assert root in langbot.parents or 'pytest' in str(langbot), langbot
