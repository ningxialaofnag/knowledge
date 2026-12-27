"""S-661：Windows 本地服务入口与自动升级重启入口（代码层）。

不启动真实 Windows 进程：验证环境映射、四个服务的启动契约、无效知识根拒绝
启动，以及 self_update 在 Windows 上不会误走 mac/kbctl 的 bash 脚本。
"""
from __future__ import annotations

import os
import socket
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import kbctl  # noqa: E402


def _win_env(appdata, **extra):
    env = {'APPDATA': str(appdata), 'PATH': os.environ.get('PATH', '')}
    # 真实 Windows 上 Python 的 socket 初始化还依赖系统目录环境变量；少了它
    # 会让假服务的 socket() 报 WinError 10106，测试看起来像 kbctl 启动失败。
    for key in ('SYSTEMROOT', 'SystemRoot', 'WINDIR'):
        if os.environ.get(key):
            env[key] = os.environ[key]
    env.update(extra)
    return env


def test_windows_kbctl_maps_root_pointer_and_runtime_pythons(tmp_path):
    base = tmp_path / 'app'
    for rel in ('runtime/venv/Scripts/python.exe',
                'runtime/agent-venv/Scripts/python.exe'):
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'')
    root = tmp_path / '知识根'
    root.mkdir()
    appdata = tmp_path / 'roaming'
    app_pointer_dir = appdata / '知识中枢'
    app_pointer_dir.mkdir(parents=True)
    pointer = app_pointer_dir / '知识存储位置.txt'
    pointer.write_text(str(root) + '\n', encoding='utf-8')

    env, layout = kbctl.build_env(str(base), _win_env(appdata, PYTHONPATH='old-path'))

    assert layout['root'] == os.path.realpath(str(root))
    assert layout['pointer'] == str(pointer)
    assert layout['python'] == str(base / 'runtime/venv/Scripts/python.exe')
    assert layout['agent_python'] == str(base / 'runtime/agent-venv/Scripts/python.exe')
    assert layout['log_dir'] == layout['root'] + os.sep + '日志'
    assert layout['ports'] == {'http': 8765, 'legacy': 8770, 'api': 8766, 'agent': 8771}
    assert env['KB_STORAGE_ROOT_FILE'] == str(pointer)
    assert env['KB_DATA_DIR'] == layout['root'] + os.sep + '系统数据'
    assert env['KB_SOURCES_DIR'] == layout['root'] + os.sep + '原件库'
    assert env['KB_WORKDOCS_DIR'] == layout['root'] + os.sep + '原件库' + os.sep + '我的文档'
    assert env['KB_DIRSYNC_IN_APP'] == '0'
    assert env['KB_WORKBUDDY_LIVE'] == '1'
    assert env['KB_COMPILE_KICK_WATCH'] == '1'
    assert env['RAG_HOST'] == '127.0.0.1'
    assert env['NO_PROXY'] == '*' and env['no_proxy'] == '*'
    for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY',
                'http_proxy', 'https_proxy', 'all_proxy'):
        assert key not in env


def test_windows_kbctl_service_contracts_use_python_not_bash(tmp_path):
    base = tmp_path / 'app'
    root = tmp_path / '知识根'
    root.mkdir()
    env, layout = kbctl.build_env(str(base), _win_env(
        tmp_path / 'roaming', KB_KNOWLEDGE_ROOT=str(root), PYTHONPATH='old-path'))
    specs = kbctl.service_specs(layout, env)
    by_name = {s['name']: s for s in specs}

    assert [s['name'] for s in specs] == ['api', 'app', 'agent', 'gateway']
    assert by_name['api']['port'] == 8766
    assert by_name['app']['port'] == 8770
    assert by_name['agent']['port'] == 8771
    assert by_name['gateway']['port'] == 8765
    for spec in specs:
        command = [spec['python'], spec['script'], *spec['args']]
        assert command[0] == spec['python'] and spec['python']
        assert all('bash' not in part.lower() for part in command)
    assert by_name['agent']['args'] == [
        '--host', '127.0.0.1', '--port', '8771', '--profile', 'prod']
    assert by_name['agent']['cwd'] == str(base / 'kb-next')
    agent_path = by_name['agent']['env']['PYTHONPATH'].split(os.pathsep)
    assert agent_path[:3] == [
        str(base / 'kb-next/src'), str(base / 'kb-next/sdk/src'), str(base)]
    assert agent_path[-1] == 'old-path'
    assert by_name['gateway']['args'] == ['--prefix=/app/kb-agent']
    gw_env = by_name['gateway']['env']
    assert gw_env['PRODUCT_PORT'] == '8771'
    assert gw_env['KB_LEGACY_PORT'] == '8770'
    assert gw_env['KB_GATEWAY_TCP_HOST'] == '127.0.0.1'
    assert gw_env['KB_GATEWAY_TCP_PORT'] == '8765'
    assert gw_env['KB_GATEWAY_PREFIX'] == '/app/kb-agent'


