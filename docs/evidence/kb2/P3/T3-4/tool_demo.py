"""T3-4 确定性演示：角色收敛、requires_tools、授权/停用/未确认与运行前快照。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5] / 'kb-next' / 'src'))

from langbot.pkg.product.writing_tools import build_tool_snapshot, role_tool_plan  # noqa: E402

ROUTE = {
    'skills': [
        {
            'id': 'demo-writing',
            'role': 'writing',
            'name': '演示写作包',
            'roles': ['A4', 'A5', 'A6', 'A7', 'A8'],
            'requires_tools': ['demo_search'],
            'revision': 'rev-demo',
            'digest': 'sha256:demo-skill',
        }
    ],
    'tools_needed': ['demo_search'],
}


def snapshot(*, grants=None, enabled=True, pending=False, installed=True):
    return {
        'grants': grants if grants is not None else {'acme/demo': ['demo_search']},
        'plugins': (
            {
                'acme/demo': {
                    'installed': True,
                    'enabled': enabled,
                    'permission_pending': pending,
                    'tools': ['demo_search'],
                    'version': '0.1.0',
                    'digest': 'sha256:demo',
                }
            }
            if installed
            else {}
        ),
        'runtime': {'enabled': True, 'connected': True},
    }


def plans(snapshot_value):
    return {
        role: role_tool_plan(
            role,
            ['kb_search'],
            ROUTE,
            snapshot_value,
            host_tool_names={'kb_search', 'web_search'},
            role_host_allowed={'kb_search'},
        )
        for role in ('draft', 'initial', 'detailed', 'revise', 'final')
    }


allowed = plans(snapshot())
result = {
    'allowed': allowed,
    'snapshot': build_tool_snapshot(
        allowed,
        ROUTE,
        snapshot(),
        [{'id': 'demo-writing', 'role': 'writing', 'revision': 'rev-demo', 'digest': 'sha256:demo-skill'}],
        conversation_id='demo-conv',
    ),
    'negative': {
        'not_authorized': plans(snapshot(grants={}))['draft'],
        'disabled': plans(snapshot(enabled=False))['draft'],
        'permission_pending': plans(snapshot(pending=True))['draft'],
        'not_installed': plans(snapshot(installed=False, grants={}))['draft'],
    },
}
print(json.dumps(result, ensure_ascii=False, indent=1))
