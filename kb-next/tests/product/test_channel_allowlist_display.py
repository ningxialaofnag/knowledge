"""B-27：白名单展示与入站门禁使用同一别名回退规则。"""
from __future__ import annotations

from langbot.pkg.product.channels import allowlist_peers


def test_allowlist_peers_falls_back_to_legacy_alias():
    assert allowlist_peers({'weixin': ['u1']}, 'wechat') == ['u1']
    assert allowlist_peers({'wechat': ['u2'], 'weixin': ['u1']}, 'wechat') == ['u2']
    assert allowlist_peers({'weixin': 'u1'}, 'wechat') == ['u1']
    assert allowlist_peers({}, 'wechat') == []
    assert allowlist_peers(None, 'wechat') == []
