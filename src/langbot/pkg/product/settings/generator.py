"""生成 LangBot ``config.yaml``（第 12B 步）。

config.yaml 是生成物：来源为模板 + 环境 + 产品安全默认值。任何手工修改都会在
下次启动或设置写回时被覆盖。产品设置（product_settings）中的全局开关不写入
config.yaml（手册 4.3 禁止），而是由产品路由/工作流读取。
"""

from __future__ import annotations

import copy
import datetime
import hashlib
import os
import sqlite3
from pathlib import Path
from typing import Any

import yaml

from ...utils import paths

CONFIG_FILENAME = 'config.yaml'
DB_FILENAME = 'langbot.db'
SAFE_DEFAULTS: dict[str, Any] = {
    'api': {
        'host': '127.0.0.1',
        'port': 8765,
        'webui_url': '',
    },
    'plugin': {
        'enable': True,
        'enable_marketplace': False,
        'runtime_ops': {'enabled': False},
    },
    'space': {
        'url': '',
        'models_gateway_api_url': '',
        'oauth_authorize_url': '',
        'disable_telemetry': True,
        'disable_release_check': True,
        'disable_models_service': True,
        'execution_trace': 'off',
    },
    'box': {'enabled': True, 'backend': 'local'},
    'skills': {'persistence': 'filesystem'},
    'storage': {'use': 'local'},
    'database': {'use': 'sqlite'},
}


class ProductConfigError(RuntimeError):
    pass


def data_root_path(data_root: Path | str | None = None) -> Path:
    root = Path(data_root) if data_root is not None else Path(paths.get_data_root())
    return root.expanduser().resolve()


def config_path(data_root: Path | str | None = None) -> Path:
    return data_root_path(data_root) / CONFIG_FILENAME


def database_path(data_root: Path | str | None = None) -> Path:
    return data_root_path(data_root) / DB_FILENAME


def _deep_merge(target: dict[str, Any], defaults: dict[str, Any]) -> None:
    for key, value in defaults.items():
        if key not in target or not isinstance(target[key], dict) or not isinstance(value, dict):
            target[key] = copy.deepcopy(value)
            continue
        _deep_merge(target[key], value)


def _template() -> dict[str, Any]:
    from importlib import resources

    text = resources.files('langbot.templates').joinpath(CONFIG_FILENAME).read_text(encoding='utf-8')
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ProductConfigError('config 模板不是映射')
    return data


