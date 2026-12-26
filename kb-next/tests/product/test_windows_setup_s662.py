"""S-662：Windows 首次安装器的路径、知识根指针、依赖清单与只读预检。

这些测试在 macOS 上验证安装器的纯逻辑与文件契约；Windows 实机和下载安装
仍须在 Windows 上复核，不能把本文件当成 A-10 的验收。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import setup  # noqa: E402


def test_paths_follow_kbctl_pointer_and_env(tmp_path):
    base = tmp_path / 'app'
    base.mkdir()
    appdata = tmp_path / 'roaming'
    pointer = appdata / '知识中枢' / '知识存储位置.txt'
    pointer.parent.mkdir(parents=True)
    pointer.write_text(str(tmp_path / '资料') + '\n', encoding='utf-8')
    env = {'APPDATA': str(appdata)}

    layout = setup.runtime_paths(base, env)

    assert layout['pointer'] == Path(pointer)
    assert layout['runtime'] == base / 'runtime'
    assert layout['venv'] == base / 'runtime' / 'venv'
    assert layout['agent_venv'] == base / 'runtime' / 'agent-venv'
    assert layout['model_root'] == base / 'runtime' / 'models'
    assert layout['venv_python'].parent.name in ('bin', 'Scripts')
    assert setup.venv_python(base / 'runtime' / 'venv').is_absolute()


def test_configure_root_writes_pointer_and_derived_paths(tmp_path, monkeypatch):
    base = tmp_path / 'app'
    base.mkdir()
    appdata = tmp_path / 'roaming'
    root = tmp_path / '知识根'
    env = {'APPDATA': str(appdata)}
    monkeypatch.setenv('APPDATA', str(appdata))

    root_abs, pointer = setup.configure_root(base, env, root=str(root), yes=True)

    assert Path(root_abs) == root.resolve()
    assert Path(pointer) == appdata / '知识中枢' / '知识存储位置.txt'
    assert Path(pointer).read_text(encoding='utf-8').strip() == root_abs
    assert (root / '原件库').is_dir()
    assert (root / '系统数据' / 'config').is_dir()
    assert env['KB_STORAGE_ROOT_FILE'] == pointer
    assert env['KB_KNOWLEDGE_ROOT'] == root_abs
    assert env['KB_DATA_DIR'] == str(root / '系统数据')
    assert env['KB_SOURCES_DIR'] == str(root / '原件库')
    assert env['KB_WORKDOCS_DIR'] == str(root / '原件库' / '我的文档')


def test_configure_root_refuses_silent_root_change(tmp_path, monkeypatch):
    base = tmp_path / 'app'
    base.mkdir()
    appdata = tmp_path / 'roaming'
    env = {'APPDATA': str(appdata)}
    monkeypatch.setenv('APPDATA', str(appdata))
    setup.configure_root(base, env, root=str(tmp_path / '旧根'), yes=True)

    with pytest.raises(setup.SetupError, match='已经配置'):
        setup.configure_root(base, env, root=str(tmp_path / '新根'), yes=True)

    assert (tmp_path / '新根').exists() is False


def test_inspect_install_is_read_only_and_reports_missing(tmp_path):
    base = tmp_path / 'app'
    base.mkdir()
    env = {'APPDATA': str(tmp_path / 'roaming')}

    st = setup.inspect_install(base, env)

    assert st['ok'] is False
    assert st['steps'] == {
        'root': False, 'venv': False, 'agent_venv': False,
        'base_deps': False, 'ocr': False, 'agent_deps': False, 'models': False,
    }
    assert not (base / 'runtime').exists()
    assert 'flask' in st['missing_modules']


def test_model_status_rejects_wrong_hash(tmp_path):
    layout = {
        'onnx': tmp_path / 'onnx' / setup.ONNX_NAME,
        'tokenizer_dir': tmp_path / 'tok',
    }
    layout['onnx'].parent.mkdir(parents=True)
    layout['onnx'].write_bytes(b'not-the-model')
    layout['tokenizer_dir'].mkdir()
    (layout['tokenizer_dir'] / 'tokenizer.json').write_bytes(b'{}')

    st = setup.model_status(layout)

    assert st['onnx_ok'] is False
    assert st['tokenizer_ok'] is False
    assert st['ok'] is False


def test_model_urls_and_hashes_match_mac_installer():
    mac = (ROOT / 'mac' / 'install.sh').read_text(encoding='utf-8')
    assert 'SHA_ONNX="%s"' % setup.SHA_ONNX in mac
    assert 'SHA_TOKENIZER="%s"' % setup.SHA_TOKENIZER in mac
    assert setup._model_url('onnx/model.onnx').endswith('FilePath=onnx%2Fmodel.onnx')
    assert setup._model_url('tokenizer.json').endswith('FilePath=tokenizer.json')


def test_windows_requirements_are_cross_platform_and_complete():
    text = (ROOT / 'deploy' / 'requirements-windows.txt').read_text(encoding='utf-8')
    lines = [ln.strip() for ln in text.splitlines()
             if ln.strip() and not ln.lstrip().startswith('#')]
    lower = '\n'.join(lines).lower()
    assert 'pyobjc' not in lower
    assert 'gunicorn' not in lower
    assert 'paddlepaddle==3.3.1' in lower
    assert 'paddleocr==3.8.0' in lower
    for name in ('flask==', 'lancedb==', 'onnxruntime==', 'psutil==',
                 'python-docx==', 'pymupdf==', 'pillow=='):
        assert name in lower
    assert 'flask' in setup.BASE_MODULES
    assert 'paddleocr' in setup.BASE_MODULES


def test_windows_cmd_uses_python312_and_no_bash():
    win = ROOT / 'windows'
    install = (win / '安装知识中枢.cmd').read_text(encoding='utf-8')
    start = (win / '启动知识中枢.cmd').read_text(encoding='utf-8')
    stop = (win / '停止知识中枢.cmd').read_text(encoding='utf-8')
    assert 'py -3.12' in install
    assert 'windows\\setup.py' in install
    assert 'runtime\\venv\\Scripts\\pythonw.exe' in start
    assert 'windows\\kbshell.py' in start
    assert 'kbctl.py stop' in stop
    for text in (install, start, stop):
        assert 'bash' not in text.lower()
        assert 'git' not in text.lower()


def test_setup_does_not_require_git_or_bash():
    text = (ROOT / 'windows' / 'setup.py').read_text(encoding='utf-8')
    assert '/bin/bash' not in text
    assert 'shell=True' not in text
    assert "'git'" not in text
    assert 'requirements-windows.txt' in text
    assert 'requirements-agent.txt' in text


def test_self_update_uses_windows_requirements_and_scripts_python(tmp_path, monkeypatch):
    import deploy.self_update as su

    base = tmp_path / 'app'
    req = base / 'deploy' / 'requirements-windows.txt'
    req.parent.mkdir(parents=True)
    req.write_text('Flask==3.1.3\n', encoding='utf-8')
    (base / 'deploy' / 'requirements-server.txt').write_text('old\n', encoding='utf-8')
    py = base / 'runtime' / 'agent-venv' / 'Scripts' / 'python.exe'
    py.parent.mkdir(parents=True)
    py.write_bytes(b'')
    py.chmod(0o755)
    for name in ('KB_AGENT_PY', 'KB_AGENT_VENV', 'KB_RUNTIME_DIR'):
        monkeypatch.delenv(name, raising=False)

    monkeypatch.setattr(su.os, 'name', 'nt')

    assert su._requirements_rel() == 'deploy/requirements-windows.txt'
    assert su._requirements_path(str(base)) == str(req)
    assert su._venv_python(str(tmp_path / 'v')) == str(tmp_path / 'v' / 'Scripts' / 'python.exe')
    assert su._agent_python(str(base)) == str(py)


def test_windows_source_install_is_an_archive_update_target(tmp_path):
    import update_engine as ue

    base = tmp_path / 'app'
    (base / 'windows').mkdir(parents=True)
    (base / 'windows' / 'kbctl.py').write_text('#\n', encoding='utf-8')
    (base / 'windows' / 'setup.py').write_text('#\n', encoding='utf-8')

    info = ue.installation_info(str(base))

    assert info['supported'] is True
    assert info['mode'] == 'archive'
    assert ue._is_windows_package(str(base)) is True
