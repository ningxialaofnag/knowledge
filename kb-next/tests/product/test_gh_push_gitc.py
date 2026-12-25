"""S-572：kb_gh_push.sh 的 gitc 包装在 GIT_CFG 非空时必须调用 git，而不是递归调用自己。"""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / 'scripts' / 'kb_gh_push.sh'


def _gitc_line() -> str:
    lines = [line for line in SCRIPT.read_text(encoding='utf-8').splitlines()
             if line.startswith('gitc() {')]
    assert len(lines) == 1, '脚本里应恰好有一条 gitc 函数定义'
    return lines[0]


def test_gitc_calls_git_with_config_when_nonempty(tmp_path):
    # 用函数覆盖 git：若 gitc 仍递归调用自己，GIT_CFG 非空时会栈溢出（rehearsal 实测 rc=139）。
    probe = tmp_path / 'probe.sh'
    probe.write_text(
        'set -u\n'
        'git() { printf "ARGS:"; printf " [%s]" "$@"; echo; }\n'
        'GIT_CFG=()\n'
        + _gitc_line() + '\n'
        'gitc --version\n'
        'GIT_CFG=(-c foo=bar)\n'
        'gitc --version\n',
        encoding='utf-8')
    result = subprocess.run(['bash', str(probe)], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        'ARGS: [--version]',
        'ARGS: [-c] [foo=bar] [--version]',
    ]
