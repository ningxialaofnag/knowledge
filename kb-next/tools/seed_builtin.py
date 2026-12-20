#!/usr/bin/env python3
"""把 builtin 的 11 个内置 Skill + 1 个用户 Skill 发布到产品 SkillRepository。

产品运行时使用 ``skills.root``（文件系统模式）下的 Workspace 命名空间；本脚本
只做种子发布，不修改旧 ``rag-stack`` 的 Skill 原件，也不把 ``builtin`` 目录当
运行时 Skill 仓库。默认只补缺失项；``--force`` 才会用新种子重发已有 Skill。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
for path in (SRC,):
    value = str(path)
    if value not in sys.path:
        sys.path.insert(0, value)

from langbot_plugin.skill_store import SkillStore, skill_namespace  # noqa: E402

from langbot.pkg.product.skills import (  # noqa: E402
    _data_payload,
    _zip_package,
    builtin_skill_specs,
)
from langbot.pkg.workspace.identity import workspace_uuid_from_instance_id  # noqa: E402


def _read_yaml(path: Path) -> dict:
    try:
        import yaml

        value = yaml.safe_load(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def resolve_data_root(value: str | None) -> Path:
    if value:
        return Path(value).expanduser().resolve()
    env = os.environ.get('LANGBOT_DATA_ROOT', '').strip()
    if env:
        return Path(env).expanduser().resolve()
    return (ROOT.parent / 'kb-next-dev' / 'langbot-data').resolve()


def resolve_skills_root(data_root: Path, explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get('SKILLS__ROOT', '').strip()
    if env:
        return Path(env).expanduser().resolve()
    cfg = _read_yaml(data_root / 'config.yaml').get('skills') or {}
    configured = str((cfg or {}).get('root') or '').strip()
    if configured:
        path = Path(configured).expanduser()
        if path.is_absolute():
            return path.resolve()
    return (data_root / 'skills').resolve()


def resolve_instance_id(data_root: Path, explicit: str | None) -> str:
    if explicit:
        return explicit.strip()
    labels = data_root / 'labels' / 'instance_id.json'
    if labels.is_file():
        try:
            value = json.loads(labels.read_text(encoding='utf-8')).get('instance_id')
            if isinstance(value, str) and value.strip():
                return value.strip()
        except (OSError, ValueError):
            pass
    config = _read_yaml(data_root / 'config.yaml').get('system') or {}
    value = str((config or {}).get('instance_id') or '').strip()
    if value:
        return value
    raise SystemExit('无法确定 instance_id：请先启动一次产品核心，或传 --instance-id')


def seed(args) -> dict:
    data_root = resolve_data_root(args.data_root)
    cfg = _read_yaml(data_root / 'config.yaml').get('skills') or {}
    persistence = str((cfg or {}).get('persistence') or '').strip()
    if persistence and persistence != 'filesystem':
        raise SystemExit(
            f'config.yaml 的 skills.persistence={persistence}；seed_builtin.py 只发布文件系统仓库，'
            '请把产品配置设为 filesystem 后重试（或改由完整核心发布）。'
        )
    skills_root = resolve_skills_root(data_root, args.skills_root)
    instance_id = resolve_instance_id(data_root, args.instance_id)
    workspace_uuid = args.workspace_uuid or workspace_uuid_from_instance_id(instance_id)
    namespace = skill_namespace(instance_id, workspace_uuid)
    store = SkillStore(skills_root).scoped(namespace)
    existing = {str(item.get('name')): item for item in store.list_skills()}
    specs = builtin_skill_specs()
    seeded: list[str] = []
    skipped: list[str] = []
    failed: dict[str, str] = {}
    for spec in specs:
        name = spec['name']
        current = existing.get(name)
        if current is not None and not args.force:
            skipped.append(name)
            continue
        try:
            store.import_skill_zip(
                _zip_package(spec['package']),
                _data_payload(spec),
                base_revision=str((current or {}).get('revision') or '') or None,
            )
            seeded.append(name)
        except Exception as exc:  # noqa: BLE001
            failed[name] = f'{type(exc).__name__}: {exc}'
    return {
        'data_root': str(data_root),
        'skills_root': str(skills_root),
        'namespace': namespace,
        'total': len(specs),
        'seeded': seeded,
        'skipped': skipped,
        'failed': failed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='发布 builtin Skill 到产品 Skill 仓库')
    parser.add_argument('--data-root', help='LangBot 产品数据根（默认 LANGBOT_DATA_ROOT 或 kb-next-dev/langbot-data）')
    parser.add_argument('--skills-root', help='skills.root；默认读 config.yaml 的绝对路径，否则 <data-root>/skills')
    parser.add_argument('--instance-id', help='实例 ID；默认读取 labels/instance_id.json 或 config.yaml')
    parser.add_argument('--workspace-uuid', help='Workspace UUID；默认由本地实例 ID 推导')
    parser.add_argument('--force', action='store_true', help='用种子重发已有 Skill（产生新 revision）')
    args = parser.parse_args()
    report = seed(args)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report['failed']:
        return 1
    if report['total'] < 12:
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
