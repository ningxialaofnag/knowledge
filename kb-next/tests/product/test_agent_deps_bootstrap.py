"""S-597：新版启动器在启动新智能体前补齐旧版升级器漏装的 macOS 读图依赖。

从还没有 S-588 的旧版直接自升级时，执行升级的是旧版 self_update.py，
它不会安装新 requirements-agent.txt 里的 PyObjC。新版 mac/kbctl 启动前用
一个便宜的导入探针发现缺口并补装，正常启动（依赖齐全）不跑 pip。
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HELPER = ROOT / 'mac' / 'ensure_agent_deps.sh'
KBCTL = ROOT / 'mac' / 'kbctl'


def _write_fake_python(tmp_path: Path) -> Path:
    path = tmp_path / 'fake-agent-python'
    path.write_text(
        '#!/bin/bash\n'
        'echo "$*" >> "$FAKE_CALLS"\n'
        'if [ "$1" = "-c" ]; then\n'
        '  [ -f "$FAKE_OK" ] && exit 0\n'
        '  exit 1\n'
        'fi\n'
        'if [ "$1" = "-m" ] && [ "$2" = "pip" ]; then\n'
        '  if [ "${FAKE_PIP_RC:-0}" = "0" ]; then : > "$FAKE_OK"; fi\n'
        '  exit "${FAKE_PIP_RC:-0}"\n'
        'fi\n'
        'exit 1\n',
        encoding='utf-8')
    path.chmod(0o755)
    return path


def _run_helper(tmp_path: Path, *, present: bool = False, pip_rc: int = 0):
    fake = _write_fake_python(tmp_path)
    req = tmp_path / 'requirements-agent.txt'
    req.write_text(
        "pyobjc-framework-vision==13.1 ; sys_platform == 'darwin'\n",
        encoding='utf-8')
    calls = tmp_path / 'calls.log'
    ok = tmp_path / 'vision-ok'
    if present:
        ok.write_text('ok', encoding='utf-8')
    env = os.environ.copy()
    env.update({
        'KB_AGENT_PY': str(fake),
        'KB_AGENT_REQ': str(req),
        'KB_AGENT_DEPS_LOG': str(tmp_path / 'agent-deps.log'),
        'FAKE_CALLS': str(calls),
        'FAKE_OK': str(ok),
        'FAKE_PIP_RC': str(pip_rc),
    })
    result = subprocess.run(
        ['bash', str(HELPER)], env=env, capture_output=True, text=True)
    return result, calls.read_text(encoding='utf-8') if calls.exists() else ''


def test_bootstrap_installs_once_then_skips_pip(tmp_path):
    first, calls = _run_helper(tmp_path)
    assert first.returncode == 0
    assert '补齐完成' in first.stdout
    assert calls.count('-m pip install') == 1
    assert '-r ' + str(tmp_path / 'requirements-agent.txt') in calls

    second, calls2 = _run_helper(tmp_path)
    assert second.returncode == 0
    assert calls2.count('-m pip install') == 1


def test_bootstrap_skips_pip_when_imports_present(tmp_path):
    result, calls = _run_helper(tmp_path, present=True)
    assert result.returncode == 0
    assert '-m pip install' not in calls


def test_bootstrap_tries_all_mirrors_then_warns_without_blocking(tmp_path):
    result, calls = _run_helper(tmp_path, pip_rc=1)
    assert result.returncode == 1
    assert calls.count('-m pip install') == 3
    assert '暂不可用' in result.stderr


def test_kbctl_runs_bootstrap_before_launching_agent():
    text = KBCTL.read_text(encoding='utf-8')
    start = text.index('start_agent() {')
    end = text.index('\nstart_gateway()', start)
    block = text[start:end]
    assert 'ensure_agent_deps.sh' in block
    assert block.index('ensure_agent_deps.sh') < block.index('nohup "$AGENT_PY" main.py')
    for path in (HELPER, KBCTL):
        result = subprocess.run(['bash', '-n', str(path)],
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
