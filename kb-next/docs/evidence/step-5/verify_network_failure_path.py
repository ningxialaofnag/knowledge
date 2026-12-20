#!/usr/bin/env python3
"""第 5 步独立验收（补充）：外网失败时 web_search / std_check 的返回口径。

用 monkeypatch 让 kb_core.tools.std_check._fetch 抛 ConnectionError，模拟断网，
在 HostToolLoader 真实调用路径上观察是否如实返回 ERROR；不修改源码、不写生产路径。
"""
from __future__ import annotations
import asyncio, json, os, sys, tempfile
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
TMP = Path(tempfile.mkdtemp(prefix='step-5-netfail-', dir=str(REPO.parent / 'kb-next-dev')))
for rel in ('data/agent', 'outputs', 'sources', 'langbot-data'):
    (TMP / rel).mkdir(parents=True, exist_ok=True)
for k in list(os.environ):
    if k.startswith(('KB_', 'RAG_')):
        os.environ.pop(k, None)
os.environ.update({'KB_PROFILE': 'dev', 'KB_ROOT': str(TMP), 'KB_DATA_DIR': str(TMP / 'data'),
                   'KB_SOURCES_DIR': str(TMP / 'sources'), 'KB_OUTPUT_DIR': str(TMP / 'outputs'),
                   'KB_AGENT_HOME': str(TMP / 'data/agent'), 'LANGBOT_DATA_ROOT': str(TMP / 'langbot-data')})
for p in (str(REPO / 'src'), str(REPO / 'src/langbot/pkg/agent/native/localagent')):
    if p not in sys.path:
        sys.path.insert(0, p)

async def run():
    from kb_core.tools import std_check as std_module
    from kb_core.tools.registry import registry, load_builtin_tools
    from langbot.pkg.provider.tools.loaders.host import HostToolLoader

    load_builtin_tools()

    class Logger:
        def __init__(self): self.records = []
        def __getattr__(self, level):
            return lambda m, *a, **k: self.records.append((level, str(m)))

    app = SimpleNamespace(logger=Logger())
    loader = HostToolLoader(app)
    await loader.initialize()
    out = {'tmp_root': str(TMP), 'calls': []}

    def boom(*args, **kwargs):
        raise ConnectionError('验收模拟断网')

    saved = std_module._fetch
    std_module._fetch = boom
    try:
        for name, args in (('web_search', {'query': '网络安全等级保护', 'top_k': 3}),
                           ('std_check', {'code': 'GB/T 22239-2019'})):
            q = SimpleNamespace(variables={'conversation_id': 'conv-netfail'}, conversation_id='conv-netfail')
            raw = await loader.invoke_tool(name, args, q)
            text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False, sort_keys=True)
            tr = registry.invoke(name, args)
            out['calls'].append({
                'tool': name,
                'host_return': text[:600],
                'host_status_is_error_prefix': text.startswith('ERROR:'),
                'registry_status': tr.status,
                'registry_error': tr.error[:200],
                'content_has_error_field': ('"error"' in text) or ('"offline": true' in text),
            })
    finally:
        std_module._fetch = saved
        await loader.shutdown()
    return out

res = asyncio.run(run())
Path(__file__).resolve().parent.joinpath('verify_network_failure_path.json').write_text(
    json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps(res, ensure_ascii=False, indent=1))
