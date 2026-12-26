"""S-681：Windows 默认端口被其它程序占用时自动选空闲端口并读回。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import kbctl  # noqa: E402


def _env(tmp_path):
    return {
        'APPDATA': str(tmp_path / 'roaming'),
        'PATH': os.environ.get('PATH', ''),
        'KB_KNOWLEDGE_ROOT': str(tmp_path / '知识根'),
    }


def _base(tmp_path):
    base = tmp_path / 'app'
    base.mkdir(exist_ok=True)
    return base


def test_choose_free_ports_skips_busy_defaults_and_keeps_unique():
    busy = {8765, 8766}
    ports = kbctl.choose_free_ports(lambda port: port not in busy)

    assert ports['http'] == 8767
    assert ports['legacy'] == 8770
    assert ports['api'] == 8768
    assert ports['agent'] == 8771
    assert len(set(ports.values())) == 4


def test_prepare_ports_saves_choice_and_load_ports_reads_it(tmp_path):
    env = _env(tmp_path)
    base = _base(tmp_path)

    env2, layout = kbctl.prepare_ports(
        str(base), env, is_free=lambda port: port != 8765)

    assert layout['ports'] == {'http': 8766, 'legacy': 8770, 'api': 8767, 'agent': 8771}
    assert env2['KB_HTTP_PORT'] == '8766'
    state = json.loads((tmp_path / 'roaming' / '知识中枢' / '服务端口.json').read_text(
        encoding='utf-8'))
    assert state['ports'] == layout['ports']

    env_loaded, layout_loaded = kbctl.load_ports(str(base), env)
    assert layout_loaded['ports'] == layout['ports']
    assert env_loaded['KB_HTTP_PORT'] == '8766'

    # build_env/setup 的纯函数契约不变：不传状态时不碰默认端口以外的值。
    _, plain = kbctl.build_env(str(base), env)
    assert plain['ports'] == kbctl.DEFAULT_PORTS


def test_prepare_ports_reuses_saved_ports_when_our_service_is_running(tmp_path):
    env = _env(tmp_path)
    base = _base(tmp_path)
    ports = {'http': 8801, 'legacy': 8802, 'api': 8803, 'agent': 8804}
    kbctl._write_port_state(env, ports)

    env2, layout = kbctl.prepare_ports(
        str(base), env,
        is_free=lambda port: False,
        pid_finder=lambda spec: True,
    )

    assert layout['ports'] == ports
    assert env2['KB_HTTP_PORT'] == '8801'


def test_prepare_ports_discards_stale_state_when_nothing_runs(tmp_path):
    env = _env(tmp_path)
    base = _base(tmp_path)
    old = {'http': 8801, 'legacy': 8802, 'api': 8803, 'agent': 8804}
    kbctl._write_port_state(env, old)

    _, layout = kbctl.prepare_ports(
        str(base), env,
        is_free=lambda port: port != 8765,
        pid_finder=lambda spec: False,
    )

    assert layout['ports'] == {'http': 8766, 'legacy': 8770, 'api': 8767, 'agent': 8771}
    assert layout['ports'] != old


def test_prepare_ports_never_overrides_explicit_override(tmp_path):
    env = _env(tmp_path)
    env['KB_HTTP_PORT'] = '9911'
    base = _base(tmp_path)

    env2, layout = kbctl.prepare_ports(
        str(base), env, is_free=lambda port: False, pid_finder=lambda spec: True)

    assert env2['KB_HTTP_PORT'] == '9911'
    assert layout['ports']['http'] == 9911
    assert not (tmp_path / 'roaming' / '知识中枢' / '服务端口.json').exists()


def test_windows_entry_points_use_port_state_not_hardcoded_8765():
    signposts = (ROOT / 'windows' / 'setup.py').read_text(encoding='utf-8')
    shell = (ROOT / 'windows' / 'kbshell.py').read_text(encoding='utf-8')
    uninstall = (ROOT / 'windows' / 'uninstall.py').read_text(encoding='utf-8')
    kbctl_src = (ROOT / 'windows' / 'kbctl.py').read_text(encoding='utf-8')

    assert 'kbctl.load_ports' in signposts
    assert 'kbctl.prepare_ports' in shell
    assert 'kbctl.load_ports' in uninstall
    assert "if ns.cmd in ('start', 'restart'):" in kbctl_src
    assert 'prepare_ports(BASE)' in kbctl_src
    assert 'load_ports(BASE)' in kbctl_src
