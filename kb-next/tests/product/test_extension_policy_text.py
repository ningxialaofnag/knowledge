"""A-49：SPDX 准入政策与扩展中心 API/页面说明一致。"""
from __future__ import annotations

from pathlib import Path

from langbot.pkg.product.extensions import EXTENSION_POLICY_NOTE, load_catalog, valid_license

ROOT = Path(__file__).resolve().parents[2]


def test_valid_license_follows_documented_spdx_policy():
    for value in ('MIT', 'Apache-2.0', 'BSD-3-Clause', 'GPL-3.0-only', 'MPL-2.0', 'ISC'):
        assert valid_license(value), value
    for value in ('', None, 'UNKNOWN', 'NOASSERTION', 'NONE', 'PROPRIETARY', 'CUSTOM',
                  'MIT OR Apache-2.0', 'not a license', 'NOT-A-REAL-LICENSE', 'Foo'):
        assert not valid_license(value), value


def test_policy_text_states_spdx_and_catalog_scope():
    text = EXTENSION_POLICY_NOTE
    assert 'SPDX' in text and 'UNKNOWN/NOASSERTION' in text
    assert '2 个开源示例插件' in text
    assert '不提供在线市场后台' in text
    html = (ROOT / 'src' / 'langbot' / 'templates_user' / 'main.html').read_text(encoding='utf-8')
    assert 'SPDX' in html and '2 个开源示例插件' in html
    assert '不启用在线市场后台' in html


def test_catalog_plugin_count_matches_the_stated_two_examples():
    entries, invalid = load_catalog()
    assert invalid == []
    plugins = [entry for entry in entries if entry.get('kind') == 'plugin']
    assert len(plugins) == 2, [entry['id'] for entry in plugins]
    builtin = [entry for entry in entries if entry.get('kind') == 'builtin']
    assert len(builtin) == 5
    assert all(valid_license(entry['license']) for entry in entries)
    doc = (ROOT / 'docs' / 'EXTENSION-LICENSE-POLICY.md').read_text(encoding='utf-8')
    assert '2 个开源示例插件' in doc and 'SPDX' in doc
