#!/usr/bin/env python3
"""T4-1：为写作执行角色启用领域包包声明的基础只读工具。

只调整 A5/A6/A7 的 allowed_tools（kb_search/web_search），不改提示词、模型、
节点、顺序、分支、门禁，不涉及插件授权或写工具。改前工作流配置已留快照。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import requests

BASE = os.environ.get('KB_BASE', 'http://127.0.0.1:8765').rstrip('/')
OUT = Path(__file__).resolve().parent / 'production'
TARGETS = {'review_initial': ['kb_search', 'web_search'],
           'review_detailed': ['kb_search', 'web_search'],
           'revise1': ['kb_search', 'web_search']}


def main() -> int:
    before = requests.get(BASE + '/api/product/settings/workflow', timeout=30).json()
    if not before.get('ok'):
        raise SystemExit('读取生产角色失败')
    current = {r['node_id']: r for r in before['roles']}
    changed = []
    for node, tools in TARGETS.items():
        row = current.get(node) or {}
        old = list(row.get('tools') or [])
        if old == tools:
            continue
        response = requests.put(
            f'{BASE}/api/product/settings/workflow/roles/{row["role"]}',
            json={'tools': tools, 'role': row['role']}, timeout=60,
        )
        response.raise_for_status()
        data = response.json()
        if not data.get('ok'):
            raise SystemExit(f'更新 {node} 失败: {data}')
        changed.append({'node_id': node, 'role': row['role'], 'old': old, 'new': tools})
    after = requests.get(BASE + '/api/product/settings/workflow', timeout=30).json()
    (OUT / 'tool-config-change.json').write_text(json.dumps({
        'changed': changed,
        'after_roles': [{k: r.get(k) for k in ('node_id', 'role', 'tools')} for r in after['roles']],
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'changed': changed, 'roles': [(r['node_id'], r['tools']) for r in after['roles']]}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
