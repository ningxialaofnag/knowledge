"""S-682：Windows .cmd 必须使用 CRLF；LF-only 在 11 实机当前用户会话启动失败。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_all_windows_batch_files_are_crlf_and_archived_as_crlf():
    files = sorted((ROOT / 'windows').glob('*.cmd'))
    assert len(files) == 6
    for path in files:
        data = path.read_bytes()
        assert b'\r\n' in data, path.name
        assert data.replace(b'\r\n', b'').find(b'\n') == -1, path.name
    attrs = (ROOT / '.gitattributes').read_text(encoding='utf-8')
    assert '*.cmd text eol=crlf' in attrs
