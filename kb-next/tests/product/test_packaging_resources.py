"""A-48：wheel 必须带上顶层资源（builtin/LICENSES/THIRD-PARTY-NOTICES）+ 内置 Runner manifest。"""
from __future__ import annotations

import glob
import tomllib
from pathlib import Path

from kb_core import config as kb_config

ROOT = Path(__file__).resolve().parents[2]


def _expected_files():
    files = set()
    for base in ('builtin', 'LICENSES'):
        for p in (ROOT / base).rglob('*'):
            if p.is_file():
                files.add(p.resolve())
    files.add((ROOT / 'THIRD-PARTY-NOTICES.md').resolve())
    return files


def test_pyproject_data_files_cover_all_top_level_resources():
    cfg = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
    data_files = cfg['tool']['setuptools']['data-files']
    covered = set()
    for patterns in data_files.values():
        for pattern in patterns:
            for hit in glob.glob(str(ROOT / pattern), recursive=True):
                p = Path(hit)
                if p.is_file():
                    covered.add(p.resolve())
    missing = sorted(str(p.relative_to(ROOT)) for p in _expected_files() - covered)
    assert not missing, f'data-files 漏了：{missing}'
    pkg_data = cfg['tool']['setuptools']['package-data']['langbot']
    assert 'pkg/agent/native/localagent/manifest.yaml' in pkg_data
    assert 'pkg/agent/native/localagent/components/runner/default.yaml' in pkg_data


def test_resource_roots_resolve_in_source_layout():
    builtin = Path(kb_config.BUILTIN_DIR)
    assert (builtin / 'extensions.json').is_file()
    assert (builtin / 'skills').is_dir()
    assert Path(kb_config.find_resource('LICENSES', directory=True)).is_dir()
    assert Path(kb_config.find_resource('THIRD-PARTY-NOTICES.md')).is_file()
