from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import pytest

from kb_core import config
from kb_core.knowledge import docindex, doclist, fileops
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
    sources = kb_root / 'sources'
    workdocs = sources / 'workdocs'
    for path in (data, workdocs, kb_root / 'inbox', kb_root / 'logs'):
        path.mkdir(parents=True, exist_ok=True)
    (workdocs / '通知.md').write_text('通知', encoding='utf-8')
    folder = workdocs / '项目'
    folder.mkdir()
    (folder / '方案.txt').write_text('方案', encoding='utf-8')
    (folder / '图.jpg').write_bytes(b'jpg')
    (workdocs / '空目录').mkdir()

    monkeypatch.setattr(config, 'KB_ROOT', str(kb_root))
    monkeypatch.setattr(config, 'KB_DATA_ROOT', str(data))
    monkeypatch.setattr(config, 'KB_SOURCES_ROOT', str(sources))
    monkeypatch.setattr(config, 'KB_WORKDOCS_DIR', str(workdocs))
    monkeypatch.setattr(config, 'KB_INBOX_DIR', str(kb_root / 'inbox'))
    monkeypatch.setattr(config, 'KB_LOG_DIR', str(kb_root / 'logs'))
    monkeypatch.setattr(fileops, 'ROOT', str(workdocs))
    monkeypatch.setattr(docindex, 'ROOT', str(workdocs))
    monkeypatch.setattr(docindex, 'status_map', lambda *a, **k: {
        '通知.md': {'status': 'completed', 'progress': 100},
        '项目/方案.txt': {'status': 'failed', 'progress': 0},
    })
    docindex.invalidate(block=True)
    doclist.invalidate()

    settings = load_settings({
        'KB_PROFILE': 'test',
        'KB_ROOT': str(kb_root),
        'KB_OUTPUT_DIR': str(tmp_path / 'outputs'),
        'LANGBOT_DATA_ROOT': str(tmp_path / 'langbot-data'),
    })
    app = create_app(settings, knowledge=DummyKnowledge())
    return app.test_client(), {'workdocs': workdocs}


async def test_fs_all_and_rmdir_routes(client):
    http, env = client
    response = await http.get('/api/fs/all?limit=2')
    assert response.status_code == 200
    data = await response.get_json()
    assert data['ok'] is True
    assert data['all_total'] == 3 and data['total'] == 3
    assert len(data['files']) == 2 and data['has_more'] is True
    assert data['counts']['archived'] == 1

    response = await http.get('/api/fs/all?dir=' + quote('项目') + '&status=failed')
    data = await response.get_json()
    assert response.status_code == 200
    assert data['total'] == 1 and data['files'][0]['path'] == '项目/方案.txt'

    response = await http.get('/api/fs/all?status=nope')
    assert response.status_code == 400
    response = await http.post('/api/fs/rmdir', json={'path': '空目录'})
    data = await response.get_json()
    assert response.status_code == 200 and data['ok'] is True
    assert not (env['workdocs'] / '空目录').exists()
    response = await http.post('/api/fs/rmdir', json={'path': '项目'})
    data = await response.get_json()
    assert response.status_code == 400
    assert '还有' in data['error']


async def test_docs_delete_rejects_backslash_escape(client, tmp_path: Path):
    http, env = client
    outside = tmp_path / 'outside.txt'
    outside.write_text('outside-secret', encoding='utf-8')
    rel = os.path.relpath(outside, env['workdocs']).replace(os.sep, '\\')
    response = await http.post(
        '/api/docs/delete',
        json={'paths': [rel], 'delete_files': True},
    )
    assert response.status_code == 400
    assert outside.is_file()
