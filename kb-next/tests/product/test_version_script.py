"""S-568：kb_ver.sh 必须覆盖产品测试钉住的全部版本记录。

背景：只跑 kb_ver.sh 升版后，`test_version_records.py` 仍会因
`builtin/extensions.json` 的 5 个内置扩展版本和 `docs/UPSTREAM.md` 的
产品版本/回退文案未改而失败。本测试在最小假仓库里跑真实脚本。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / 'scripts' / 'kb_ver.sh'


def _make_repo(tmp_path: Path, version: str = '2.0.0', upstream: str = '2.0.0') -> None:
    (tmp_path / 'scripts').mkdir(parents=True, exist_ok=True)
    shutil.copy2(SCRIPT, tmp_path / 'scripts' / 'kb_ver.sh')
    files = {
        'config.py': f"VERSION = _env('KB_VERSION', '{version}')\n",
        'CHANGELOG.md': f"# 更新日志\n\n## [{version}] - 2026-12-25\n\n- 旧条目\n",
        'kb-next/pyproject.toml': f'[project]\nname = "knowledgehub"\nversion = "{version}"\n',
        'kb-next/src/langbot/pkg/product/version.py': f'PRODUCT_VERSION = "{version}"\n',
        'kb-next/src/langbot/__init__.py': f"__version__ = '{version}'\n",
        'kb-next/src/kb_core/__init__.py': f'__version__ = "{version}"\n',
        'kb-next/uv.lock': f'[[package]]\nname = "knowledgehub"\nversion = "{version}"\n',
        'kb-next/builtin/extensions.json': json.dumps(
            {
                'extensions': [
                    {'id': 'builtin-demo', 'kind': 'builtin', 'version': version},
                    {'id': 'external-demo', 'kind': 'external', 'version': '9.9.9'},
                ]
            },
            ensure_ascii=False,
            indent=2,
        )
        + '\n',
        'kb-next/docs/UPSTREAM.md': (
            '# 上游\n\n'
            f'| 产品版本 | {upstream}（2026-12-25 与发布树统一） |\n\n'
            f'找不到时回退 `{upstream}`\n'
        ),
    }
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding='utf-8')


def _run(tmp_path: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    run_env = None
    if env is not None:
        run_env = {**os.environ, **env}
    return subprocess.run(
        ['bash', str(tmp_path / 'scripts' / 'kb_ver.sh'), *args],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env=run_env,
    )


def _builtin_version(path: Path) -> str:
    data = json.loads(path.read_text(encoding='utf-8'))
    return next(e['version'] for e in data['extensions'] if e['id'] == 'builtin-demo')


def test_kb_ver_bump_updates_builtin_extensions_and_upstream(tmp_path):
    _make_repo(tmp_path)
    result = _run(tmp_path, '2.0.1')

    assert result.returncode == 0, result.stdout + result.stderr
    assert "VERSION = _env('KB_VERSION', '2.0.1')" in (tmp_path / 'config.py').read_text(encoding='utf-8')
    assert _builtin_version(tmp_path / 'kb-next' / 'builtin' / 'extensions.json') == '2.0.1'
    extensions = json.loads((tmp_path / 'kb-next' / 'builtin' / 'extensions.json').read_text(encoding='utf-8'))
    external = next(e for e in extensions['extensions'] if e['id'] == 'external-demo')
    assert external['version'] == '9.9.9'
    upstream = (tmp_path / 'kb-next' / 'docs' / 'UPSTREAM.md').read_text(encoding='utf-8')
    assert '| 产品版本 | 2.0.1（' in upstream
    assert '找不到时回退 `2.0.1`' in upstream
    assert '## [2.0.1]' in (tmp_path / 'CHANGELOG.md').read_text(encoding='utf-8')
    check = _run(tmp_path, '--check')
    assert check.returncode == 0, check.stdout + check.stderr


def test_kb_ver_check_rejects_builtin_extension_drift(tmp_path):
    _make_repo(tmp_path)
    assert _run(tmp_path, '2.0.1').returncode == 0
    path = tmp_path / 'kb-next' / 'builtin' / 'extensions.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    for item in data['extensions']:
        if item['id'] == 'builtin-demo':
            item['version'] = '2.0.0'
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    result = _run(tmp_path, '--check')
    assert result.returncode == 1
    assert 'extensions.json' in result.stderr


def test_kb_ver_prefers_project_venv_over_broken_path_python(tmp_path):
    """S-713：PATH 里的 python3 崩溃（如 Homebrew 3.15 与 macOS 版本不匹配）时仍能用项目 venv。"""
    _make_repo(tmp_path)
    shim = tmp_path / 'venv' / 'bin' / 'python'
    shim.parent.mkdir(parents=True, exist_ok=True)
    shim.write_text('#!/bin/sh\nexec "$KB_TEST_REAL_PYTHON" "$@"\n', encoding='utf-8')
    shim.chmod(0o755)
    broken_bin = tmp_path / 'broken-bin'
    broken_bin.mkdir()
    broken = broken_bin / 'python3'
    broken.write_text('#!/bin/sh\necho "broken python3 must not be used" >&2\nexit 134\n', encoding='utf-8')
    broken.chmod(0o755)

    result = _run(
        tmp_path,
        '--check',
        env={
            'PATH': f'{broken_bin}:{os.environ.get("PATH", "")}',
            'KB_TEST_REAL_PYTHON': sys.executable,
        },
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert '版本一致：2.0.0' in result.stdout
    assert 'broken python3' not in result.stderr


def test_kb_ver_check_rejects_upstream_doc_drift(tmp_path):
    _make_repo(tmp_path, upstream='2.0.0')
    assert _run(tmp_path, '2.0.1').returncode == 0
    path = tmp_path / 'kb-next' / 'docs' / 'UPSTREAM.md'
    path.write_text(
        path.read_text(encoding='utf-8').replace('找不到时回退 `2.0.1`', '找不到时回退 `2.0.0`'),
        encoding='utf-8',
    )

    result = _run(tmp_path, '--check')
    assert result.returncode == 1
    assert 'UPSTREAM.md' in result.stderr
