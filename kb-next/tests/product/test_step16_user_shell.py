from __future__ import annotations

import json
from pathlib import Path

import pytest

from langbot.pkg.product.app import create_app
from langbot.pkg.product.settings import load_settings


def _settings(tmp_path: Path):
    return load_settings(
        {
            'KB_PROFILE': 'test',
            'KB_ROOT': str(tmp_path / 'kb-root'),
            'KB_OUTPUT_DIR': str(tmp_path / 'outputs'),
            'LANGBOT_DATA_ROOT': str(tmp_path / 'langbot-data'),
        }
    )


class FakeKnowledge:
    ready = True
    workers = 2

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def status(self) -> dict:
        return {'ready': True, 'workers': 2}

    async def aclose(self) -> None:
        return None

    async def overview(self) -> dict:
        self.calls.append(('overview',))
        return {
            'docs': 3,
            'workdocs': 3,
            'chunks': 12,
            'index_sources': 4,
            'nodes': 5,
            'edges': 6,
            'kpages': 2,
            'counts': {'completed': 2, 'pending': 1, 'processing': 0, 'failed': 0},
            'graph': {'nodes': 5, 'edges': 6},
            'vector': {'sources': 4, 'chunks': 12},
        }

    async def inventory(self, *, force: bool = False) -> dict:
        self.calls.append(('inventory', force))
        return {
            'docs': [
                {'path': '制度/a.docx', 'name': 'a.docx', 'ext': 'docx', 'size': 100,
                 'mtime': 1.0, 'status': 'completed'},
                {'path': '制度/b.pdf', 'name': 'b.pdf', 'ext': 'pdf', 'size': 200,
                 'mtime': 2.0, 'status': 'pending'},
            ],
            'total': 2,
            'counts': {'completed': 1, 'pending': 1, 'processing': 0, 'failed': 0},
            'kpage_total': 2,
            'vector_sources': 1,
            'compiled_total': 0,
            'generated_at': '2026-12-20 01:00:00',
        }

    async def kpages(self) -> list[dict]:
        self.calls.append(('kpages',))
        return [
            {'id': 'p1', 'title': '制度总览', 'summary': '说明', 'tags': ['制度'],
             'category': '制度', 'source': '制度/a.docx', 'quality': {'score': 90}},
        ]

    async def search_stats(self) -> dict:
        self.calls.append(('search_stats',))
        return {'index': {'ready': True, 'chunks': 12}, 'cache': {'entries': 0}}

    async def graph(self) -> dict:
        self.calls.append(('graph',))
        return {
            'nodes': {
                'c1': {'label': '制度', 'type': 'concept'},
                's1': {'label': 'a.docx', 'type': 'source'},
            },
            'edges': [{'from': 's1', 'to': 'c1', 'weight': 1}],
        }

    async def search_ex(self, query, **kwargs):
        self.calls.append(('search_ex', query, kwargs))
        return {'results': [{'source': '制度/a.docx', 'text': '正文', 'score': 0.2}],
                'mode': 'hybrid', 'cached': False, 'bm25_ready': True}

    async def answer(self, query, k=8, *, history=None, filters=None, provided=None):
        self.calls.append(('answer', query, k, history, filters, provided))
        return {'ok': True, 'query': query, 'answer': '回答'}

    async def get(self, source, max_chars=20000):
        return '正文'


@pytest.fixture()
def client(tmp_path: Path):
    fake = FakeKnowledge()
    app = create_app(_settings(tmp_path), knowledge=fake)
    return app.test_client(), fake


