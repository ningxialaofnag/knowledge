#!/usr/bin/env python3
"""A-07 固定冒烟：完整 boot 后验证恢复的 /api/v1、知识库桥、管理端与配置。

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
API_KEY = 'a07-backend-smoke-key'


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
        if not key.startswith(('KB_', 'RAG_', 'LANGBOT_', 'SPACE__', 'PLUGIN__', 'BOX__', 'SYSTEM__', 'API__'))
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
            # 冒烟不向 Space 发送遥测/版本请求；其余 A-07 配置保持原生默认。
            'SPACE__DISABLE_TELEMETRY': 'true',
            'SPACE__DISABLE_RELEASE_CHECK': 'true',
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
                headers = {'X-API-Key': API_KEY}
                no_key = await client.get('/api/v1/agents')
                checks['api_v1_requires_auth'] = no_key.status_code == 401

                root = await client.get('/api/v1')
                checks['api_v1_root_200'] = root.status_code == 200

                agents = await client.get('/api/v1/agents', headers=headers)
                checks['api_v1_agents_200'] = agents.status_code == 200

                mcp_servers = await client.get('/api/v1/mcp/servers', headers=headers)
                checks['api_v1_mcp_servers_200'] = (
                    mcp_servers.status_code == 200
                    and isinstance(mcp_servers.json().get('data', {}).get('servers'), list)
                )

                knowledge = await client.get('/api/v1/knowledge/bases', headers=headers)
                bases = knowledge.json().get('data', {}).get('bases', []) if knowledge.status_code == 200 else []
                checks['knowledge_bridge_200'] = (
                    knowledge.status_code == 200
                    and any(item.get('uuid') == 'knowledgehub' for item in bases)
                )

                files = await client.get(
                    '/api/v1/knowledge/bases/knowledgehub/files', headers=headers
                )
                checks['knowledge_files_200'] = files.status_code == 200

                retrieved = await client.post(
                    '/api/v1/knowledge/bases/knowledgehub/retrieve',
                    headers=headers,
                    json={'query': 'A-07', 'retrieval_settings': {'top_k': 3}},
                )
                checks['knowledge_retrieve_200'] = (
                    retrieved.status_code == 200
                    and isinstance(retrieved.json().get('data', {}).get('results'), list)
                )

                admin = await client.get('/admin')
                checks['admin_redirect_302'] = (
                    admin.status_code == 302
                    and '/?page=settings' in admin.headers.get('location', '')
                )

                llms = await client.get('/llms.txt')
                checks['llms_txt_200'] = llms.status_code == 200 and 'LangBot' in llms.text

                info = await client.get('/api/v1/system/info')
                info_data = info.json().get('data', {}) if info.status_code == 200 else {}
                checks['native_cloud_info_restored'] = (
                    info.status_code == 200
                    and info_data.get('deployment_mode') == 'oss'
                    and info_data.get('enable_marketplace') is True
                    and info_data.get('cloud_service_url') == 'https://space.langbot.app'
                    and 'disable_telemetry' not in info_data
                )
                result['system_info'] = {
                    key: info_data.get(key)
                    for key in (
                        'deployment_mode',
                        'enable_marketplace',
                        'cloud_service_url',
                        'disable_models_service',
                    )
                }

        log.flush()
        log_text = log_path.read_text(encoding='utf-8', errors='replace')
        checks['native_routes_logged'] = (
            'GET /api/v1/knowledge/bases' in log_text
            and 'GET /api/v1/system/info' in log_text
        )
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
    say(f"A07 backend {json.dumps(result, ensure_ascii=False)}")
    return result


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out')
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix='kb-a07-backend-') as tmp:
        result = await run(Path(tmp), lambda message: print(message, flush=True))
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if not args.json:
        for name, passed in result.get('checks', {}).items():
            print(f"{'PASS' if passed else 'FAIL'} {name}")
    return 0 if result.get('pass') else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
