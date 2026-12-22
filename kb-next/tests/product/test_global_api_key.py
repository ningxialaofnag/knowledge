"""B-25：保存/重建配置不能丢失 api.global_api_key；环境变量可覆盖。"""
from __future__ import annotations

from langbot.pkg.product.settings.generator import generate_config


def test_existing_global_api_key_is_preserved(tmp_path, monkeypatch):
    monkeypatch.delenv('API__GLOBAL_API_KEY', raising=False)
    cfg = generate_config(data_root=tmp_path, existing={'api': {'global_api_key': 'kb_test_key'}})
    assert cfg['api']['global_api_key'] == 'kb_test_key'


def test_env_global_api_key_overrides_existing(tmp_path, monkeypatch):
    monkeypatch.setenv('API__GLOBAL_API_KEY', 'kb_env_key')
    cfg = generate_config(data_root=tmp_path, existing={'api': {'global_api_key': 'kb_old_key'}})
    assert cfg['api']['global_api_key'] == 'kb_env_key'