async def test_shell_pages_and_removed_entries(client):
    http, _fake = client
    # 独立的 2.0 新壳入口已删除：产品只向旧壳内嵌提供文档 / 上传 / 设置组件。
    response = await http.get('/')
    assert response.status_code == 404

    response = await http.get('/agent-settings?embed=1&page=docs')
    html = await response.get_data(as_text=True)
    assert response.status_code == 200
    assert '知识中枢' in html and '文档管理' in html
    assert '智能体' not in html
    assert 'id="v-docs"' in html
    assert 'id="v-upload"' in html
    assert 'id="v-settings"' in html
    assert 'class="side"' not in html
    assert '<header class="topbar">' not in html
    assert 'fsEnsure' in html
    upload_response = await http.get('/agent-settings?embed=1&page=upload')
    upload_html = await upload_response.get_data(as_text=True)
    assert upload_response.status_code == 200
    assert 'id="v-upload"' in upload_html
    assert '上传文章到文档库' in upload_html
    assert 'LangBot' not in html
    assert '/admin/' not in html
    assert 'data-sec="model"' not in html
    assert 'data-sec="skills"' not in html
    assert 'data-sec="mobile"' not in html
    assert '<section class="view" id="v-dash">' not in html
    assert '<section class="view" id="v-wiki">' not in html
    assert '<section class="view" id="v-nebula">' not in html
    assert response.headers.get('X-Content-Type-Options') == 'nosniff'
    assert response.headers.get('X-Frame-Options') == 'SAMEORIGIN'
    assert 'Access-Control-Allow-Origin' not in response.headers

    response = await http.get('/agent-settings?embed=1&page=upload')
    upload_html = await response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'id="v-upload"' in upload_html and '上传文章' in upload_html

    response = await http.get('/agent-settings?embed=1&only=agent')
    settings_html = await response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'const ONLY_AGENT' in settings_html
    assert 'agent_model' in settings_html

    response = await http.get('/writing')
    writing = await response.get_data(as_text=True)
    assert response.status_code == 200
    assert '智能写作' in writing and '想让它干什么' in writing
    assert '智能体' not in writing
    assert '把事说清楚' not in writing
    assert '办公助手' not in writing
    assert 'id="modelSelect"' in writing
    assert '默认（继承系统设置）' in writing
    assert '模型设置' in writing and 'settings#agent_model' in writing
    assert 'target="_parent"' in writing
    assert '/api/chat/models' in writing
    assert 'model_uuid' in writing and 'writing_model_uuid' in writing
    assert writing.index('id="input"') < writing.index('id="modelSelect"')
    assert '导入技能？' not in writing
    assert 'id="skillBtn"' in writing and 'id="skillPanel"' in writing
    assert '/api/skills' in writing
    assert writing.index('id="matBtn"') < writing.index('id="skillBtn"')
    assert writing.index('<div id="modelBar"') < writing.index('<button id="sendBtn"')
    assert writing.index('<div id="skillBar"') < writing.index('<div id="box"')
    assert '自动（推荐）' in writing and '手动多选' in writing
    assert 'skills: skillChoice.skills' in writing
    assert 'skill: skillChoice.skill' in writing
    assert '/api/chat/stream' in writing
    assert "case 'text':" in writing
    assert "case 'role_progress':" in writing
    assert '未通过' in writing
    assert "const B =" not in writing
    assert '导入技能？' not in writing

    response = await http.get('/agent')
    assert response.status_code in (301, 302, 303, 308)
    assert 'writing' in str(response.headers.get('Location', ''))
    # A-07：管理端收敛到产品系统设置；最小产品壳不加载原生控制面。
    admin = await http.get('/admin/')
    assert admin.status_code == 302
    assert '/?page=settings' in admin.headers.get('Location', '')
    assert (await http.get('/api/v1')).status_code == 404
    assert (await http.get('/mcp')).status_code == 404
    assert (await http.get('/api/update/status')).status_code == 404
    rejected = await http.get('/home/knowledge')
    rejected_payload = await rejected.get_json()
    assert rejected_payload['error'] == 'not_found'
    assert rejected_payload['path'] == '/home/knowledge'

    about = await (await http.get('/api/about')).get_json()
    assert about['third_party'][0]['name'] == 'LangBot'
    assert about['commit']
    status = await (await http.get('/api/product/status')).get_json()
    assert status['edition'] == 'kb-next' and status['capabilities']['knowledge'] is True


async def test_overview_docs_and_kpages_use_product_knowledge(client):
    http, fake = client
    response = await http.get('/api/knowledge/overview')
    payload = await response.get_json()
    assert response.status_code == 200
    assert payload['docs'] == 3 and payload['kpages'] == 2
    assert ('overview',) in fake.calls

    response = await http.get('/api/docs?limit=1')
    payload = await response.get_json()
    assert response.status_code == 200
    assert payload['total'] == 2 and len(payload['list']) == 1
    assert payload['list'][0]['name'] == 'b.pdf'

    response = await http.get('/api/docs?status=completed')
    payload = await response.get_json()
    assert [row['name'] for row in payload['list']] == ['a.docx']

    response = await http.get('/api/kpages?limit=1')
    payload = await response.get_json()
    assert response.status_code == 200
    assert payload['pages'][0]['title'] == '制度总览'

    response = await http.get('/api/topics')
    payload = await response.get_json()
    assert payload['topics'] == [{'name': '制度', 'count': 1}]

    response = await http.get('/api/eval')
    payload = await response.get_json()
    assert response.status_code == 200
    assert payload['ok'] is True and payload['metrics']


async def test_old_agent_materials_path_roundtrip(client):
    http, _fake = client
    response = await http.post(
        '/api/agent/materials/text',
        json={'sid': 'utest16', 'text': '这是一份测试资料', 'name': '测试资料'},
    )
    payload = await response.get_json()
    assert response.status_code == 200
    assert payload['ok'] is True
    assert any(item['name'] == '测试资料' for item in payload['items'])

    response = await http.get('/api/agent/materials?sid=utest16')
    payload = await response.get_json()
    assert payload['ok'] is True
    assert any(item['name'] == '测试资料' for item in payload['items'])