def test_windows_kbctl_refuses_missing_root_without_creating_it(tmp_path, capsys):
    missing = tmp_path / '拔掉的移动盘' / '知识根'
    env, layout = kbctl.build_env(str(tmp_path / 'app'), _win_env(
        tmp_path / 'roaming', KB_KNOWLEDGE_ROOT=str(missing)))
    specs = [{'name': 'app', 'port': 8770, 'script': str(tmp_path / 'app.py'),
              'python': sys.executable, 'args': [], 'cwd': str(tmp_path),
              'log': str(tmp_path / 'logs/app.log'),
              'pidfile': str(tmp_path / 'logs/app.pid'),
              'env': env}]

    rc = kbctl.start(layout, specs, env)

    assert rc == 1
    assert '知识存储目录不存在' in capsys.readouterr().err
    assert not missing.exists(), '知识根不存在时不能把它创建成空挂载点'
    assert not (tmp_path / 'logs').exists(), '拒绝启动前不应写日志/pid'


def test_windows_kbctl_invalid_ports_are_reported():
    with pytest.raises(kbctl.KbctlError, match='端口'):
        kbctl.build_env(str(ROOT), {'KB_HTTP_PORT': 'abc'})
    with pytest.raises(kbctl.KbctlError, match='不能相同'):
        kbctl.build_env(str(ROOT), {'KB_HTTP_PORT': '8770', 'KB_LEGACY_PORT': '8770'})


def test_windows_kbctl_pointer_priority(tmp_path):
    base = tmp_path / 'app'
    base.mkdir()
    base_pointer = base / '知识存储位置.txt'
    base_pointer.write_text('/base-root\n', encoding='utf-8')
    appdata = tmp_path / 'roaming'
    app_dir = appdata / '知识中枢'
    app_dir.mkdir(parents=True)
    app_pointer = app_dir / '知识存储位置.txt'
    app_pointer.write_text('/app-root\n', encoding='utf-8')
    explicit = tmp_path / 'explicit.txt'

    assert kbctl.pointer_path(str(base), {'APPDATA': str(appdata)}) == str(app_pointer)
    assert kbctl.pointer_path(
        str(base), {'APPDATA': str(appdata), 'KB_STORAGE_ROOT_FILE': str(explicit)}
    ) == str(explicit)
    app_pointer.unlink()
    assert kbctl.pointer_path(str(base), {'APPDATA': str(appdata)}) == str(base_pointer)


