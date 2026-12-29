from __future__ import annotations

import sys
from pathlib import Path

import pytest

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
def http(tmp_path):
    settings = load_settings(
        {
            'KB_PROFILE': 'test',
            'KB_ROOT': str(tmp_path / 'kb'),
            'KB_OUTPUT_DIR': str(tmp_path / 'outputs'),
            'LANGBOT_DATA_ROOT': str(tmp_path / 'langbot-data'),
        }
    )
    app = create_app(settings, knowledge=DummyKnowledge())
    return app.test_client()


@pytest.fixture()
def ext(monkeypatch):
    # 仓库根目录才在 extlib 包里（kb-next 自己的 sys.path 只有 src/）。
    root = str(Path(__file__).resolve().parents[3])
    if root not in sys.path:
        sys.path.append(root)
    import extlib.store as extstore

    docs = {
        cat: [
            {
                'id': 'doc-%s' % cat,
                'cat': cat,
                'title': '示例文档 %s' % cat,
                'std_no': 'GB/T 1' if cat == 'std' else '',
                'publisher': '发布方',
                'source_url': 'https://example.com/%s' % cat,
                'source_name': '来源',
                'impl_date': '2026-01-01',
                'status': 'current',
                'chunk_total': 2,
                'ingested_at': '2026-12-29 10:00:00',
            }
        ]
        for cat in ('std', 'lit', 'law', 'spec')
    }
    calls: dict = {}

    def list_docs(cat=None, status=None, limit=200):
        calls['list_docs'] = {'cat': cat, 'status': status, 'limit': limit}
        return list(docs.get(cat, []))[:limit]

    def stats():
        return {cat: {'docs': len(items), 'chunks': 2, 'current': len(items),
                      'superseded': 0, 'pending': 0} for cat, items in docs.items()}

    def doc_detail(doc_id, cat=None):
        if doc_id != 'doc-%s' % cat:
            return {'ok': False, 'id': doc_id, 'doc': None, 'original': [], 'zh': None,
                    'error': '条目不存在'}
        doc = dict(docs[cat][0])
        return {
            'ok': True,
            'id': doc_id,
            'doc': doc,
            'original': [{'chunk_idx': 0, 'text': '原文第一段'}],
            'zh': None,
        }

    monkeypatch.setattr(extstore, 'list_docs', list_docs)
    monkeypatch.setattr(extstore, 'stats', stats)
    monkeypatch.setattr(extstore, 'doc_detail', doc_detail)
    return {'calls': calls, 'docs': docs, 'store': extstore}


async def test_extlib_docs_lists_each_category(http, ext):
    for cat in ('std', 'lit', 'law', 'spec'):
        response = await http.get('/api/extlib/docs?cat=' + cat)
        assert response.status_code == 200
        data = await response.get_json()
        assert data['ok'] is True
        assert data['cat'] == cat
        assert data['count'] == 1
        assert data['docs'][0]['cat'] == cat
        assert ext['calls']['list_docs'] == {'cat': cat, 'status': None, 'limit': 200}


async def test_extlib_docs_defaults_to_std_and_rejects_unknown(http, ext):
    response = await http.get('/api/extlib/docs')
    data = await response.get_json()
    assert response.status_code == 200
    assert data['cat'] == 'std'
    assert data['docs'][0]['id'] == 'doc-std'

    response = await http.get('/api/extlib/docs?cat=nope')
    data = await response.get_json()
    assert response.status_code == 400
    assert data['ok'] is False

    response = await http.get('/api/extlib/docs?cat=std&limit=abc')
    assert response.status_code == 400


async def test_extlib_stats_and_doc_detail(http, ext):
    response = await http.get('/api/extlib/stats')
    data = await response.get_json()
    assert response.status_code == 200
    assert data['ok'] is True
    assert data['stats']['std']['docs'] == 1
    assert set(data['stats']) == {'std', 'lit', 'law', 'spec'}

    response = await http.get('/api/extlib/doc?id=doc-lit&cat=lit')
    data = await response.get_json()
    assert response.status_code == 200
    assert data['ok'] is True
    assert data['original'][0]['text'] == '原文第一段'

    response = await http.get('/api/extlib/doc?id=missing&cat=std')
    data = await response.get_json()
    assert response.status_code == 200
    assert data['ok'] is False

    response = await http.get('/api/extlib/doc')
    assert response.status_code == 400

    response = await http.get('/api/extlib/doc?id=doc-std&cat=nope')
    assert response.status_code == 400


async def test_extlib_read_failure_is_readable_503(http, ext, monkeypatch):
    def broken(**kwargs):
        raise RuntimeError('库文件损坏')

    monkeypatch.setattr(ext['store'], 'list_docs', broken)
    response = await http.get('/api/extlib/docs?cat=std')
    data = await response.get_json()
    assert response.status_code == 503
    assert data['ok'] is False
    assert '外部采集库读取失败' in data['error']
    assert '库文件损坏' in data['error']