async def test_skills_read_only_payload(client):
    http, _fake = client
    response = await http.get('/api/skills')
    payload = await response.get_json()
    assert response.status_code == 200
    assert payload['ok'] is True
    assert len(payload['skills']) >= 12
    assert all('body' not in row for row in payload['skills'])
    assert 'body' not in payload['skills'][0]


async def test_knowledge_config_whitelist(client, tmp_path: Path, monkeypatch):
    from langbot.pkg.product import knowledge_settings

    monkeypatch.setattr(knowledge_settings, 'config_file', lambda: tmp_path / 'config' / 'system.json')
    response = await client[0].post('/api/config', json={'graph': {'link_threshold': 0.5}})
    payload = await response.get_json()
    assert response.status_code == 200
    assert payload['config']['graph']['link_threshold'] == 0.5

    response = await client[0].post('/api/config', json={'ai': {'model': 'should-not-write'}})
    payload = await response.get_json()
    assert response.status_code == 400
    assert '不允许修改' in payload['error']

    legacy = tmp_path / 'config' / 'system.json'
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text(json.dumps({
        'ai': {'model': 'legacy-model', 'temperature': 0.3},
        'upload': {'inbox_dir': '/secret/inbox', 'auto_ingest': False},
        'unexpected': {'token': 'must-not-leak'},
    }), encoding='utf-8')
    response = await client[0].get('/api/config')
    payload = await response.get_json()
    assert payload['ai']['temperature'] == 0.3
    assert 'model' not in payload['ai']
    assert 'inbox_dir' not in payload['upload']
    assert 'unexpected' not in payload


async def test_prefix_rewrite_and_static(client):
    http, _fake = client
    response = await http.get('/agent-settings?embed=1&page=docs', headers={'X-Forwarded-Prefix': '/kb'})
    html = await response.get_data(as_text=True)
    assert response.status_code == 200
    assert '/kb/static/' in html
    assert '/kb/api/' in html
    assert 'id="v-docs"' in html

    response = await http.get('/agent-settings', headers={'X-Forwarded-Prefix': '/kb'})
    settings_html = await response.get_data(as_text=True)
    assert response.status_code == 200
    assert '/kb/static/ui-v2/settings-agent.js' in settings_html
    assert '/kb/api/' in settings_html
    assert '/kb/kb/' not in settings_html

    response = await http.get('/static/ui-v2/shell.css')
    assert response.status_code == 200
    assert 'text/css' in response.content_type
    response = await http.get('/static/universe/ui.css')
    assert response.status_code == 200
    response = await http.get('/nebula/universe/')
    assert response.status_code == 200

    response = await http.get('/writing', headers={'X-Forwarded-Prefix': '/kb'})
    writing = await response.get_data(as_text=True)
    assert response.status_code == 200
    assert '/kb/kb/' not in writing
    assert "fetch('/kb/api/chat/stream'" in writing
    assert '"/kb/?page=docs"' in writing
    assert 'const B =' not in writing

    response = await http.get('/nebula/universe/universe.js', headers={'X-Forwarded-Prefix': '/kb'})
    script = await response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'appBase' not in script
    assert "apiGet('/kb/api/nebula/meta')" in script


async def test_product_upload_limit_covers_material_limit():
    from langbot.pkg.api.http.controller.main import MAX_FILE_SIZE
    from langbot.pkg.product.web_user.routes_materials import MAX_MATERIAL_BYTES

    assert MAX_FILE_SIZE >= MAX_MATERIAL_BYTES == 20 * 1024 * 1024


async def test_docx_preview_works_without_mammoth(tmp_path: Path):
    from docx import Document

    from langbot.pkg.product.web_user import doc_preview

    source = tmp_path / 'preview.docx'
    document = Document()
    document.add_paragraph('预览测试标题')
    document.save(source)
    inner, text = doc_preview.render_docx(str(source))
    assert '预览测试标题' in inner
    assert '预览测试标题' in text


async def test_prefix_does_not_rewrite_document_preview_html():
    from quart import Quart, Response

    from langbot.pkg.product.web_user.prefix import apply_prefix

    app = Quart(__name__)

    @app.get('/api/nebula/doc/view')
    async def preview():
        return Response("<p>正文里写着 '/api/should-not-change'</p>", mimetype='text/html')

    app.after_request(apply_prefix)
    response = await app.test_client().get(
        '/api/nebula/doc/view', headers={'X-Forwarded-Prefix': '/kb'}
    )
    body = await response.get_data(as_text=True)
    assert "/api/should-not-change" in body
    assert '/kb/api/should-not-change' not in body
