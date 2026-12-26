from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import pytest

from kb_core import config
from kb_core.knowledge import dirsync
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
    settings = load_settings(
        {
            'KB_PROFILE': 'test',
            'KB_ROOT': str(kb_root),
            'KB_OUTPUT_DIR': str(tmp_path / 'outputs'),
            'LANGBOT_DATA_ROOT': str(tmp_path / 'langbot-data'),
        }
    )
    app = create_app(settings, knowledge=DummyKnowledge())
    return app.test_client(), {'docs': docs, 'nas': nas, 'data': data}


async def test_dirsync_routes_crud_and_browse(client, monkeypatch):
    http, env = client
    response = await http.get('/api/dirsync?progress=0')
    assert response.status_code == 200
    data = await response.get_json()
    assert data['ok'] is True and data['sources'] == []
    assert data['roots'] == [str(env['nas'].resolve())]

    response = await http.get('/api/dirsync/browse')
    data = await response.get_json()
    assert response.status_code == 200 and data['roots']
    response = await http.get(f'/api/dirsync/browse?path={env["nas"]}')
    data = await response.get_json()
    assert data['dirs'][0]['name'] == '制度文件'
    response = await http.get('/api/dirsync/browse?path=/etc')
    assert response.status_code == 400
    assert (await response.get_json())['ok'] is False

    response = await http.post('/api/dirsync/add?progress=0', json={
        'path': str(env['docs']), 'label': '制度', 'recheck_min': 30,
    })
    data = await response.get_json()
    assert response.status_code == 200 and data['ok'] is True
    sid = data['source']['id']
    assert data['sources'][0]['label'] == '制度'

    response = await http.post('/api/dirsync/add?progress=0', json={'path': str(env['docs'])})
    assert response.status_code == 400

    response = await http.post('/api/dirsync/update?progress=0', json={
        'id': sid, 'label': '制度来源', 'enabled': False, 'recheck_min': 45,
    })
    data = await response.get_json()
    assert response.status_code == 200
    assert data['source']['label'] == '制度来源'
    assert data['source']['enabled'] is False and data['source']['recheck_min'] == 45

    response = await http.get('/api/dirsync?progress=0')
    data = await response.get_json()
    assert data['sources'][0]['id'] == sid

    response = await http.post('/api/dirsync/remove?progress=0', json={'id': sid})
    data = await response.get_json()
    assert response.status_code == 200 and data['sources'] == []

    response = await http.post('/api/dirsync/remove?progress=0', json={'id': sid})
    assert response.status_code == 400


async def test_dirsync_scan_validates_and_reports_worker_result(client, monkeypatch):
    http, env = client
    response = await http.post('/api/dirsync/add?progress=0', json={
        'path': str(env['docs']), 'label': '制度',
    })
    sid = (await response.get_json())['source']['id']

    response = await http.post('/api/dirsync/scan', json={'id': 'nope'})
    assert response.status_code == 400

    monkeypatch.setattr(dirsync, 'start_scan', lambda ids=None, limit=60: {
        'ok': True, 'started': True, 'already': False,
    })
    response = await http.post('/api/dirsync/scan', json={'id': sid})
    data = await response.get_json()
    assert response.status_code == 200 and data['started'] is True

    monkeypatch.setattr(dirsync, 'start_scan', lambda ids=None, limit=60: {
        'ok': True, 'started': False, 'already': True, 'running': True,
    })
    response = await http.post('/api/dirsync/scan', json={})
    data = await response.get_json()
    assert data['already'] is True

    def _broken(ids=None, limit=60):
        raise RuntimeError('旧目录同步程序不可用（找不到 dirsync.py）')

    monkeypatch.setattr(dirsync, 'start_scan', _broken)
    response = await http.post('/api/dirsync/scan', json={})
    assert response.status_code == 500
    assert '旧目录同步程序不可用' in (await response.get_json())['error']


async def test_dirsync_status_reports_sync_and_ingest_progress(client, monkeypatch):
    http, env = client
    from kb_core.knowledge import docindex

    monkeypatch.setattr(docindex, 'status_map', lambda *a, **k: {
        '制度/通知.md': {'path': '制度/通知.md', 'status': 'completed', 'status_note': ''},
        '制度/失败.pdf': {'path': '制度/失败.pdf', 'status': 'failed', 'status_note': '解析失败'},
    })
    response = await http.post('/api/dirsync/add?progress=0', json={
        'path': str(env['docs']), 'label': '制度',
    })
    assert response.status_code == 200

    response = await http.get('/api/dirsync?progress=1')
    data = await response.get_json()
    item = data['sources'][0]
    assert item['ingest']['total'] == 2
    assert item['ingest']['completed'] == 1 and item['ingest']['failed'] == 1
    assert item['ingest']['failed_files'][0]['path'] == '制度/失败.pdf'
    assert item['last_result'] is None


async def test_ingest_progress_route_returns_worker_snapshot(client, monkeypatch):
    http, env = client
    from kb_core.knowledge import ingest_progress

    monkeypatch.setattr(ingest_progress, 'snapshot', lambda force=False: {
        'ok': True, 'total': 3, 'completed': 2, 'pending': 1, 'processing': 0,
        'failed': 0, 'percent': 66.7, 'running': False, 'starting': False,
        'current_file': '', 'shards': [], 'compile': {'total': 3, 'backlog': 1, 'percent': 66.7},
    })
    response = await http.get('/api/ingest/progress')
    data = await response.get_json()
    assert response.status_code == 200 and data['ok'] is True
    assert data['total'] == 3 and data['pending'] == 1
    assert data['compile']['backlog'] == 1


async def test_estimate_and_workdir_routes(client, tmp_path):
    http, env = client
    response = await http.get(f'/api/dirsync/estimate?path={quote(str(env["docs"]))}')
    data = await response.get_json()
    assert response.status_code == 200
    assert data['ok'] is True and data['files'] == 1 and data['bytes'] == len('通知'.encode())

    response = await http.get('/api/workdir')
    data = await response.get_json()
    assert response.status_code == 200 and data['ok'] is True
    assert data['current'] == str(env['docs'].parent.parent.joinpath('kb', 'sources', 'workdocs').resolve())

    response = await http.post('/api/workdir/set', json={'path': 'relative-path'})
    assert response.status_code == 400
    assert '绝对路径' in (await response.get_json())['error']

    target = tmp_path / '新工作目录'
    target.mkdir()
    response = await http.post('/api/workdir/set', json={'path': str(target)})
    data = await response.get_json()
    assert response.status_code == 200 and data['ok'] is True
    assert data['old_dir'] == str(env['docs'].parent.parent.joinpath('kb', 'sources', 'workdocs').resolve())
    assert data['pending'] is True and data['saved'] == str(target.resolve())