def _existing(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
    except (OSError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def _identity(existing: dict[str, Any]) -> dict[str, Any]:
    """保留实例身份与随机密钥，避免每次生成换掉登录/恢复密钥。"""
    source = existing.get('system')
    if not isinstance(source, dict):
        return {}
    kept: dict[str, Any] = {}
    for key in ('instance_id', 'recovery_key'):
        if isinstance(source.get(key), str) and source[key]:
            kept[key] = source[key]
    jwt = source.get('jwt')
    if isinstance(jwt, dict) and isinstance(jwt.get('secret'), str) and jwt['secret']:
        kept['jwt'] = {'secret': jwt['secret']}
    return kept


def _env_int(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, '') or default)
    except (TypeError, ValueError):
        return default
    return value if 1 <= value <= 65535 else default


def _apply_env_defaults(cfg: dict[str, Any]) -> None:
    port = _env_int('PRODUCT_PORT', _env_int('API__PORT', int(cfg['api'].get('port') or 8765)))
    host = os.environ.get('PRODUCT_HOST', '').strip() or os.environ.get('API__HOST', '').strip() or '127.0.0.1'
    cfg['api']['host'] = host
    cfg['api']['port'] = port
    webhook_prefix = os.environ.get('API__WEBHOOK_PREFIX', '').strip()
    if webhook_prefix:
        cfg['api']['webhook_prefix'] = webhook_prefix
    else:
        cfg['api']['webhook_prefix'] = f'http://127.0.0.1:{port}'
    if os.environ.get('PLUGIN__ENABLE', '').strip().lower() in ('false', '0', 'no', 'off'):
        cfg['plugin']['enable'] = False
    if os.environ.get('BOX__ENABLED', '').strip().lower() in ('false', '0', 'no', 'off'):
        cfg['box']['enabled'] = False


def _apply_runtime_env_overrides(cfg: dict[str, Any]) -> dict[str, Any]:
    """应用 LangBot 的通用 ``SECTION__KEY`` 环境变量覆盖（与启动加载一致）。"""
    try:
        from ...core.stages.load_config import _apply_env_overrides_to_config
    except Exception:
        return cfg
    try:
        return _apply_env_overrides_to_config(cfg)
    except Exception:
        return cfg


def enforce_safe_baseline(cfg: dict[str, Any]) -> None:
    """环境也不能把云端/市场/遥测重新打开；监听地址固定本机。"""
    cfg.pop('cloud', None)
    api = cfg.setdefault('api', {})
    api['host'] = '127.0.0.1'
    space = cfg.setdefault('space', {})
    space['url'] = ''
    space['models_gateway_api_url'] = ''
    space['oauth_authorize_url'] = ''
    space['disable_telemetry'] = True
    space['disable_release_check'] = True
    space['disable_models_service'] = True
    space['execution_trace'] = 'off'
    plugin = cfg.setdefault('plugin', {})
    plugin['enable_marketplace'] = False
    runtime_ops = plugin.setdefault('runtime_ops', {})
    if isinstance(runtime_ops, dict):
        runtime_ops['enabled'] = False


def _apply_paths(cfg: dict[str, Any], root: Path) -> None:
    cfg['database'].setdefault('sqlite', {})
    cfg['database']['sqlite']['path'] = str(root / DB_FILENAME)
    cfg['skills']['root'] = str(root / 'skills')
    cfg['storage'].setdefault('local', {})
    # storage.root 在部分 LangBot 版本里可省略；统一放到产品数据根下。
    if isinstance(cfg['storage'].get('local'), dict):
        cfg['storage']['local'].setdefault('root', str(root / 'storage'))


def generate_config(
    *,
    data_root: Path | str | None = None,
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root = data_root_path(data_root)
    cfg = _template()
    old = existing if isinstance(existing, dict) else _existing(root / CONFIG_FILENAME)
    _deep_merge(cfg, SAFE_DEFAULTS)
    _apply_paths(cfg, root)
    _apply_env_defaults(cfg)
    identity = _identity(old)
    if identity:
        cfg.setdefault('system', {}).update(identity)
    cfg = _apply_runtime_env_overrides(cfg)
    enforce_safe_baseline(cfg)
    # 产品设置不是 config 字段；这里只做一次安全校验，确保没有把云端开关带回来。
    space = cfg.get('space') or {}
    if space.get('url') or space.get('models_gateway_api_url') or space.get('oauth_authorize_url'):
        raise ProductConfigError('生成的 config 仍包含云端地址')
    return cfg


def _record_meta(root: Path, key: str, value: str) -> None:
    db = root / DB_FILENAME
    if not db.is_file():
        return
    try:
        with sqlite3.connect(str(db), timeout=2) as conn:
            table = conn.execute(
                "select name from sqlite_master where type='table' and name='product_schema_meta'"
            ).fetchone()
            if not table:
                return
            conn.execute(
                'insert into product_schema_meta(key, value_json, updated_at) values(?, ?, ?) '
                'on conflict(key) do update set value_json=excluded.value_json, updated_at=excluded.updated_at',
                (key, value, datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat(' ')),
            )
            conn.commit()
    except sqlite3.Error:
        return


def write_generated_config(
    *,
    data_root: Path | str | None = None,
    settings_values: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """原子写入生成的 config.yaml，并记录哈希。

    ``settings_values`` 目前只用于未来需要映射到 LangBot 配置的产品字段；
    当前六个白名单键均不直接写入 config（手册 4.3 禁止产品开关进入 config）。
    """
    del settings_values
    root = data_root_path(data_root)
    root.mkdir(parents=True, exist_ok=True)
    for name in ('labels', 'metadata', 'logs', 'storage', 'temp', 'skills'):
        (root / name).mkdir(parents=True, exist_ok=True)
    cfg = generate_config(data_root=root)
    text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)
    path = root / CONFIG_FILENAME
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
    _record_meta(root, 'generated_config_sha256', digest)
    from .schema import FIELD_OWNERSHIP_VERSION

    _record_meta(root, 'field_ownership_version', FIELD_OWNERSHIP_VERSION)
    return {'path': str(path), 'sha256': digest, 'config': cfg}


def read_product_settings_sync(data_root: Path | str | None = None) -> dict[str, Any]:
    """在启动/工作线程同步读取 product_settings（没有表时返回空）。"""
    db = database_path(data_root)
    if not db.is_file():
        return {}
    result: dict[str, Any] = {}
    try:
        with sqlite3.connect(str(db), timeout=2) as conn:
            table = conn.execute(
                "select name from sqlite_master where type='table' and name='product_settings'"
            ).fetchone()
            if not table:
                return {}
            for key, value_json in conn.execute('select key, value_json from product_settings'):
                try:
                    result[str(key)] = __import__('json').loads(value_json)
                except (TypeError, ValueError):
                    continue
    except sqlite3.Error:
        return {}
    return result


def read_setting_sync(key: str, default: Any = None, *, data_root: Path | str | None = None) -> Any:
    if key not in read_product_settings_sync(data_root):
        return default
    return read_product_settings_sync(data_root)[key]
