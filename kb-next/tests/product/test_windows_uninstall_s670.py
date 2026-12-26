"""S-670：Windows 卸载器的安全边界、停服务入口与退出后清理脚本。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import uninstall  # noqa: E402


def make_app(tmp_path):
    base = tmp_path / '知识中枢程序'
    for rel in uninstall.PROGRAM_MARKERS:
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('# marker\n', encoding='utf-8')
    root = tmp_path / '知识中枢资料'
    root.mkdir()
    runtime = base / 'runtime'
    (runtime / 'venv' / 'Scripts').mkdir(parents=True)
    return base, runtime, root


def fake_layout(runtime, pointer):
    return {
        'runtime': runtime,
        'pointer': pointer,
        'venv': runtime / 'venv',
        'venv_python': runtime / 'venv' / 'Scripts' / 'python.exe',
        'agent_venv': runtime / 'agent-venv',
        'agent_python': runtime / 'agent-venv' / 'Scripts' / 'python.exe',
    }


def test_default_plan_removes_only_runtime_and_keeps_root(tmp_path):
    base, runtime, root = make_app(tmp_path)
    pointer = tmp_path / 'roaming' / '知识存储位置.txt'
    plan = uninstall.build_plan(
        base, {}, root=str(root), layout=fake_layout(runtime, pointer))

    assert plan['targets'] == [str(runtime)]
    assert plan['root'] == str(root)
    assert plan['program_problem'] == ''
    text = '\n'.join(uninstall.describe_plan(plan))
    assert '始终保留' in text
    assert str(root) in text


def test_remove_program_refuses_when_root_is_inside_program(tmp_path):
    base, runtime, root = make_app(tmp_path)
    inside = base / '知识中枢资料'
    inside.mkdir()
    pointer = tmp_path / 'roaming' / '知识存储位置.txt'
    plan = uninstall.build_plan(
        base, {}, root=str(inside), layout=fake_layout(runtime, pointer),
        remove_program=True)

    assert plan['targets'] == []
    assert '知识存储根目录在程序目录里面' in plan['program_problem']
    assert inside.is_dir()


def test_remove_program_refuses_non_app_directory(tmp_path):
    other = tmp_path / '我的照片'
    other.mkdir()
    runtime = other / 'runtime'
    runtime.mkdir()
    pointer = tmp_path / 'pointer.txt'
    plan = uninstall.build_plan(
        other, {}, root=str(tmp_path / 'root'), layout=fake_layout(runtime, pointer),
        remove_program=True)

    assert plan['targets'] == []
    assert '不像知识中枢程序目录' in plan['program_problem']


def test_remove_program_refuses_legacy_data_inside_program_dir(tmp_path):
    base, runtime, root = make_app(tmp_path)
    (base / 'data').mkdir()
    (base / 'data' / '聊天记录.db').write_text('keep', encoding='utf-8')
    pointer = tmp_path / 'pointer.txt'
    plan = uninstall.build_plan(
        base, {}, root=str(root), layout=fake_layout(runtime, pointer),
        remove_program=True)

    assert plan['targets'] == []
    assert '旧布局 data' in plan['program_problem']
    assert (base / 'data' / '聊天记录.db').read_text(encoding='utf-8') == 'keep'


def test_remove_program_allows_clean_dedicated_dir(tmp_path):
    base, runtime, root = make_app(tmp_path)
    pointer = tmp_path / 'pointer.txt'
    plan = uninstall.build_plan(
        base, {}, root=str(root), layout=fake_layout(runtime, pointer),
        remove_program=True)

    assert plan['program_problem'] == ''
    assert plan['targets'] == [str(base)]


def test_keep_runtime_plan_has_no_targets(tmp_path):
    base, runtime, root = make_app(tmp_path)
    pointer = tmp_path / 'pointer.txt'
    plan = uninstall.build_plan(
        base, {}, root=str(root), layout=fake_layout(runtime, pointer),
        remove_runtime=False)

    assert plan['targets'] == []
    assert plan['keep_runtime'] is True
    assert runtime.is_dir()


def test_cleanup_command_waits_for_pid_and_quotes_paths(tmp_path):
    target = tmp_path / '知识 中枢' / 'runtime'
    text = uninstall.cleanup_batch_text([target], 4242)

    assert text.startswith('@echo off\r\nsetlocal enableextensions\r\n')
    assert '知识' not in text
    assert 'tasklist' not in text and 'find "' not in text
    assert 'ping -n 4 127.0.0.1' in text
    value = '"%' + uninstall.cleanup_env_name(0) + '%"'
    assert 'rmdir /s /q %s' % value in text
    assert text.count('rmdir /s /q %s' % value) == 4


def test_cleanup_script_is_ascii_and_passes_unicode_target_via_env(tmp_path, monkeypatch):
    target = tmp_path / '知识中枢-2.0.60'
    target.mkdir()
    temp_root = tmp_path / 'tmp'
    temp_root.mkdir()
    captured = {}

    def fake_popen(argv, **kwargs):
        captured['argv'] = argv
        captured['env'] = kwargs['env']

    monkeypatch.setattr(uninstall.subprocess, 'Popen', fake_popen)
    script = uninstall.schedule_cleanup([target], temp_root=str(temp_root))

    assert script and Path(script).is_file()
    text = Path(script).read_text(encoding='utf-8')
    text.encode('ascii')  # 脚本不得含中文/非 ASCII 路径
    assert '知识' not in text
    assert captured['env'][uninstall.cleanup_env_name(0)] == str(target)


def test_direct_runtime_removal_when_not_running_from_it(tmp_path):
    base, runtime, root = make_app(tmp_path)
    marker = runtime / 'venv' / 'Scripts' / 'python.exe'
    marker.write_bytes(b'python')
    assert marker.is_file()

    scheduled = uninstall._remove_now_or_schedule([str(runtime)])

    assert scheduled == ''
    assert not runtime.exists()
    assert base.is_dir()
    assert root.is_dir()


def test_uninstall_cmd_falls_back_and_never_mentions_data_delete():
    cmd = (ROOT / 'windows' / '卸载知识中枢.cmd').read_text(encoding='utf-8')
    assert 'uninstall.py' in cmd
    assert 'py -3.12' in cmd
    assert 'runtime\\venv\\Scripts\\python.exe' in cmd
    src = (ROOT / 'windows' / 'uninstall.py').read_text(encoding='utf-8')
    assert 'CONFIRM_KEEP' in src
    assert '知识存储根' in src


def test_stop_services_child_uses_utf8_console():
    code = uninstall._stop_services_code('C:/知识 中枢')
    compile(code, '<stop_services>', 'exec')
    assert 'from windows.console import use_utf8_stdio' in code
    assert 'use_utf8_stdio()' in code
