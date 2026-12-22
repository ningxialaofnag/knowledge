#!/usr/bin/env python3
"""A-07（MCP 部分）固定冒烟：真实启动后验证 /mcp 认证与 MCP 工具。

使用临时 LangBot 数据根和临时空知识根，不连接生产端口、不写生产数据。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / '.venv' / 'bin' / 'python'
MAIN = ROOT / 'main.py'
API_KEY = 'a07-smoke-global-key'


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def prepare_root(base: Path) -> tuple[Path, Path]:
    langbot = base / 'langbot'
    kb = base / 'kb-root'
    for rel in ('data/labels', 'data/metadata', 'data/logs', 'data/config', 'outputs', 'agent-home'):
        (langbot / rel).mkdir(parents=True, exist_ok=True)
    (kb / 'data').mkdir(parents=True, exist_ok=True)
    (kb / 'sources').mkdir(parents=True, exist_ok=True)
    return langbot, kb


def server_env(langbot: Path, kb: Path) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(('KB_', 'RAG_', 'LANGBOT_'))
    }
    env.update(
        {
            'KB_PROFILE': 'prod',
            'LANGBOT_DATA_ROOT': str(langbot / 'data'),
            'KB_ROOT': str(kb),
            'KB_DATA_DIR': str(kb / 'data'),
            'KB_SOURCES_DIR': str(kb / 'sources'),
            'KB_OUTPUT_DIR': str(langbot / 'outputs'),
            'KB_AGENT_HOME': str(langbot / 'agent-home'),
            'PLUGIN__ENABLE': 'false',
            'BOX__ENABLED': 'false',
            'SYSTEM__ENABLE_ACCESS_CONTROL': 'false',
            'API__GLOBAL_API_KEY': API_KEY,
            'PYTHONUNBUFFERED': '1',
        }
    )
    return env


async def run(base: Path, say) -> dict:
    result: dict = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'pass': False}
    port = free_port()
    langbot, kb = prepare_root(base)
    env = server_env(langbot, kb)
    log_path = base / 'server.log'
    log = log_path.open('w', encoding='utf-8')
    process = subprocess.Popen(
        [
            str(PYTHON),
            str(MAIN),
            '--host',
            '127.0.0.1',
            '--port',
            str(port),
            '--profile',
            'prod',
        ],
        cwd=str(ROOT),
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    checks: dict[str, bool] = {}
    try:
        base_url = f'http://127.0.0.1:{port}'
        ready = False
        async with httpx.AsyncClient(base_url=base_url, timeout=20.0) as client:
            for _ in range(90):
                try:
                    response = await client.get('/healthz')
                    if response.status_code == 200:
                        ready = True
                        result['health'] = response.json()
                        break
                except httpx.HTTPError:
                    pass
                if process.poll() is not None:
                    break
                await asyncio.sleep(1)
            checks['healthz_200'] = ready
            if ready:
                no_key = await client.get('/mcp')
                checks['mcp_without_key_401'] = (
                    no_key.status_code == 401
                    and 'A valid LangBot API key is required' in no_key.text
                )

                headers = {
                    'X-API-Key': API_KEY,
                    'Accept': 'application/json, text/event-stream',
                    'Content-Type': 'application/json',
                }
                initialized = await client.post(
                    '/mcp',
                    headers=headers,
                    json={
                        'jsonrpc': '2.0',
                        'id': 1,
                        'method': 'initialize',
                        'params': {
                            'protocolVersion': '2025-06-18',
                            'capabilities': {},
                            'clientInfo': {'name': 'kb-a07-smoke', 'version': '0'},
                        },
                    },
                )
                init_payload = initialized.json() if initialized.headers.get(
                    'content-type', ''
                ).startswith('application/json') else {}
                result['initialize_status'] = initialized.status_code
                checks['mcp_initialize_200'] = (
                    initialized.status_code == 200
                    and init_payload.get('result', {}).get('serverInfo', {}).get('name') == 'LangBot'
                )

                listed = await client.post(
                    '/mcp',
                    headers=headers,
                    json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}},
                )
                tools = listed.json().get('result', {}).get('tools', []) if listed.status_code == 200 else []
                tool_names = {item.get('name') for item in tools}
                result['tool_count'] = len(tool_names)
                checks['mcp_tools_available'] = len(tool_names) >= 100 and 'list_mcp_servers' in tool_names

                servers = await client.post(
                    '/mcp',
                    headers=headers,
                    json={
                        'jsonrpc': '2.0',
                        'id': 3,
                        'method': 'tools/call',
                        'params': {'name': 'list_mcp_servers', 'arguments': {}},
                    },
                )
                checks['mcp_server_operation_works'] = (
                    servers.status_code == 200
                    and servers.json().get('result', {}).get('isError') is False
                )

        log.flush()
        log_text = log_path.read_text(encoding='utf-8', errors='replace')
        checks['mcp_mount_logged'] = 'MCP server mounted at /mcp' in log_text
        result['checks'] = checks
        result['pass'] = all(checks.values())
        result['log'] = str(log_path)
        result['port'] = port
    finally:
        process.terminate()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
        log.close()
    say(f"A07 MCP {json.dumps(result, ensure_ascii=False)}")
    return result


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out')
    parser.add_argument('--keep', action='store_true')
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix='kb-a07-mcp-') as tmp:
        result = await run(Path(tmp), lambda message: print(message, flush=True))
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if not args.json:
        for name, passed in result.get('checks', {}).items():
            print(f"{'PASS' if passed else 'FAIL'} {name}")
    return 0 if result.get('pass') else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
