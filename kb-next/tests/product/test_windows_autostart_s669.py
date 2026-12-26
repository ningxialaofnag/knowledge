"""S-669：Windows 当前用户登录启动项（只写知识中枢自己的 Run 值）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import autostart  # noqa: E402


class FakeWinreg:
    HKEY_CURRENT_USER = 'HKCU'
    KEY_READ = 1
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self):
        self.values = {}
        self.closed = 0
        self.opened_access = []

    def OpenKey(self, root, path, reserved, access):  # noqa: N802
        self.opened_access.append((root, path, access))
        return self

    def CreateKeyEx(self, root, path, reserved, access):  # noqa: N802
        self.opened_access.append((root, path, access))
        return self

    def QueryValueEx(self, key, name):  # noqa: N802
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):  # noqa: N802
        assert kind == self.REG_SZ
        self.values[name] = value

    def DeleteValue(self, key, name):  # noqa: N802
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]

    def CloseKey(self, key):  # noqa: N802
        self.closed += 1


def layout_with(tmp_path, *, pythonw=True):
    venv = tmp_path / 'runtime' / 'venv'
    scripts = venv / 'Scripts'
    scripts.mkdir(parents=True)
    py = scripts / 'python.exe'
    py.write_bytes(b'')
    if pythonw:
        (scripts / 'pythonw.exe').write_bytes(b'')
    return {'venv': venv, 'venv_python': py}


def test_run_value_roundtrip_and_only_ours_is_deleted(tmp_path):
    base = tmp_path / '知识 中枢'
    (base / 'windows').mkdir(parents=True)
    layout = layout_with(tmp_path)
    fake = FakeWinreg()
    fake.values['别人的程序'] = '"other.exe"'
    fake.values[autostart.APP_NAME] = 'old'

    written = autostart.set_enabled(base, layout, True, winreg_module=fake)

    assert 'pythonw.exe' in written
    assert str(base / 'windows' / 'kbctl.py') in written
    assert written.endswith(' start')
    assert autostart.is_enabled(base, layout, winreg_module=fake) is True
    assert autostart.query(base, layout, winreg_module=fake) == written
    assert fake.values['别人的程序'] == '"other.exe"'
    assert any(path == autostart.RUN_KEY for _, path, _ in fake.opened_access)

    assert autostart.set_enabled(base, layout, False, winreg_module=fake) == ''
    assert autostart.is_enabled(base, layout, winreg_module=fake) is False
    assert fake.values['别人的程序'] == '"other.exe"'
    # 删除不存在的值也应当成功。
    assert autostart.set_enabled(base, layout, False, winreg_module=fake) == ''


def test_command_uses_pythonw_when_present_and_falls_back(tmp_path):
    base = tmp_path / 'app'
    (base / 'windows').mkdir(parents=True)
    layout = layout_with(tmp_path, pythonw=True)
    assert str(layout['venv'] / 'Scripts' / 'pythonw.exe') in autostart.command(base, layout)

    (layout['venv'] / 'Scripts' / 'pythonw.exe').unlink()
    assert str(layout['venv_python']) in autostart.command(base, layout)


def test_query_is_empty_when_value_missing(tmp_path):
    fake = FakeWinreg()
    base = tmp_path / 'app'
    (base / 'windows').mkdir(parents=True)
    layout = layout_with(tmp_path)
    assert autostart.query(base, layout, winreg_module=fake) == ''
    assert autostart.is_enabled(base, layout, winreg_module=fake) is False


def test_autostart_cmd_and_installer_expose_the_switch():
    win = ROOT / 'windows'
    cmd = (win / '开机启动.cmd').read_text(encoding='utf-8')
    setup_text = (win / 'setup.py').read_text(encoding='utf-8')
    assert 'windows\\autostart.py' in cmd
    assert 'runtime\\venv\\Scripts\\python.exe' in cmd
    assert '--autostart' in setup_text
    assert '--no-autostart' in setup_text
    assert 'set_login_autostart' in setup_text
