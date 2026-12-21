from __future__ import annotations

from pathlib import Path

import pytest

from kb_core import config
from kb_core.knowledge import docroots
from langbot.pkg.product.app import create_app
from langbot.pkg.product.settings import load_settings


class DummyKnowledge:
    ready = True
    workers = 1

    def status(self) -> dict:
        return {'ready': True, 'workers': 1}

    async def aclose(self) -> None:
        return None


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    kb_root = tmp_path / 'kb'
    data = kb_root / 'data'
    workdocs = kb_root / 'sources' / 'workdocs'
    for path in (data, workdocs, kb_root / 'inbox', kb_root / 'logs'):
        path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, 'KB_ROOT', str(kb_root))
    monkeypatch.setattr(config, 'KB_DATA_ROOT', str(data))
    monkeypatch.setattr(config, 'KB_SOURCES_ROOT', str(kb_root / 'sources'))
    monkeypatch.setattr(config, 'KB_WORKDOCS_DIR', str(workdocs))
    monkeypatch.setattr(config, 'KB_INBOX_DIR', str(kb_root / 'inbox'))
    monkeypatch.setattr(config, 'KB_LOG_DIR', str(kb_root / 'logs'))
    nas = tmp_path / 'nas'
    docs = nas / '制度文件'
    docs.mkdir(parents=True)
    (docs / '通知.md').write_text('通知', encoding='utf-8')
    monkeypatch.setenv('KB_DIRSYNC_ROOTS', str(nas))
    monkeypatch.setenv('RAG_WORKDOCS_LIST', str(kb_root / '知识库位置.txt'))
    docroots.reset()
    settings = load_settings(
        {
            'KB_PROFILE': 'test',
            'KB_ROOT': str(kb_root),
            'KB_OUTPUT_DIR': str(tmp_path / 'outputs'),
            'LANGBOT_DATA_ROOT': str(tmp_path / 'langbot-data'),
        }
    )
    app = create_app(settings, knowledge=DummyKnowledge())
    yield app.test_client(), {'docs': docs, 'nas': nas, 'kb_root': kb_root}
    docroots.reset()


async def test_agentroots_routes_crud_and_browse(client):
    http, env = client
    response = await http.get('/api/agentroots')
    data = await response.get_json()
    assert response.status_code == 200 and data['ok'] is True and data['sources'] == []
    assert data['roots'] == [str(env['nas'].resolve())]

    response = await http.post('/api/agentroots/add', json={'path': str(env['docs'])})
    data = await response.get_json()
    assert response.status_code == 200 and data['sources'][0]['label'] == '制度文件'
    assert (env['kb_root'] / '知识库位置.txt').read_text(encoding='utf-8').strip()

    response = await http.get('/api/agentroots/browse')
    data = await response.get_json()
    assert response.status_code == 200 and data['roots']
    response = await http.get(f'/api/agentroots/browse?path={env["nas"]}')
    data = await response.get_json()
    assert data['dirs'][0]['name'] == '制度文件'
    response = await http.get('/api/agentroots/browse?path=/etc')
    assert response.status_code == 400

    response = await http.post('/api/agentroots/add', json={'path': str(env['docs'])})
    assert response.status_code == 400
    response = await http.post('/api/agentroots/remove', json={'path': str(env['docs'])})
    data = await response.get_json()
    assert response.status_code == 200 and data['sources'] == []
    response = await http.post('/api/agentroots/remove', json={'path': str(env['docs'])})
    assert response.status_code == 400