def test_windows_kbctl_spawns_detached_without_a_shell(tmp_path, monkeypatch):
    root = tmp_path / '知识根'
    root.mkdir()
    env, layout = kbctl.build_env(str(tmp_path / 'app'), _win_env(
        tmp_path / 'roaming', KB_KNOWLEDGE_ROOT=str(root)))
    spec = kbctl.service_specs(layout, env)[1]
    os.makedirs(os.path.dirname(spec['log']), exist_ok=True)
    calls = []
    fake_proc = SimpleNamespace(pid=4321)

    def fake_popen(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return fake_proc

    monkeypatch.setattr(kbctl.subprocess, 'Popen', fake_popen)
    monkeypatch.setattr(kbctl.ru, 'detached_process_kwargs',
                        lambda: {'creationflags': 0x208})

    proc = kbctl._spawn(spec)

    assert proc is fake_proc
    assert calls and calls[0][0] == [spec['python'], spec['script']]
    kwargs = calls[0][1]
    assert kwargs['creationflags'] == 0x208
    assert kwargs['stdin'] is kbctl.subprocess.DEVNULL
    assert kwargs['stderr'] is kbctl.subprocess.STDOUT
    assert 'shell' not in kwargs
    assert kbctl._read_pidfile(spec['pidfile']) == 4321


def test_windows_kbctl_lifecycle_with_fake_services(tmp_path):
    """在 macOS 上用四个假本地服务真跑启动/健康/停止，验证控制流程本身。"""
    def free_ports(n):
        socks = []
        for _ in range(n):
            sock = socket.socket()
            sock.bind(('127.0.0.1', 0))
            socks.append(sock)
        ports = [sock.getsockname()[1] for sock in socks]
        for sock in socks:
            sock.close()
        return ports

    http_port, legacy_port, api_port, agent_port = free_ports(4)
    base = tmp_path / 'app'
    root = tmp_path / '知识根'
    root.mkdir()
    templates = {
        'api_server.py': 'RAG_API_PORT',
        'app.py': 'RAG_PORT',
        'kb-next/main.py': 'KB_AGENT_PORT',
        'kb-next/gateway/kb_gateway.py': 'KB_GATEWAY_TCP_PORT',
    }
    source = '\n'.join([
        'import json, os',
        'from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer',
        'class H(BaseHTTPRequestHandler):',
        '    def do_GET(self):',
        "        body = json.dumps({'status': 'ok'}).encode()",
        '        self.send_response(200)',
        "        self.send_header('Content-Length', str(len(body)))",
        '        self.end_headers()',
        '        self.wfile.write(body)',
        '    def log_message(self, *args):',
        '        pass',
        "ThreadingHTTPServer(('127.0.0.1', int(os.environ[PORT])), H).serve_forever()",
        '',
    ])
    for rel, port_env in templates.items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('PORT = %r\n%s' % (port_env, source), encoding='utf-8')
    env, layout = kbctl.build_env(str(base), _win_env(
        tmp_path / 'roaming', KB_KNOWLEDGE_ROOT=str(root),
        KB_HTTP_PORT=str(http_port), KB_LEGACY_PORT=str(legacy_port),
        RAG_API_PORT=str(api_port), KB_AGENT_PORT=str(agent_port),
        KB_PY=sys.executable, KB_AGENT_PY=sys.executable,
    ))
    specs = kbctl.service_specs(layout, env)
    try:
        assert kbctl.start(layout, specs, env) == 0
        for spec in specs:
            assert kbctl.healthy(spec['port']) is True, spec['name']
            assert kbctl.find_pid(spec) > 0, spec['name']
        assert kbctl.status(layout, specs) == 0
    finally:
        assert kbctl.stop(layout, specs) == 0
    for spec in specs:
        assert not kbctl.healthy(spec['port'], timeout=0.3), spec['name']
        assert kbctl.find_pid(spec) == 0, spec['name']
        assert not os.path.exists(spec['pidfile'])
    # 查看状态.cmd 只有非零才 pause：全停时必须返回非零，否则窗口一闪而过（S-668）。
    assert kbctl.status(layout, specs) == 1


def test_self_update_windows_restart_prefers_kbctl_before_mac_files(tmp_path, monkeypatch):
    base = tmp_path / 'app'
    (base / 'mac').mkdir(parents=True)
    (base / 'mac' / 'kbctl').write_text('#!/bin/bash\n', encoding='utf-8')
    (base / 'mac' / 'env.mac.sh').write_text('#!/bin/bash\n', encoding='utf-8')
    (base / 'windows').mkdir()
    winctl = base / 'windows' / 'kbctl.py'
    winctl.write_text('# test entry\n', encoding='utf-8')
    import deploy.self_update as su

    monkeypatch.setattr(su.os, 'name', 'nt')
    cmd = su._restart_cmd(str(base), {})

    assert cmd == [sys.executable, str(winctl), 'restart']
    assert 'bash' not in ' '.join(cmd)


def test_self_update_windows_restart_reports_missing_controller(tmp_path, monkeypatch):
    import deploy.self_update as su
    import update_engine as ue

    monkeypatch.setattr(su.os, 'name', 'nt')
    with pytest.raises(ue.UpdateError, match='windows/kbctl.py'):
        su._restart_cmd(str(tmp_path), {})
