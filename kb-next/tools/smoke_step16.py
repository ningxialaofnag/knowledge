#!/usr/bin/env python3
"""第 16 步用户壳冒烟：真实 LangBot boot + Quart test client。

只使用临时 LangBot 根和只读 dev 知识根，不触碰生产 rag-stack。
覆盖：主壳 / 智能写作页 / 旧 /agent 302 / 旧智能体入口 404 / 知识接口 /
星图页面 / 资料区接口 / X-Forwarded-Prefix 子路径改写。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'tools') not in sys.path:
    sys.path.insert(0, str(ROOT / 'tools'))
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))

from smoke_native_agent import prepare_root  # noqa: E402


async def _get(client, path, *, method='GET', headers=None, **kwargs):
    if method == 'GET':
        response = await client.get(path, headers=headers, **kwargs)
    else:
        response = await client.open(path, method=method, headers=headers, **kwargs)
    text = await response.get_data(as_text=True)
    return response, text


async def run(args, say):
    result = {
        'time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'pass': False,
        'checks': {},
        'root': '',
    }
    checks = result['checks']
    root = Path(args.root).resolve() if args.root else Path(tempfile.mkdtemp(prefix='kb-next-step16-', dir='/tmp'))
    root.mkdir(parents=True, exist_ok=True)
    result['root'] = str(root)
    previous = os.getcwd()
    started = time.time()
    try:
        info = prepare_root(root, no_plugin_runtime=True)
        result['kb_root'] = info['kb_root']
        os.environ['WORKLIB_DISABLE'] = '1'
        os.chdir(root)
        from langbot.pkg.core import boot

        ap = await boot.make_app(asyncio.get_running_loop())
        result['boot_ok'] = True
        result['boot_elapsed_s'] = round(time.time() - started, 2)
        say(f'BOOT ok in {result["boot_elapsed_s"]}s root={root}')
        app = ap.http_ctrl.quart_app
        client = app.test_client()

        response, html = await _get(client, '/')
        checks['root_200'] = response.status_code == 200
        checks['root_is_product_shell'] = '知识中枢' in html and '智能写作' in html and '/writing' in html
        checks['root_not_renamed_agent'] = '智能体' not in html
        checks['root_has_no_upstream_brand'] = 'LangBot' not in html
        checks['root_has_no_admin_link'] = '/admin/' not in html
        checks['root_has_overview_api'] = '/api/knowledge/overview' in html
        checks['root_has_wiki_eval'] = '知识页' in html and '评估优化' in html

        response, writing = await _get(client, '/writing')
        checks['writing_200'] = response.status_code == 200
        checks['writing_page'] = '智能写作' in writing and '想让它干什么' in writing
        checks['writing_not_renamed_agent'] = '智能体' not in writing
        checks['writing_not_new_rank'] = '把事说清楚' not in writing
        checks['writing_not_old_agent'] = '办公助手' not in writing
        checks['writing_has_model_select'] = (
            'id="modelSelect"' in writing
            and '默认（继承系统设置）' in writing
            and '/api/chat/models' in writing
            and 'writing_model_uuid' in writing
        )
        checks['writing_no_skill_import'] = '导入技能？' not in writing
        checks['writing_has_skill_picker'] = (
            'id="skillBtn"' in writing
            and 'id="skillPanel"' in writing
            and '/api/skills' in writing
        )
        checks['writing_skill_after_material'] = (
            'id="matBtn"' in writing
            and 'id="skillBtn"' in writing
            and writing.index('id="matBtn"') < writing.index('id="skillBtn"')
        )
        checks['writing_model_in_bar_before_send'] = (
            '<div id="modelBar"' in writing
            and '<button id="sendBtn"' in writing
            and writing.index('<div id="modelBar"') < writing.index('<button id="sendBtn"')
        )
        checks['writing_has_chat_api'] = '/api/chat/stream' in writing
        checks['writing_handles_text'] = "case 'text':" in writing
        checks['writing_handles_role_progress'] = "case 'role_progress':" in writing

        response, _ = await _get(client, '/agent')
        checks['agent_redirect'] = (
            response.status_code in (301, 302, 303, 308)
            and 'writing' in str(response.headers.get('Location', ''))
        )

        response, text = await _get(client, '/admin/')
        checks['admin_404'] = response.status_code == 404
        try:
            checks['admin_404_json'] = json.loads(text).get('error') == 'not_found'
        except Exception:
            checks['admin_404_json'] = False
        response, _ = await _get(client, '/api/v1')
        checks['api_v1_404'] = response.status_code == 404
        response, _ = await _get(client, '/mcp')
        checks['mcp_404'] = response.status_code == 404

        response, text = await _get(client, '/api/knowledge/overview')
        payload = json.loads(text)
        checks['overview_200'] = response.status_code == 200 and payload.get('ok') is True
        checks['overview_fields'] = all(k in payload for k in ('docs', 'chunks', 'nodes', 'edges', 'kpages'))

        response, text = await _get(client, '/api/docs?limit=2')
        payload = json.loads(text)
        checks['docs_200'] = response.status_code == 200 and 'list' in payload
        checks['docs_counts'] = 'counts' in payload

        response, text = await _get(client, '/api/kpages?limit=2')
        payload = json.loads(text)
        checks['kpages_200'] = response.status_code == 200 and 'pages' in payload

        response, text = await _get(client, '/api/eval')
        payload = json.loads(text)
        checks['eval_200'] = response.status_code == 200 and 'metrics' in payload

        response, text = await _get(client, '/api/skills')
        payload = json.loads(text)
        rows = payload.get('skills') or []
        checks['skills_200'] = response.status_code == 200 and payload.get('ok') is True
        checks['skills_readonly_12'] = len(rows) >= 12 and all('body' not in row for row in rows)

        response, text = await _get(client, '/api/config')
        payload = json.loads(text)
        checks['config_200'] = response.status_code == 200 and 'graph' in payload and 'schedule' in payload
        checks['config_no_legacy_model'] = 'model' not in (payload.get('ai') or {})

        response, text = await _get(client, '/api/model/status')
        payload = json.loads(text)
        checks['model_status_200'] = response.status_code == 200 and payload.get('ok') is True

        from urllib.parse import quote

        response, text = await _get(client, '/api/search?q=' + quote('网络安全等级保护') + '&k=2')
        payload = json.loads(text)
        checks['search_200'] = response.status_code == 200 and payload.get('ok') is True

        response, text = await _get(client, '/api/nebula/meta')
        payload = json.loads(text)
        checks['nebula_meta_200'] = response.status_code == 200 and (
            'shown_nodes' in payload or 'total_nodes' in payload
        )

        response, html = await _get(client, '/nebula/universe/')
        checks['universe_200'] = response.status_code == 200 and '知识中枢' in html

        response, _ = await _get(client, '/static/ui-v2/shell.css')
        checks['static_css_200'] = response.status_code == 200
        response, _ = await _get(client, '/static/universe/ui.css')
        checks['universe_css_200'] = response.status_code == 200

        response, text = await _get(client, '/api/agent/materials?sid=smoke16')
        checks['materials_list_200'] = response.status_code == 200 and json.loads(text).get('ok') is True
        response, text = await _get(
            client,
            '/api/agent/materials/text',
            method='POST',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({'sid': 'smoke16', 'text': '第16步资料区冒烟文本', 'name': '冒烟资料'}),
        )
        checks['materials_text_200'] = response.status_code == 200 and json.loads(text).get('ok') is True
        response, text = await _get(client, '/api/agent/materials?sid=smoke16')
        checks['materials_roundtrip'] = (
            response.status_code == 200
            and any((row.get('name') == '冒烟资料') for row in (json.loads(text).get('items') or []))
        )

        response, html = await _get(client, '/', headers={'X-Forwarded-Prefix': '/kb'})
        checks['prefix_rewrite'] = (
            response.status_code == 200
            and '/kb/static/' in html
            and '/kb/api/' in html
            and '/kb/writing' in html
            and '/kb/nebula/' in html
        )
        response, html = await _get(client, '/writing', headers={'X-Forwarded-Prefix': '/kb'})
        checks['writing_prefix_no_double'] = (
            response.status_code == 200
            and '/kb/kb/' not in html
            and "fetch('/kb/api/chat/stream'" in html
        )
        response, html = await _get(
            client, '/nebula/universe/universe.js', headers={'X-Forwarded-Prefix': '/kb'}
        )
        checks['universe_prefix_no_double'] = (
            response.status_code == 200
            and 'appBase' not in html
            and "apiGet('/kb/api/nebula/meta')" in html
        )

        response, text = await _get(client, '/api/product/status')
        payload = json.loads(text)
        checks['product_status_200'] = response.status_code == 200 and payload.get('ok') is True

        response, text = await _get(client, '/api/about')
        payload = json.loads(text)
        checks['about_third_party'] = any(
            item.get('name') == 'LangBot' for item in (payload.get('third_party') or [])
        )
        checks['about_commit'] = bool(payload.get('commit'))

        response, review_html = await _get(client, '/')
        checks['security_headers'] = (
            response.headers.get('X-Content-Type-Options') == 'nosniff'
            and response.headers.get('X-Frame-Options') == 'SAMEORIGIN'
            and 'Access-Control-Allow-Origin' not in response.headers
        )

        result['pass'] = all(checks.values())
        say('CHECKS ' + json.dumps(checks, ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001
        result['error'] = f'{type(exc).__name__}: {exc}'
        result['traceback'] = __import__('traceback').format_exc()[-4000:]
        say('ERROR ' + result['error'])
    finally:
        try:
            os.chdir(previous)
        except Exception:
            pass
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out')
    args = parser.parse_args()

    def say(message: str) -> None:
        print(message, flush=True)

    result = asyncio.run(run(args, say))
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print('RESULT', 'PASS' if result['pass'] else 'FAIL')
        for key, value in result.get('checks', {}).items():
            print(f'{key}: {value}')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
