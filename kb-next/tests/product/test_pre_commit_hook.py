"""S-714：pre-commit 钩子必须优先项目 venv Python，不能被坏的系统 python3 误拒。

背景：搬家后默认 PATH 的 python3 指向 Homebrew python@3.15，在当前 macOS 上
一启动就因缺 `_dup3` 符号崩溃；钩子的 py_compile 因此把语法正常的文件误报为
「语法检查没通过」。本测试在最小假仓库里跑真实钩子，全程不依赖网络。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
HOOK = ROOT / 'scripts' / 'pre-commit'
GIT = shutil.which('git')

pytestmark = pytest.mark.skipif(
    sys.platform == 'win32' or not GIT or shutil.which('bash') is None,
    reason='pre-commit 钩子回归需要 bash 与 git',
)


def _make_repo(tmp_path: Path):
    repo = tmp_path / 'repo'
    (repo / 'scripts').mkdir(parents=True)
    shutil.copy2(HOOK, repo / 'scripts' / 'pre-commit')
    (repo / 'scripts' / 'secret_scan.sh').write_text('#!/bin/bash\nexit 0\n', encoding='utf-8')
    (repo / '.git' / 'hooks').mkdir(parents=True)
    shutil.copy2(HOOK, repo / '.git' / 'hooks' / 'pre-commit')
    (repo / '.git' / 'hooks' / 'pre-commit').chmod(0o755)

    bindir = tmp_path / 'bin'
    bindir.mkdir()
    # 坏 python3：只要被调用就模拟 dyld 崩溃并留痕
    broken = bindir / 'python3'
    broken.write_text(
        '#!/bin/sh\n'
        'printf "broken\\n" >> "$PYLOG"\n'
        'echo "dyld: Symbol not found: _dup3" >&2\n'
        'exit 134\n',
        encoding='utf-8')
    broken.chmod(0o755)

    # 项目 venv 里的可用 python：记录调用并成功
    venv = repo / 'kb-next' / '.venv' / 'bin'
    venv.mkdir(parents=True)
    good = venv / 'python'
    good.write_text(
        '#!/bin/sh\n'
        'printf "venv %s\\n" "$*" >> "$PYLOG"\n'
        'exit 0\n',
        encoding='utf-8')
    good.chmod(0o755)

    subprocess.run([GIT, 'init', '-q', str(repo)], check=True)
    subprocess.run([GIT, '-C', str(repo), 'config', 'user.email', 'a@b.c'], check=True)
    subprocess.run([GIT, '-C', str(repo), 'config', 'user.name', 't'], check=True)
    (repo / 'ok.py').write_text('x = 1\n', encoding='utf-8')
    subprocess.run([GIT, '-C', str(repo), 'add', 'ok.py'], check=True)
    return repo, bindir


def test_hook_prefers_project_venv_python(tmp_path):
    repo, bindir = _make_repo(tmp_path)
    log = tmp_path / 'py.log'
    env = {
        **os.environ,
        'PATH': f'{bindir}:{os.environ.get("PATH", "")}',
        'PYLOG': str(log),
    }
    result = subprocess.run(
        [GIT, '-C', str(repo), 'commit', '-q', '-m', 'x'],
        env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    calls = log.read_text(encoding='utf-8').splitlines()
    assert any(line.startswith('venv ') and '-m py_compile ok.py' in line for line in calls), calls
    assert 'broken' not in calls
