#!/usr/bin/env python3
"""第 5 步独立验收（补充）：用第 4 步的测试知识根副本跑 kb_search / kb_stats。

只读使用 ``kb-next-dev/step-4-kb-root``（107122 块副本）与旧仓库的模型文件；
所有可写路径（输出/档案/登记/日志）指向临时目录。结果写
``docs/evidence/step-5/verify_kb_data_root.json``。
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
DEV = REPO.parent / 'kb-next-dev'
KB_ROOT = DEV / 'step-4-kb-root'
MODELS = REPO.parent / 'rag-stack' / 'models'
OUT_JSON = Path(__file__).resolve().parent / 'verify_kb_data_root.json'
TMP = Path(tempfile.mkdtemp(prefix='step-5-kbroot-writable-', dir=str(DEV)))
for rel in ('outputs', 'data/agent', 'langbot-data'):
    (TMP / rel).mkdir(parents=True, exist_ok=True)

if not (KB_ROOT / 'data').is_dir():
    raise SystemExit(f'找不到测试知识根：{KB_ROOT}')

for _key in list(os.environ):
    if _key.startswith(('KB_', 'RAG_')):
        os.environ.pop(_key, None)
os.environ.update({
    'KB_PROFILE': 'dev',
    'KB_ROOT': str(KB_ROOT),
    'KB_DATA_DIR': str(KB_ROOT / 'data'),
    'KB_SOURCES_DIR': str(KB_ROOT / 'sources'),
    'KB_OUTPUT_DIR': str(TMP / 'outputs'),
    'KB_AGENT_HOME': str(TMP / 'data' / 'agent'),
    'LANGBOT_DATA_ROOT': str(TMP / 'langbot-data'),
    'KB_MODEL_PATH': str(MODELS / 'models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master'),
    'KB_ONNX_MODEL': str(MODELS / 'onnx/bge-small-zh-v1.5.onnx'),
})
for _p in (str(REPO / 'src'), str(REPO / 'src/langbot/pkg/agent/native/localagent')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

attempts: list[str] = []
_orig = socket.socket.connect


def guard(self, address, *args, **kwargs):
    if isinstance(address, tuple) and len(address) >= 2:
        attempts.append(f'{address[0]}:{address[1]}')
        if str(address[0]) in ('127.0.0.1', 'localhost', '::1') and int(address[1]) in (8765, 8766):
            raise AssertionError(f'自调用被拦截：{address}')
    return _orig(self, address, *args, **kwargs)


socket.socket.connect = guard


class Logger:
    def __init__(self):
        self.records = []

    def __getattr__(self, level):
        def emit(message, *args, **kwargs):
            self.records.append((level, str(message)))

        return emit


async def run() -> dict:
    from kb_core import config as kb_config
    from kb_core.tools.registry import load_builtin_tools
    from langbot.pkg.provider.tools.loaders.host import (
        HOST_TOOL_PROGRESS_KEY,
        HostToolLoader,
    )

    load_builtin_tools()
    logger = Logger()
    progress: list[str] = []
    app = SimpleNamespace(logger=logger, product_tool_progress=lambda m: progress.append(str(m)))
    loader = HostToolLoader(app)
    await loader.initialize()
    out = {
        'test_kb_root': str(KB_ROOT),
        'writable_root': str(TMP),
        'config': {
            'KB_ROOT': kb_config.KB_ROOT,
            'KB_DATA_ROOT': kb_config.KB_DATA_ROOT,
            'KB_OUTPUT_ROOT': kb_config.KB_OUTPUT_ROOT,
            'KB_MODEL_PATH': kb_config.KB_MODEL_PATH,
            'KB_ONNX_MODEL_PATH': kb_config.KB_ONNX_MODEL_PATH,
        },
        'calls': [],
    }

    def query():
        return SimpleNamespace(
            variables={'conversation_id': 'conv-kbroot', HOST_TOOL_PROGRESS_KEY: lambda m: progress.append(str(m))},
            conversation_id='conv-kbroot',
        )

    try:
        for name, args in (
            ('kb_stats', {}),
            ('kb_search', {'query': '网络安全等级保护', 'top_k': 5, 'max_chars': 400}),
            ('kb_list_folders', {}),
        ):
            before = len(attempts)
            t0 = time.monotonic()
            raw = await loader.invoke_tool(name, args, query())
            text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False, sort_keys=True)
            entry = {
                'tool': name,
                'args': args,
                'status': 'error' if text.startswith('ERROR:') else 'ok',
                'elapsed_ms': int((time.monotonic() - t0) * 1000),
                'text_head': text[:1500],
                'text_len': len(text),
                'hits': text.count('[1] 来源：') + text.count('[2] 来源：') + text.count('[3] 来源：'),
                'connect_attempts': attempts[before:],
            }
            out['calls'].append(entry)
            print(f'[{entry["status"]}] {name} {entry["elapsed_ms"]}ms len={len(text)}')
            print(text[:300].replace('\n', ' | '))
            if name == 'kb_search':
                entry['has_sources'] = '来源：' in text
                entry['has_hits'] = '命中' in text
        out['progress'] = progress
        out['logger_warnings'] = [m for lvl, m in logger.records if lvl == 'warning'][:20]
        out['connect_attempts'] = attempts
        out['self_calls'] = [a for a in attempts if a.endswith(':8765') or a.endswith(':8766')]
    finally:
        await loader.shutdown()
    return out


def main():
    try:
        result = asyncio.run(run())
    finally:
        socket.socket.connect = _orig
    result['finished_at'] = time.strftime('%Y-%m-%d %H:%M:%S %z')
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print('JSON ->', OUT_JSON)


if __name__ == '__main__':
    main()
