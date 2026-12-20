#!/usr/bin/env python3
"""第 6 步 G2-7 可回退与交接边界静态/轻量复核。

只读源码与少量内存内对象，不启动服务、不写业务数据；结果写
``docs/evidence/step-6/verify_g2_fallback.json``。

覆盖：
- G2-7：LocalAgent 插件源码/配置仍在（回退路径），旧 id 仍是别名；插件 Runner 路径保留。
- 交接边界②：session_controls 不会作用于内置 Runner（raw_manifest 无 session_controls）。
- 交接边界③：内置 Runner + 旧绑定显式 workspace_operations 时的插件安装触达点。
- 交接边界④：旧 plugin id 只有别名兼容、不在存储行内自动改写（读路径映射）。
- V4 固定入口 ``tools/smoke_native_agent.py`` 是否存在。
- native 源码禁用字样扫描。
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
OUT_JSON = Path(__file__).resolve().parent / 'verify_g2_fallback.json'
if str(REPO / 'src') not in sys.path:
    sys.path.insert(0, str(REPO / 'src'))

FORBIDDEN = ('RunnerAPIProxy', 'plugin_connector', 'PluginRuntimeConnector', 'proxies.runner', 'run_runner')


async def main() -> int:
    result: dict = {'meta': {'time': time.strftime('%Y-%m-%d %H:%M:%S')}, 'pass': False}
    checks: dict[str, bool] = {}

    localagent = REPO / 'src/langbot/pkg/agent/native/localagent'
    key_files = [
        localagent / 'components/runner/default.yaml',
        localagent / 'pkg/agent_core/loop.py',
        localagent / 'pkg/agent_core/langbot.py',
        localagent / 'pkg/box.py',
        localagent / 'main.py',
    ]
    plugin_files = sorted(str(p.relative_to(REPO)) for p in localagent.rglob('*') if p.is_file())
    result['localagent_plugin'] = {
        'root': str(localagent),
        'exists': localagent.is_dir(),
        'file_count': len(plugin_files),
        'key_files_present': {str(p.relative_to(REPO)): p.is_file() for p in key_files},
        'sample_files': plugin_files[:12],
    }
    checks['localagent_plugin_source_retained'] = (
        localagent.is_dir() and all(p.is_file() for p in key_files) and len(plugin_files) > 20
    )

    # Old plugin id alias + internal runner id.
    from langbot.pkg.agent.native.descriptor import build_builtin_local_agent_descriptor
    from langbot.pkg.agent.runner.id import (
        BUILTIN_LOCAL_AGENT_RUNNER_ID,
        LEGACY_LOCAL_AGENT_RUNNER_ID,
        canonical_runner_id,
        is_builtin_runner_id,
        is_plugin_runner_id,
    )

    descriptor = build_builtin_local_agent_descriptor()
    result['runner_ids'] = {
        'builtin_id': BUILTIN_LOCAL_AGENT_RUNNER_ID,
        'legacy_plugin_id': LEGACY_LOCAL_AGENT_RUNNER_ID,
        'canonical_legacy': canonical_runner_id(LEGACY_LOCAL_AGENT_RUNNER_ID),
        'is_builtin': is_builtin_runner_id(BUILTIN_LOCAL_AGENT_RUNNER_ID),
        'is_plugin_legacy': is_plugin_runner_id(LEGACY_LOCAL_AGENT_RUNNER_ID),
        'descriptor_source': descriptor.source,
        'descriptor_raw_manifest': descriptor.raw_manifest,
    }
    checks['legacy_id_maps_to_builtin'] = (
        canonical_runner_id(LEGACY_LOCAL_AGENT_RUNNER_ID) == BUILTIN_LOCAL_AGENT_RUNNER_ID
        and is_plugin_runner_id(LEGACY_LOCAL_AGENT_RUNNER_ID)
        and not is_plugin_runner_id(BUILTIN_LOCAL_AGENT_RUNNER_ID)
    )

    # Plugin fallback branch remains in RunnerInvoker.
    invoker_src = (REPO / 'src/langbot/pkg/agent/runner/invoker.py').read_text(encoding='utf-8')
    result['invoker'] = {
        'mentions_run_runner': 'run_runner' in invoker_src,
        'mentions_builtin_branch': "source == 'builtin'" in invoker_src or "source == \"builtin\"" in invoker_src,
        'run_runner_lines': [
            line.strip()
            for line in invoker_src.splitlines()
            if 'run_runner' in line
        ][:5],
    }
    checks['plugin_fallback_path_retained'] = bool(result['invoker']['mentions_run_runner'])

    # V4 fixed entry.
    v4_script = REPO / 'tools/smoke_native_agent.py'
    result['v4_entry'] = {'path': str(v4_script), 'exists': v4_script.is_file()}
    checks['v4_smoke_native_agent_exists'] = v4_script.is_file()

    # Native source forbidden tokens (excluding vendored localagent plugin source).
    native_dir = REPO / 'src/langbot/pkg/agent/native'
    offenders = []
    for path in sorted(native_dir.glob('*.py')):
        text = path.read_text(encoding='utf-8')
        for token in FORBIDDEN:
            if token in text:
                offenders.append({'file': path.name, 'token': token})
    result['native_forbidden_scan'] = {'offenders': offenders}
    checks['native_no_forbidden_tokens'] = offenders == []

    # Boundary (2): session_controls declaration for builtin descriptor.
    from langbot.pkg.agent.runner import session_controls

    result['session_controls'] = {
        'declaration_for_builtin': session_controls.declaration(
            descriptor,
            {'session_controls_owners': '{}'},
        ),
        'raw_manifest_has_session_controls': 'session_controls'
        in (descriptor.raw_manifest.get('metadata') or {}),
        'invoke_call_site_omits_execution_context': 'orchestrator.invoker.invoke(descriptor, payload)'
        in (REPO / 'src/langbot/pkg/agent/runner/session_controls.py').read_text(encoding='utf-8'),
    }
    checks['session_controls_unreachable_for_builtin'] = (
        result['session_controls']['declaration_for_builtin'] is None
        and not result['session_controls']['raw_manifest_has_session_controls']
    )

    # Boundary (3): builtin runner + old binding explicitly granting workspace_operations.
    from langbot.pkg.agent.runner.resource_builder import AgentResourceBuilder
    from langbot.pkg.api.context import ExecutionContext

    connector_calls: list[str] = []

    class _Connector:
        async def require_workspace_context(self, context):
            connector_calls.append('require_workspace_context')
            return context

        async def _setting_for_plugin(self, author, name, require_enabled=True):
            connector_calls.append('_setting_for_plugin')
            raise RuntimeError('plugin setting lookup reached for builtin runner')

    fake_ap = SimpleNamespace(plugin_connector=_Connector(), logger=SimpleNamespace(warning=lambda *a, **k: None))
    builder = AgentResourceBuilder(fake_ap)
    ctx = ExecutionContext(instance_uuid='i', workspace_uuid='w', placement_generation=1)
    event = SimpleNamespace(event_id='evt-1')
    binding = SimpleNamespace(
        resource_policy=SimpleNamespace(allowed_workspace_operations=['knowledge.read']),
        runner_config={},
    )
    workspace_edge: dict = {'connector_calls': connector_calls}
    try:
        value = await builder._build_workspace_operations_from_binding(ctx, event, binding, descriptor, None)
        workspace_edge['result'] = value
        workspace_edge['error'] = None
    except BaseException as exc:  # noqa: BLE001
        workspace_edge['error'] = f'{type(exc).__name__}: {exc}'
    workspace_edge['connector_calls'] = connector_calls
    result['workspace_operations_edge'] = workspace_edge
    checks['builtin_with_workspace_ops_does_not_touch_plugin_registry'] = not connector_calls

    # Boundary (4): alias-only migration in code; storage rows not rewritten here.
    registry_src = (REPO / 'src/langbot/pkg/agent/runner/registry.py').read_text(encoding='utf-8')
    result['alias_migration'] = {
        'registry_uses_canonical_runner_id': 'canonical_runner_id(' in registry_src,
        'inline_db_rewrite_found': bool(re.search(r'update\(.*plugin:langbot-team', registry_src)),
    }
    checks['alias_only_no_inline_rewrite'] = (
        result['alias_migration']['registry_uses_canonical_runner_id']
        and not result['alias_migration']['inline_db_rewrite_found']
    )

    result['checks'] = checks
    # G2-7 itself is the fallback retention; the V4 entry / edge observations are separate.
    result['g2_7_ok'] = all(
        checks[key]
        for key in (
            'localagent_plugin_source_retained',
            'legacy_id_maps_to_builtin',
            'plugin_fallback_path_retained',
        )
    )
    result['other_findings'] = {
        'v4_entry_missing': not checks['v4_smoke_native_agent_exists'],
        'session_controls_edge_affects_builtin': not checks['session_controls_unreachable_for_builtin'],
        'workspace_operations_edge_touches_plugin': not checks[
            'builtin_with_workspace_ops_does_not_touch_plugin_registry'
        ],
        'alias_migration_non_inline': checks['alias_only_no_inline_rewrite'],
    }
    result['pass'] = result['g2_7_ok']
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    print('G2_7_OK', result['g2_7_ok'])
    print('V4_ENTRY_EXISTS', checks['v4_smoke_native_agent_exists'])
    return 0 if result['g2_7_ok'] else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
