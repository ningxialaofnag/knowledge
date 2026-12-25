"""S-571：kb_gh_push.sh 默认不快进失败也不强推，只有显式 --force 才带 --force 推送。"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / 'scripts' / 'kb_gh_push.sh'

GIT_SHIM = '''#!/bin/bash
printf '%s\\n' "$*" >> "$PUSH_LOG"
case "$*" in
  *"rev-parse --abbrev-ref HEAD"*) echo main ;;
  *"rev-parse HEAD"*) echo abc123 ;;
  *"ls-remote --heads kbghssh"*) echo "abc123	refs/heads/main" ;;
esac
exit 0
'''


def _run_push(tmp_path, *extra_args):
    repo = tmp_path / 'repo'
    (repo / 'scripts').mkdir(parents=True)
    script = repo / 'scripts' / 'kb_gh_push.sh'
    script.write_text(SCRIPT.read_text(encoding='utf-8'), encoding='utf-8')
    (repo / 'config.py').write_text(
        "VERSION = _env('KB_VERSION', '2.0.0')\n", encoding='utf-8')
    shim_dir = tmp_path / 'bin'
    shim_dir.mkdir()
    shim = shim_dir / 'git'
    shim.write_text(GIT_SHIM, encoding='utf-8')
    shim.chmod(shim.stat().st_mode | 0o111)
    key = tmp_path / 'deploy_key'
    key.write_text('fake', encoding='utf-8')
    log = tmp_path / 'git.log'
    env = {
        **os.environ,
        'PATH': f'{shim_dir}:{os.environ.get("PATH", "")}',
        'PUSH_LOG': str(log),
        'KB_GH_KEY': str(key),
    }
    result = subprocess.run(
        ['bash', str(script), *extra_args],
        cwd=repo, env=env, capture_output=True, text=True, timeout=20)
    pushes = [line for line in log.read_text(encoding='utf-8').splitlines()
              if line.startswith('push ')] if log.exists() else []
    return result, pushes


def test_default_push_has_no_force(tmp_path):
    result, pushes = _run_push(tmp_path)
    assert result.returncode == 0, result.stderr
    assert pushes == ['push kbghssh main:main', 'push kbghssh --tags']


def test_explicit_force_applies_to_branch_and_tags(tmp_path):
    result, pushes = _run_push(tmp_path, '--force')
    assert result.returncode == 0, result.stderr
    assert pushes == ['push --force kbghssh main:main', 'push --force kbghssh --tags']


def test_unknown_argument_still_rejected(tmp_path):
    result, pushes = _run_push(tmp_path, '--force-push')
    assert result.returncode == 2
    assert pushes == []
