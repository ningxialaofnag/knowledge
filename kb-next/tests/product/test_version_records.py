"""A-37：版本记录与目录/清单一致。

钉住三处会随产品迭代漂移的记录：
  1. builtin/extensions.json 的内置技能数量必须等于 builtin/skills 与
     builtin/user_skills 的实际目录数；内置扩展版本跟随产品版本。
  2. kb-next/docs/UPSTREAM.md 的产品版本、SDK 版本必须与单一来源一致。
  3. sdk/SOURCE.json 的版本必须等于 sdk 包声明（pyproject / version.py）与
     UPSTREAM_SDK_VERSION。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from langbot.pkg.product.version import (
    PRODUCT_VERSION,
    UPSTREAM_SDK_VERSION,
    UPSTREAM_VERSION,
)

ROOT = Path(__file__).resolve().parents[2]


def _catalog():
    return json.loads((ROOT / 'builtin' / 'extensions.json').read_text(encoding='utf-8'))


def _skill_dirs(name):
    base = ROOT / 'builtin' / name
    return sorted(
        p.name for p in base.iterdir()
        if p.is_dir() and not p.name.startswith('.') and p.name != '__pycache__'
    )


def test_builtin_skill_count_matches_directories():
    skills = _skill_dirs('skills')
    users = _skill_dirs('user_skills')
    entry = next(e for e in _catalog()['extensions'] if e['id'] == 'builtin-skills')
    assert f'{len(skills)}+{len(users)}' in entry['name'], (entry['name'], len(skills), len(users))
    assert f'{len(skills)} 个内置' in entry['description'], entry['description']


def test_builtin_extension_versions_follow_product():
    builtin = [e for e in _catalog()['extensions'] if e.get('kind') == 'builtin']
    assert builtin, 'extensions.json 里没有内置扩展'
    bad = {e['id']: e.get('version') for e in builtin if e.get('version') != PRODUCT_VERSION}
    assert not bad, f'内置扩展版本应为 {PRODUCT_VERSION}：{bad}'


def test_upstream_doc_versions_match_single_source():
    text = (ROOT / 'docs' / 'UPSTREAM.md').read_text(encoding='utf-8')
    prod = re.search(r'\|\s*产品版本\s*\|\s*([0-9][0-9A-Za-z.\-]*)', text)
    assert prod and prod.group(1) == PRODUCT_VERSION, prod
    sdk = re.search(r'\|\s*LangBot Plugin SDK\s*\|\s*`langbot-plugin`\s*([0-9][0-9A-Za-z.\-]*)', text)
    assert sdk and sdk.group(1) == UPSTREAM_SDK_VERSION, sdk
    upstream = re.search(r'\|\s*上游版本\s*\|\s*(v[0-9][0-9A-Za-z.\-]*)', text)
    assert upstream and upstream.group(1) == UPSTREAM_VERSION, upstream
    assert f'找不到时回退 `{PRODUCT_VERSION}`' in text


def test_sdk_source_json_matches_sdk_package():
    source = json.loads((ROOT / 'sdk' / 'SOURCE.json').read_text(encoding='utf-8'))
    pyproject = (ROOT / 'sdk' / 'pyproject.toml').read_text(encoding='utf-8')
    version_py = (ROOT / 'sdk' / 'src' / 'langbot_plugin' / 'version.py').read_text(encoding='utf-8')
    declared = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.M)
    assert declared and declared.group(1) == source['version'], (declared, source)
    assert declared.group(1) == UPSTREAM_SDK_VERSION
    assert f'__version__ = "{source["version"]}"' in version_py
