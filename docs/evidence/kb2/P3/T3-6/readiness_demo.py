"""T3-6 演示：论文+领域包+工具的最小闭环与两类缺工具失败。

只调用确定性角色工具计算与就绪判断，不启动服务、不调用模型。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[5] / 'kb-next'
sys.path.insert(0, str(ROOT / 'src'))

from langbot.pkg.product.writing_readiness import build_readiness  # noqa: E402
from langbot.pkg.product.writing_tools import build_tool_snapshot, role_tool_plan  # noqa: E402

HOST_TOOLS = {'kb_search', 'web_search', 'doc_check'}
HOST_ALLOWED = {'kb_search', 'web_search', 'doc_check'}


def _plan(tools=None, roles=None):
    return {
        'skills': [
            {
                'id': 'lunwen',
                'role': 'writing',
                'name': '论文',
                'roles': ['A4', 'A5', 'A6', 'A7'],
                'requires_tools': [],
            },
            {
                'id': 'computer-expert',
                'role': 'domain',
                'name': '计算机专家',
                'roles': list(roles or ['A2', 'A5', 'A6', 'A7']),
                'requires_tools': list(tools or ['kb_search', 'web_search']),
            },
            {
                'id': 'writing-task',
                'role': 'task',
                'name': '写作',
                'roles': ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8'],
                'requires_tools': [],
            },
        ],
        'tools_needed': list(tools or ['kb_search', 'web_search']),
    }


def _snapshot(role_plans, plan, plugins=None):
    return build_tool_snapshot(
        role_plans,
        plan,
        {
            'grants': {'acme/demo': ['demo_search']} if plugins else {},
            'plugins': plugins or {},
            'runtime': {'enabled': True, 'connected': True},
        },
    )


def _role_plan(role, base, plan, plugins=None):
    return role_tool_plan(
        role,
        list(base),
        plan,
        {
            'grants': {'acme/demo': ['demo_search']} if plugins else {},
            'plugins': plugins or {},
            'runtime': {'enabled': True, 'connected': True},
        },
        host_tool_names=HOST_TOOLS,
        role_host_allowed=HOST_ALLOWED,
    )


def _positive():
    plan = _plan()
    bases = {
        'draft': ['kb_search'],
        'initial': ['kb_search', 'web_search'],
        'detailed': ['kb_search', 'web_search'],
        'revise': ['kb_search', 'web_search'],
        'final': ['doc_check'],
    }
    role_plans = {role: _role_plan(role, base, plan) for role, base in bases.items()}
    readiness = build_readiness(tool_snapshot=_snapshot(role_plans, plan), skill_missing=[])
    return {
        'route': [row['id'] for row in plan['skills']],
        'required': {
            role: role_plans[role]['required']
            for role in role_plans
            if role_plans[role]['required']
        },
        'denied': _snapshot(role_plans, plan)['denied'],
        'readiness': readiness,
    }


def _missing_host_tool():
    plan = _plan()
    # 角色 A5 只配置了 kb_search，缺少领域包声明的 web_search。
    plan_initial = _role_plan('initial', ['kb_search'], plan)
    role_plans = {'initial': plan_initial}
    snapshot = _snapshot(role_plans, plan)
    return {
        'role': 'initial',
        'role_stage': plan_initial['stage'],
        'required': plan_initial['required'],
        'denied': plan_initial['denied'],
        'readiness': build_readiness(tool_snapshot=snapshot, skill_missing=[]),
    }


def _missing_plugin():
    plan = _plan(tools=['demo_search'], roles=['A4'])
    disabled = {
        'acme/demo': {
            'installed': True,
            'enabled': False,
            'permission_pending': False,
            'tools': ['demo_search'],
            'version': '0.1.0',
            'digest': 'sha256:demo',
        }
    }
    plan_draft = _role_plan('draft', ['kb_search'], plan, disabled)
    snapshot = _snapshot({'draft': plan_draft}, plan, disabled)
    return {
        'role': 'draft',
        'requested_tool': 'demo_search',
        'plugin': 'acme/demo',
        'required': plan_draft['required'],
        'denied': plan_draft['denied'],
        'readiness': build_readiness(tool_snapshot=snapshot, skill_missing=[]),
    }


def _missing_skill():
    return {
        'missing': [{'id': 'computer-expert', 'role': 'domain', 'kind': 'missing'}],
        'readiness': build_readiness(
            tool_snapshot={'denied': [], 'roles': {}},
            skill_missing=[{'id': 'computer-expert', 'role': 'domain', 'kind': 'missing'}],
        ),
    }


if __name__ == '__main__':
    print(
        json.dumps(
            {
                'captured_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'positive': _positive(),
                'missing_host_tool': _missing_host_tool(),
                'missing_plugin': _missing_plugin(),
                'missing_skill': _missing_skill(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
