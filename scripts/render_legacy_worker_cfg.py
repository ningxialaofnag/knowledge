#!/usr/bin/env python3
"""把产品模型设置单向投影为旧知识维护 worker 的 models.json + ai.model。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))

from langbot.pkg.product.settings.legacy_projection import LegacyProjectionError  # noqa: E402
from langbot.pkg.product.settings.legacy_projection import render_legacy_worker_config  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='渲染旧 worker 的模型兼容投影')
    parser.add_argument('--product-data-root', default='', help='产品数据根（默认 LANGBOT_DATA_ROOT）')
    parser.add_argument('--legacy-root', default='', help='旧 rag-stack 根（默认 KB_ROOT）')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    try:
        result = render_legacy_worker_config(
            product_data_root=args.product_data_root or None,
            legacy_root=args.legacy_root or None,
        )
    except LegacyProjectionError as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            'OK: 已投影 '
            f"{result['provider_count']} 个 provider / {result['model_count']} 个模型，"
            f"默认 {result['default_model']}；sha256={result['projection_sha256'][:16]}"
        )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
