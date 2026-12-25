"""S-569/S-570：发布脚本的仓库根应跟随脚本位置，而不是写死 ~/知识中枢。

演练：在隔离副本里改版本后，未修的 kb_release.py --check-docs 仍报主仓的版本。
"""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / 'scripts'


def _make_repo(tmp_path: Path, version: str = '2.0.1') -> Path:
    (tmp_path / 'scripts').mkdir(parents=True, exist_ok=True)
    for name in ('kb_release.py', 'kb_download_page.py'):
        shutil.copy2(SCRIPTS / name, tmp_path / 'scripts' / name)
    (tmp_path / 'config.py').write_text(
        f"VERSION = _env('KB_VERSION', '{version}')\n", encoding='utf-8')
    (tmp_path / 'CHANGELOG.md').write_text(
        f'# 更新日志\n\n## [{version}] - 2026-12-26\n\n- 演练\n', encoding='utf-8')
    # 副本里写一个主仓没有的旧版本号：只有真正读副本 README 才会报它
    (tmp_path / 'README.md').write_text(
        '[下载](https://example.invalid/releases/download/v9.8.7/x.dmg)\n', encoding='utf-8')
    return tmp_path


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_release_docs_check_uses_script_repo(tmp_path):
    repo = _make_repo(tmp_path)
    module = _load(repo / 'scripts' / 'kb_release.py', 'kb_release_under_test')

    assert Path(module.REPO) == repo.resolve()
    assert module.check_docs('2.0.1') == [('README.md', '9.8.7', '发行版直链')]

    result = subprocess.run(
        [sys.executable, str(repo / 'scripts' / 'kb_release.py'), '--check-docs'],
        cwd=repo, capture_output=True, text=True)
    assert result.returncode == 1
    assert '2.0.1' in result.stdout and '9.8.7' in result.stdout


def test_download_page_uses_script_repo(tmp_path):
    repo = _make_repo(tmp_path)
    module = _load(repo / 'scripts' / 'kb_download_page.py', 'kb_download_page_under_test')

    assert Path(module.REPO) == repo.resolve()
    assert Path(module.PAGE) == repo.resolve() / 'docs' / '下载.md'
    assert Path(module.CFG) == repo.resolve() / 'config.py'
