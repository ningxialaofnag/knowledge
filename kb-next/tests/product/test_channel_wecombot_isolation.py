"""A-11：企业微信智能机器人（wecombot）与自建应用（wecom）的白名单/目录键隔离。"""

from __future__ import annotations

from langbot.pkg.product.channels import PLATFORM_CATALOG, ProductChannelService, normalize_platform


def _gate(allowlist: dict, platform: str, sender: str = 'u1'):
    return ProductChannelService.gate_decision(
        {'inbound_allowlist_json': allowlist, 'feature_flags_json': {}},
        platform=platform,
        sender_id=sender,
        chat_type='private',
    )


def test_wecombot_and_wecom_allowlists_are_isolated():
    assert normalize_platform('wecom-omni') == 'wecom'
    assert normalize_platform('wecombot-omni') == 'wecombot'
    assert normalize_platform('WecomAdapter') == 'wecom'
    assert normalize_platform('WecomBotAdapter') == 'wecombot'

    # 只给自建应用配了 owner，智能机器人不能被同一份清单放行。
    denied = _gate({'wecom': ['u1']}, 'WecomBotAdapter')
    assert denied['allowed'] is False
    assert denied['code'] == 'not_in_allowlist'

    # 反过来也一样。
    allowed = _gate({'wecombot': ['u1']}, 'WecomBotAdapter')
    assert allowed['allowed'] is True
    assert _gate({'wecombot': ['u1']}, 'WecomAdapter')['allowed'] is False


def test_catalog_ids_match_their_adapter_keys():
    by_id = {item['id']: item for item in PLATFORM_CATALOG}
    assert by_id['wecom']['adapter'] == 'wecom-omni'
    assert by_id['wecombot']['adapter'] == 'wecombot-omni'
    for item in PLATFORM_CATALOG:
        assert normalize_platform(item['adapter']) == item['id'], (item['id'], item['adapter'])
