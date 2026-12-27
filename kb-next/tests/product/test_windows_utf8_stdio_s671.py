"""S-671：中文 Windows 的重定向 stdout 不能因 ✓ 等字符崩在 GBK。"""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import console  # noqa: E402


def test_gbk_pipe_is_reconfigured_to_utf8(monkeypatch):
    buf = io.BytesIO()
    stream = io.TextIOWrapper(buf, encoding='gbk', errors='strict')
    monkeypatch.setattr(sys, 'stdout', stream)

    console.use_utf8_stdio()
    print('✓ 知识中枢')
    stream.flush()

    assert stream.encoding.lower().replace('-', '') == 'utf8'
    # TextIOWrapper 在 Windows 上把 \n 写成 \r\n；这里只核对编码与字符，
    # 不把平台换行差异误判为 GBK 崩溃。
    assert buf.getvalue().replace(b'\r\n', b'\n') == '✓ 知识中枢\n'.encode('utf-8')


def test_none_stdio_is_ignored(monkeypatch):
    monkeypatch.setattr(sys, 'stdout', None)
    monkeypatch.setattr(sys, 'stderr', None)
    console.use_utf8_stdio()


def test_all_windows_entrypoints_switch_to_utf8_and_cmd_set_mode():
    win = ROOT / 'windows'
    for name in ('setup.py', 'autostart.py', 'uninstall.py'):
        text = (win / name).read_text(encoding='utf-8')
        assert 'use_utf8_stdio()' in text, name
    kbctl = (win / 'kbctl.py').read_text(encoding='utf-8')
    assert 'use_compatible_stdio()' in kbctl
    assert 'use_utf8_stdio()' not in kbctl
    for name in ('安装知识中枢.cmd', '启动知识中枢.cmd', '停止知识中枢.cmd',
                 '查看状态.cmd', '开机启动.cmd', '卸载知识中枢.cmd'):
        text = (win / name).read_text(encoding='utf-8')
        assert 'set "PYTHONUTF8=1"' in text, name
    build = (win / 'build_zip.py').read_text(encoding='utf-8')
    assert 'windows/console.py' in build


def test_compatible_stdio_keeps_gbk_for_old_updater(monkeypatch):
    buf = io.BytesIO()
    stream = io.TextIOWrapper(buf, encoding='gbk', errors='strict')
    monkeypatch.setattr(sys, 'stdout', stream)

    console.use_compatible_stdio()
    print('知识中枢')
    stream.flush()

    assert buf.getvalue().replace(b'\r\n', b'\n') == '知识中枢\n'.encode('gbk')
    assert not buf.getvalue().startswith(b'\xef\xbb\xbf')
