#!/usr/bin/env python3
"""第 12B 步：cwd 与 LANGBOT_DATA_ROOT 不同时的真实 boot 数据根隔离。"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / 'src', ROOT / 'tools'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


async def run(base: Path) -> dict:
    # 这个冒烟只验证 cwd 与 LANGBOT_DATA_ROOT 不同时数据仍落在指定根；
    # 不读取知识库内容，故在临时目录建一个最小的只读测试根，避免依赖 NAS。
    fixture_kb_root = base / "kb-fixture-root"
    for rel in ("data", "sources"):
        (fixture_kb_root / rel).mkdir(parents=True, exist_ok=True)
    os.environ["KB_TEST_KB_ROOT"] = str(fixture_kb_root)

    from smoke_native_agent import prepare_root

    # prepare_root 会把 base/data 当数据根并写模板；产品实际数据根再深一层，
    # 模拟生产 cwd=rag-stack、LANGBOT_DATA_ROOT=rag-stack/data/product。
    prepare_root(base, True)
    data_root = base / 'data' / 'product'
    data_root.mkdir(parents=True, exist_ok=True)
    os.environ['LANGBOT_DATA_ROOT'] = str(data_root)
    previous_cwd = os.getcwd()
    os.chdir(base)
    ap = None
    result: dict = {'base': str(base), 'data_root': str(data_root), 'pass': False}
    try:
        from langbot.pkg.core import boot

        ap = await boot.make_app(asyncio.get_running_loop())
        cfg = ap.instance_config.data
        result['sqlite_path'] = cfg.get('database', {}).get('sqlite', {}).get('path')
        result['checks'] = {
            'config_in_data_root': (data_root / 'config.yaml').is_file(),
            'db_in_data_root': (data_root / 'langbot.db').is_file(),
            'db_not_in_old_data': not (base / 'data' / 'langbot.db').exists(),
            # macOS 的 /var 指向 /private/var；规范化后再比较路径归属。
            'sqlite_path_is_data_root': Path(result['sqlite_path']).resolve()
            == (data_root / 'langbot.db').resolve(),
            'instance_id_in_data_root': (data_root / 'labels' / 'instance_id.json').is_file(),
            'instance_id_not_in_old_data': not (base / 'data' / 'labels' / 'instance_id.json').exists(),
            'sensitive_words_in_data_root': (data_root / 'metadata' / 'sensitive-words.json').is_file(),
            'sensitive_words_not_in_old_data': not (base / 'data' / 'metadata' / 'sensitive-words.json').exists(),
            'logs_in_data_root': any((data_root / 'logs').glob('*')),
            'logs_not_in_old_data': not any((base / 'data' / 'logs').glob('*')),
        }
        result['pass'] = all(result['checks'].values())
        return result
    finally:
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:
                pass
        os.chdir(previous_cwd)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out', default='')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='kb-next-step12-dataroot-') as tmp:
        base = Path(tmp)
        result = asyncio.run(run(base))
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print('OK' if result['pass'] else 'FAIL')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
