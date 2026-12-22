"""B-24：保存设置不应把已配置的回调前缀重置成 127.0.0.1。"""
from __future__ import annotations

from langbot.pkg.product.settings.generator import _apply_env_defaults


def _cfg(**api):
    base = {'port': 8765}
    base.update(api)
    return {'api': base, 'plugin': {}, 'box': {}}


def test_preserve_configured_webhook_prefix(monkeypatch):
    monkeypatch.delenv('API__WEBHOOK_PREFIX', raising=False)
    cfg = _cfg(webhook_prefix='http://192.168.1.18:8765')
    _apply_env_defaults(cfg)
    assert cfg['api']['webhook_prefix'] == 'http://192.168.1.18:8765'


def test_env_webhook_prefix_overrides(monkeypatch):
    monkeypatch.setenv('API__WEBHOOK_PREFIX', 'https://kb.example.com')
    cfg = _cfg(webhook_prefix='http://192.168.1.18:8765')
    _apply_env_defaults(cfg)
    assert cfg['api']['webhook_prefix'] == 'https://kb.example.com'


def test_no_configured_prefix_falls_back_to_loopback(monkeypatch):
    monkeypatch.delenv('API__WEBHOOK_PREFIX', raising=False)
    cfg = _cfg()
    _apply_env_defaults(cfg)
    assert cfg['api']['webhook_prefix'] == 'http://127.0.0.1:8765'
