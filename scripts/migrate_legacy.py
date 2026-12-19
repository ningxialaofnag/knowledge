#!/usr/bin/env python3
"""旧知识中枢配置 → 产品 LangBot 实体的迁移入口（第 13 步先实现 models）。

用法::

    python scripts/migrate_legacy.py models --legacy-root /path/to/rag-stack \
        --product-data-root /path/to/rag-stack/data/product

密钥从旧 ``models.json`` + ``.models_secret`` 在进程内还原，只写入产品模型表；
输出只打印 UUID 与“key 已设置”，不打印密钥。迁移完成会生成旧 worker 的
``models.json`` / ``ai.model`` 单向兼容投影并记录哈希。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))

PROVIDER_NAME = 'knowledgehub-deepseek'
DEFAULT_MODEL = 'deepseek-v4-flash'
REQUESTER = 'deepseek-chat-completions'


class MigrationError(RuntimeError):
    pass


def _legacy_deepseek(legacy_root: Path) -> dict[str, Any]:
    path = legacy_root / 'data' / 'config' / 'models.json'
    if not path.is_file():
        raise MigrationError(f'旧模型配置不存在：{path}')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationError(f'旧模型配置无法解析：{exc}') from exc
    providers = data.get('providers') if isinstance(data, dict) else None
    if not isinstance(providers, dict) or not providers:
        raise MigrationError('旧模型配置没有 provider')
    chosen_key = ''
    chosen: dict[str, Any] = {}
    for key, value in providers.items():
        if not isinstance(value, dict):
            continue
        kind = str(value.get('type') or '').lower()
        name = str(value.get('name') or '').lower()
        base = str(value.get('baseUrl') or value.get('base_url') or '').lower()
        if 'deepseek' in kind or 'deepseek' in name or 'api.deepseek.com' in base or 'deepseek' in str(key).lower():
            chosen_key, chosen = str(key), value
            break
    if not chosen:
        raise MigrationError('旧模型配置没有 DeepSeek provider')
    models = chosen.get('models') if isinstance(chosen.get('models'), list) else []
    model_name = str(models[0]) if models else DEFAULT_MODEL
    api_key_enc = str(chosen.get('apiKeyEnc') or '')
    if not api_key_enc:
        raise MigrationError('旧 DeepSeek provider 没有 apiKeyEnc')
    return {
        'legacy_key': chosen_key,
        'model_name': model_name or DEFAULT_MODEL,
        'base_url': str(chosen.get('baseUrl') or chosen.get('base_url') or 'https://api.deepseek.com').rstrip('/'),
        'api_key_enc': api_key_enc,
    }


def _decrypt_key(legacy_root: Path, token: str) -> str:
    from langbot.pkg.product.settings.legacy_projection import decrypt_legacy_key

    key = decrypt_legacy_key(legacy_root, token)
    if not key:
        raise MigrationError('旧 DeepSeek 密钥无法解密或为空')
    return key


async def _migrate_models(legacy_root: Path, product_root: Path, *, force_default: bool = False) -> dict[str, Any]:
    from langbot.pkg.product.settings.generator import write_generated_config
    from langbot.pkg.product.settings.legacy_projection import render_legacy_worker_config

    legacy_root = legacy_root.expanduser().resolve()
    product_root = product_root.expanduser().resolve()
    legacy = _legacy_deepseek(legacy_root)
    product_root.mkdir(parents=True, exist_ok=True)
    os.environ['LANGBOT_DATA_ROOT'] = str(product_root)
    os.environ['KB_ROOT'] = str(legacy_root)
    os.environ.setdefault('KB_DATA_DIR', str(legacy_root / 'data'))
    os.environ.setdefault('KB_SOURCES_DIR', str(legacy_root / 'sources'))
    os.environ.setdefault('KB_OUTPUT_DIR', str(legacy_root / 'outputs'))
    os.environ.setdefault('PLUGIN__ENABLE', 'false')
    os.environ.setdefault('BOX__ENABLED', 'false')
    write_generated_config(data_root=product_root)
    previous_cwd = os.getcwd()
    os.chdir(legacy_root)
    ap = None
    try:
        from langbot.pkg.core import boot

        ap = await boot.make_app(asyncio.get_running_loop())
        webchat = ap.product_web_chat
        context = await webchat._request_context()

        api_key = _decrypt_key(legacy_root, legacy['api_key_enc'])
        providers = await ap.provider_service.get_providers(context, include_secret=False)
        provider = next(
            (row for row in providers if str(row.get('name') or '') == PROVIDER_NAME),
            None,
        )
        provider_uuid = str(provider.get('uuid') or '') if provider else ''
        provider_created = False
        if not provider_uuid:
            provider_uuid = await ap.provider_service.create_provider(
                context,
                {
                    'name': PROVIDER_NAME,
                    'requester': REQUESTER,
                    'base_url': legacy['base_url'],
                    'api_keys': [api_key],
                },
            )
            provider_created = True
        else:
            # 迁移不重复创建；已有 provider 不改动密钥。仅保证 base_url 不为空。
            current = await ap.provider_service.get_provider(context, provider_uuid, include_secret=False)
            if current is not None and not str(current.get('base_url') or '').strip():
                await ap.provider_service.update_provider(
                    context, provider_uuid, {'base_url': legacy['base_url']}
                )

        models = await ap.llm_model_service.get_llm_models(context, include_secret=False)
        model = next(
            (
                row
                for row in models
                if str(row.get('provider_uuid') or '') == provider_uuid
                and str(row.get('name') or '') == legacy['model_name']
            ),
            None,
        )
        model_uuid = str(model.get('uuid') or '') if model else ''
        model_created = False
        if not model_uuid:
            model_uuid = await ap.llm_model_service.create_llm_model(
                context,
                {
                    'name': legacy['model_name'],
                    'provider_uuid': provider_uuid,
                    'abilities': ['func_call', 'reasoning'],
                    'extra_args': {},
                },
                auto_set_to_default_pipeline=False,
            )
            model_created = True

        current_default = await ap.llm_model_service.get_default_model(context)
        default_changed = False
        if force_default or not current_default:
            await ap.llm_model_service.set_default_model(context, model_uuid)
            default_changed = True
        default_uuid = await ap.llm_model_service.get_default_model(context)

        bindings = await ap.product_models.bind_unset_targets(model_uuid)
        projection = await ap.product_model_sync.after_change('models.migrate')
        if projection is None:
            projection = await asyncio.to_thread(
                render_legacy_worker_config,
                product_data_root=product_root,
                legacy_root=legacy_root,
            )
        return {
            'ok': True,
            'provider': {
                'uuid': provider_uuid,
                'name': PROVIDER_NAME,
                'created': provider_created,
                'key_set': True,
            },
            'model': {
                'uuid': model_uuid,
                'name': legacy['model_name'],
                'created': model_created,
            },
            'default_model_uuid': str(default_uuid or ''),
            'default_changed': bool(default_changed),
            'bindings': bindings,
            'projection': {
                'ok': bool(projection.get('ok')) if isinstance(projection, dict) else False,
                'projection_sha256': (
                    projection.get('projection_sha256') if isinstance(projection, dict) else ''
                ),
                'default_model': (
                    projection.get('default_model') if isinstance(projection, dict) else ''
                ),
            },
        }
    finally:
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:  # noqa: BLE001 - 关闭失败不改写迁移结果
                pass
        os.chdir(previous_cwd)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='旧知识中枢配置迁移（产品 LangBot）')
    sub = parser.add_subparsers(dest='command', required=True)
    models = sub.add_parser('models', help='迁移旧 models.json 的 DeepSeek provider/模型')
    models.add_argument('--legacy-root', default=os.environ.get('KB_ROOT') or '')
    models.add_argument('--product-data-root', default=os.environ.get('LANGBOT_DATA_ROOT') or '')
    models.add_argument('--force-default', action='store_true', help='把工作区默认改回导入模型')
    models.add_argument('--json', action='store_true')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command != 'models':
        print('FAIL: 不支持的命令', file=sys.stderr)
        return 2
    legacy_root = Path(args.legacy_root).expanduser() if args.legacy_root else None
    if legacy_root is None:
        print('FAIL: 需要 --legacy-root 或 KB_ROOT', file=sys.stderr)
        return 2
    product_root = (
        Path(args.product_data_root).expanduser()
        if args.product_data_root
        else legacy_root / 'data' / 'product'
    )
    try:
        result = asyncio.run(
            _migrate_models(legacy_root, product_root, force_default=bool(args.force_default))
        )
    except MigrationError as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - 不打印堆栈中可能出现的请求内容
        print(f'FAIL: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            'OK: 已迁移 provider={uuid} model={model} key已设置；默认={default}；'
            '绑定 chat_agent={chat} writing_roles={writing}；投影={sha}'.format(
                uuid=result['provider']['uuid'],
                model=result['model']['name'],
                default=result['default_model_uuid'],
                chat=result['bindings'].get('chat_agent'),
                writing=result['bindings'].get('writing_roles'),
                sha=str(result['projection'].get('projection_sha256') or '')[:16],
            )
        )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
