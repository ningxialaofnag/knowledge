#!/usr/bin/env python3
"""S-561（W-54）：历史技能来源 URL 的显式前进清洗入口。

默认只干跑（统计不改）；加 ``--apply`` 才备份、改写并追加清洗审计。
回滚：``--rollback <RUN_ID> --apply``。规则与验收口径见
``docs/evidence/audit-fix-S511-S560/W-54/README.md``。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))

from langbot.pkg.product.skill_meta import default_skill_meta_db_path  # noqa: E402
from langbot.pkg.product.skill_url_cleanup import (  # noqa: E402
    cleanup_skill_source_urls,
    rollback_skill_url_cleanup,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='历史技能来源 URL 前进清洗：只规范化 source_url 类字段；默认干跑，--apply 才写入。'
    )
    parser.add_argument('--db', default='', help='技能扩展库 langbot.db 路径；缺省按 KB_DATA_ROOT 取默认库')
    parser.add_argument(
        '--transforms-root',
        default='',
        help='技能改造 manifest 根目录；缺省为库同级的 skill_transforms',
    )
    parser.add_argument('--apply', action='store_true', help='真正写库/写文件（缺省只干跑、不改任何数据）')
    parser.add_argument('--rollback', default='', metavar='RUN_ID', help='按 run_id 回滚一次清洗（需同时加 --apply）')
    parser.add_argument('--json', action='store_true', help='输出机器可读 JSON 报告')
    parser.add_argument('--actor', default='local-service', help='写入审计的 actor（默认 local-service）')
    return parser


def _human_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    if 'dry_run' in report and 'changed' in report:
        mode = '干跑（未改动任何数据）' if report['dry_run'] else '执行'
        lines.append(f'模式：{mode}')
        lines.append(f'改造 manifest 根目录：{report.get("transform_root", "")}')
        lines.append(f'候选数：{report.get("candidates", 0)}；已写入：{report.get("changed", 0)}')
        counts = report.get('counts') or {}
        lines.append(
            '按目标：'
            + '，'.join(f'{name}={count}' for name, count in counts.items())
        )
        if report.get('blocked'):
            lines.append(f'已阻断：{report["blocked"]}')
        if report.get('skipped'):
            lines.append('跳过：' + '，'.join(f'{name}={reason}' for name, reason in report['skipped'].items()))
        if report.get('unreadable'):
            lines.append(f'无法解析的 manifest：{report["unreadable"]}')
        if report.get('run_id'):
            lines.append(
                f'run_id：{report["run_id"]}；备份表：{report.get("backup_table", "")}；'
                f'审计行 id：{report.get("audit_id")}'
            )
        if report.get('dry_run'):
            lines.append('加 --apply 才会写库/写文件（先备份原始值，再改写并追加审计）。')
        elif not report.get('changed'):
            lines.append('没有需要清洗的历史来源 URL，未写入任何数据。')
        return '\n'.join(lines)
    lines.append(f'回滚 run_id：{report.get("run_id", "")}')
    lines.append(
        f'备份行：{report.get("backup_rows", 0)}；已恢复：{report.get("restored", 0)}；'
        f'原本已是原值：{report.get("already_original", 0)}；冲突：{report.get("conflicts", 0)}'
    )
    for conflict in report.get('conflict_details') or []:
        lines.append(
            f'  冲突：{conflict.get("target_name", "")} {conflict.get("row_key", "")} {conflict.get("reason", "")}'
        )
    if report.get('audit_id'):
        lines.append(f'回滚审计行 id：{report.get("audit_id")}')
    return '\n'.join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    database = Path(args.db).expanduser() if args.db else Path(default_skill_meta_db_path())
    if not database.is_file():
        print(f'技能数据库不存在：{database}', file=sys.stderr)
        return 2
    transforms_root = (
        Path(args.transforms_root).expanduser() if args.transforms_root else database.parent / 'skill_transforms'
    )
    if args.rollback:
        if not args.apply:
            print('回滚会改写数据，请同时加 --apply', file=sys.stderr)
            return 2
        report = rollback_skill_url_cleanup(
            database, args.rollback, transforms_root=transforms_root, actor=args.actor
        )
    else:
        report = cleanup_skill_source_urls(
            database,
            transforms_root=transforms_root,
            dry_run=not args.apply,
            actor=args.actor,
        )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(_human_report(report))
    if report.get('blocked'):
        return 3
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
