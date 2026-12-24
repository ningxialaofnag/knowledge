#!/usr/bin/env python3
"""T5-4：用真实安装/目录/路由/预加载/写作准备服务生成新包接入证据。"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[5]
TEST_FILE = ROOT / 'kb-next' / 'tests' / 'product' / 'test_skill_route_install_chain.py'
HERE = Path(__file__).resolve().parent

spec = importlib.util.spec_from_file_location('t54_chain_test', TEST_FILE)
chain = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(chain)


def _json(name: str, payload: dict) -> None:
    (HERE / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )


def main() -> int:
    mp = pytest.MonkeyPatch()
    tmp = Path(tempfile.mkdtemp(prefix='t54-plan-'))
    try:
        _ap, service, _meta, _manager, installed = chain._install_new_package(tmp, mp)
        route = chain.ProductWritingRouteService(
            skills=service, call_model=chain._no_model, timeout=0.2
        )
        options = asyncio.run(route.options())
        plan = asyncio.run(
            route.route(
                chain._need(),
                text='写一篇星际探险故事，主角在火星轨道站发现异常。',
            )
        )
        manual = asyncio.run(
            route.route(
                {'genre': {'id': '', 'name': '自定义文体'}, 'task': {'id': 'write'}},
                text='写一篇星际探险故事。',
                explicit=['ext-route-demo'],
                allow_auto=False,
            )
        )
        loader = chain.ProductSkillPreloader(service)
        prepared = asyncio.run(
            loader.prepare(
                '写一篇星际探险故事，主角在火星轨道站发现异常。',
                route_plan=plan,
            )
        )
        _json('install-result.json', installed)
        _json('route-options.json', {'ok': True, 'options': options})
        _json('route-plan.json', plan)
        _json('manual-plan.json', manual)
        _json(
            'prepared-injection.json',
            {
                'skills': prepared['skills'],
                'snapshot': prepared['snapshot'],
                'text_head': prepared['text'][:600],
            },
        )
        print(
            json.dumps(
                {
                    'installed': installed['skill']['name'],
                    'restart_required': installed['restart_required'],
                    'options': len(options),
                    'auto': [row['id'] for row in plan['skills']],
                    'auto_source': plan['source'],
                    'manual': [row['id'] for row in manual['skills']],
                    'injected': [row['id'] for row in prepared['skills']],
                },
                ensure_ascii=False,
            )
        )
        return 0
    finally:
        mp.undo()


if __name__ == '__main__':
    raise SystemExit(main())
