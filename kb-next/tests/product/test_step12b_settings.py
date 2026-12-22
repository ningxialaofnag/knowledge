"""第 12B 步：字段归属、product_settings、生成物与旧 worker 投影回归。"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import yaml
from sqlalchemy.ext.asyncio import create_async_engine

from langbot.pkg.product.settings.generator import (
    write_generated_config,
)
from langbot.pkg.product.settings.legacy_projection import (
    LegacyProjectionError,
    decrypt_legacy_key,
    render_legacy_worker_config,
)
from langbot.pkg.product.settings.schema import (
    FIELD_OWNERSHIP,
    PRODUCT_SETTING_KEYS,
    SETTINGS_SECTIONS,
    public_schema,
)
from langbot.pkg.product.settings.store import (
    ProductSettingsError,
    ProductSettingsStore,
    normalize_values,
)

ROOT = Path(__file__).resolve().parents[2]


def test_schema_has_six_sections_and_single_write_owner() -> None:
    schema = public_schema()
    assert [section['id'] for section in schema['sections']] == [
        'models',
        'chat',
        'channels',
        'workflow',
        'extensions',
        'policy',
    ]
    assert len(schema['field_ownership']) == 16
    assert {row['id'] for row in schema['field_ownership']} == set(range(1, 17))
    product_rows = [row for row in schema['field_ownership'] if row['owner'] == 'product_settings']
    assert product_rows
    assert {key for row in product_rows for key in row.get('keys', [])} == set(PRODUCT_SETTING_KEYS)
    for row in FIELD_OWNERSHIP:
        assert row['writer']
        assert row['owner']
    for section in SETTINGS_SECTIONS:
        assert section['entries']


def test_product_settings_validation_rejects_unknown_and_bad_values() -> None:
    assert normalize_values({'run_timeout_seconds': 60}) == {'run_timeout_seconds': 60}
    assert normalize_values({'inbound_allowlist_json': {'wechat': ['u1']}}) == {
        'inbound_allowlist_json': {'wechat': ['u1']}
    }
    assert normalize_values({'feature_flags_json': {'attachment_only': True}}) == {
        'feature_flags_json': {'attachment_only': True}
    }
    for payload in (
        {'not_a_setting': 1},
        {'run_timeout_seconds': 0},
        {'run_timeout_seconds': '60'},
        {'max_audit_rounds': 3},
        {'product_name': ''},
        {'feature_flags_json': {'x': 'yes'}},
    ):
        try:
            normalize_values(payload)
        except ProductSettingsError:
            continue
        raise AssertionError(payload)


class _FakePersistence:
    def __init__(self, conn) -> None:
        self.conn = conn

    async def execute_async(self, statement):
        result = await self.conn.execute(statement)
        await self.conn.commit()
        return result


class _FakeAp:
    def __init__(self, conn) -> None:
        self.persistence_mgr = _FakePersistence(conn)
        self.logger = None


def test_product_settings_store_roundtrip_and_single_writer(tmp_path: Path) -> None:
    async def _run(tmp: Path) -> None:
        from langbot.pkg.entity.persistence.product import ProductSchemaMeta, ProductSetting

        engine = create_async_engine(f'sqlite+aiosqlite:///{tmp / "langbot.db"}')
        async with engine.begin() as conn:
            await conn.run_sync(lambda sync: ProductSetting.__table__.create(sync, checkfirst=True))
            await conn.run_sync(lambda sync: ProductSchemaMeta.__table__.create(sync, checkfirst=True))
        async with engine.connect() as conn:
            store = ProductSettingsStore(_FakeAp(conn))
            values = await store.write(
                {
                    'run_timeout_seconds': 1234,
                    'max_audit_rounds': 1,
                    'product_name': '测试中枢',
                    'inbound_allowlist_json': {'wechat': ['u1']},
                }
            )
            assert values['run_timeout_seconds'] == 1234
            assert values['max_audit_rounds'] == 1
            assert values['product_name'] == '测试中枢'
            assert values['inbound_allowlist_json'] == {'wechat': ['u1']}
            assert (await store.values())['max_audit_rounds'] == 1
            await store.set_meta('projection', {'sha': 'abc'})
            assert (await store.meta())['projection'] == {'sha': 'abc'}
            await store.write({'run_timeout_seconds': None})
            assert (
                (await store.values())['run_timeout_seconds']
                == PRODUCT_SETTING_KEYS['run_timeout_seconds']['default']
            )
        await engine.dispose()

    asyncio.run(_run(tmp_path))


def test_generated_config_overwrites_manual_edits_and_keeps_identity(tmp_path: Path, monkeypatch) -> None:
    for key in ('PRODUCT_PORT', 'API__PORT', 'PRODUCT_HOST', 'API__HOST', 'PLUGIN__ENABLE', 'BOX__ENABLED'):
        monkeypatch.delenv(key, raising=False)
    root = tmp_path / 'product-data'
    root.mkdir()
    (root / 'config.yaml').write_text(
        yaml.safe_dump({'system': {'instance_id': 'stable-id', 'recovery_key': 'KEEPME', 'jwt': {'secret': 'sec'}}}),
        encoding='utf-8',
    )
    first = write_generated_config(data_root=root)
    cfg = yaml.safe_load((root / 'config.yaml').read_text(encoding='utf-8'))
    assert cfg['system']['instance_id'] == 'stable-id'
    assert cfg['system']['recovery_key'] == 'KEEPME'
    assert cfg['system']['jwt']['secret'] == 'sec'
    assert cfg['api']['host'] == '127.0.0.1'
    assert cfg['api']['port'] == 8765
    assert cfg['plugin']['enable_marketplace'] is True
    assert cfg['space']['disable_telemetry'] is False
    assert cfg['space']['url'] == 'https://space.langbot.app'
    assert cfg['database']['sqlite']['path'] == str(root / 'langbot.db')
    assert cfg['skills']['root'] == str(root / 'skills')
    assert 'cloud' not in cfg

    edited = yaml.safe_load((root / 'config.yaml').read_text(encoding='utf-8'))
    edited['api']['host'] = '0.0.0.0'
    edited['plugin']['enable_marketplace'] = False
    edited['space']['disable_telemetry'] = True
    edited['space']['url'] = 'https://example.invalid/'
    edited['cloud'] = {'banner': {'enabled': True}}
    (root / 'config.yaml').write_text(yaml.safe_dump(edited), encoding='utf-8')
    second = write_generated_config(data_root=root)
    cfg2 = yaml.safe_load((root / 'config.yaml').read_text(encoding='utf-8'))
    assert cfg2['api']['host'] == '127.0.0.1'
    assert cfg2['plugin']['enable_marketplace'] is True
    assert cfg2['space']['disable_telemetry'] is False
    assert cfg2['space']['url'] == 'https://space.langbot.app'
    assert 'cloud' not in cfg2
    assert second['sha256'] == first['sha256']  # 手改内容被忽略，生成结果稳定
    third = write_generated_config(data_root=root)
    assert third['sha256'] == second['sha256']


def test_env_configures_space_and_marketplace_while_host_stays_local(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv('API__HOST', '0.0.0.0')
    monkeypatch.setenv('SPACE__DISABLE_TELEMETRY', 'true')
    monkeypatch.setenv('PLUGIN__ENABLE_MARKETPLACE', 'false')
    monkeypatch.setenv('SPACE__URL', 'https://market.example.test')
    monkeypatch.setenv('CLOUD__BANNER__ENABLED', 'true')
    root = tmp_path / 'product-data'
    root.mkdir()
    write_generated_config(data_root=root)
    cfg = yaml.safe_load((root / 'config.yaml').read_text(encoding='utf-8'))
    assert cfg['api']['host'] == '127.0.0.1'
    assert cfg['space']['disable_telemetry'] is True
    assert cfg['plugin']['enable_marketplace'] is False
    assert cfg['space']['url'] == 'https://market.example.test'
    assert 'cloud' not in cfg


def test_only_settings_store_writes_product_settings_table() -> None:
    offenders = []
    for path in (ROOT / 'src' / 'langbot' / 'pkg').rglob('*.py'):
        if path.name == 'store.py' and path.parent.name == 'settings':
            continue
        text = path.read_text(encoding='utf-8')
        import re

        if re.search(r'\bProductSetting\b', text) and ('insert(' in text or 'update(' in text or 'delete(' in text):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
    # API 与启动接线只能通过白名单存储服务，不直接写表。
    for relative in ('src/langbot/pkg/product/settings/api.py', 'src/langbot/pkg/core/stages/build_app.py'):
        text = (ROOT / relative).read_text(encoding='utf-8')
        import re
        assert not re.search(r'\bProductSetting\b', text)


def test_legacy_projection_roundtrip_and_hash(tmp_path: Path) -> None:
    product_root = tmp_path / 'product'
    legacy_root = tmp_path / 'legacy'
    product_root.mkdir()
    (legacy_root / 'data' / 'config').mkdir(parents=True)
    db = product_root / 'langbot.db'
    with sqlite3.connect(db) as conn:
        conn.execute(
            'create table model_providers (uuid text, name text, requester text, base_url text, api_keys text)'
        )
        conn.execute('create table llm_models (uuid text, provider_uuid text, name text, prefered_ranking int)')
        conn.execute('create table workspace_metadata (workspace_uuid text, key text, value text)')
        conn.execute('create table product_schema_meta (key text primary key, value_json text, updated_at text)')
        conn.execute(
            'insert into model_providers values (?,?,?,?,?)',
            (
                'p1',
                'knowledgehub-deepseek',
                'deepseek-chat-completions',
                'https://api.deepseek.com',
                json.dumps(['sk-test-secret']),
            ),
        )
        conn.execute('insert into llm_models values (?,?,?,?)', ('uuid-chat', 'p1', 'deepseek-chat', 2))
        conn.execute('insert into llm_models values (?,?,?,?)', ('uuid-reasoner', 'p1', 'deepseek-reasoner', 1))
        conn.execute('insert into workspace_metadata values (?,?,?)', ('w1', 'starred_llm_model', 'uuid-reasoner'))
        conn.commit()
    (legacy_root / 'data' / 'config' / 'system.json').write_text(
        json.dumps({'ai': {'model': 'old', 'temperature': 0.2, 'max_tokens': 4000}}), encoding='utf-8'
    )
    result = render_legacy_worker_config(product_data_root=product_root, legacy_root=legacy_root)
    models = json.loads((legacy_root / 'data' / 'config' / 'models.json').read_text(encoding='utf-8'))
    system = json.loads((legacy_root / 'data' / 'config' / 'system.json').read_text(encoding='utf-8'))
    assert result['default_model'] == 'deepseek-reasoner'
    assert models['providers']['deepseek']['baseUrl'] == 'https://api.deepseek.com'
    assert models['providers']['deepseek']['models'] == ['deepseek-chat', 'deepseek-reasoner']
    enc = models['providers']['deepseek']['apiKeyEnc']
    assert enc.startswith('enc:v1:') and 'sk-test-secret' not in enc
    assert decrypt_legacy_key(legacy_root, enc) == 'sk-test-secret'
    assert system['ai']['model'] == 'deepseek-reasoner'
    assert system['ai']['temperature'] == 0.2
    with sqlite3.connect(db) as conn:
        meta = dict(conn.execute('select key, value_json from product_schema_meta'))
    assert meta['legacy_worker_default_model'] == 'deepseek-reasoner'
    assert meta['legacy_worker_projection_sha256'] == result['projection_sha256']
    # 手工改投影后重跑会被覆盖
    (legacy_root / 'data' / 'config' / 'models.json').write_text('{"hacked": true}', encoding='utf-8')
    rerun = render_legacy_worker_config(product_data_root=product_root, legacy_root=legacy_root)
    assert rerun['models_sha256'] == result['models_sha256']
    assert json.loads((legacy_root / 'data' / 'config' / 'models.json').read_text(encoding='utf-8'))['providers']


def test_legacy_projection_refuses_empty_settings(tmp_path: Path) -> None:
    product_root = tmp_path / 'product'
    legacy_root = tmp_path / 'legacy'
    product_root.mkdir()
    (legacy_root / 'data' / 'config').mkdir(parents=True)
    db = product_root / 'langbot.db'
    with sqlite3.connect(db) as conn:
        conn.execute(
            'create table model_providers (uuid text, name text, requester text, base_url text, api_keys text)'
        )
        conn.execute('create table llm_models (uuid text, provider_uuid text, name text, prefered_ranking int)')
        conn.commit()
    try:
        render_legacy_worker_config(product_data_root=product_root, legacy_root=legacy_root)
    except LegacyProjectionError:
        pass
    else:
        raise AssertionError('empty model settings must not overwrite legacy projection')
    assert not (legacy_root / 'data' / 'config' / 'models.json').exists()
