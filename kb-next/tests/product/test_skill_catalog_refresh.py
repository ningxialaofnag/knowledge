from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from quart import Quart

from langbot.pkg.product.settings import load_settings
from langbot.pkg.product.web_user import routes_shell


def _settings(tmp_path: Path):
    return load_settings({
        'KB_PROFILE': 'test',
        'KB_ROOT': str(tmp_path / 'kb'),
        'KB_OUTPUT_DIR': str(tmp_path / 'out'),
        'LANGBOT_DATA_ROOT': str(tmp_path / 'data'),
    })


def _client(fake_skills, tmp_path):
    app = Quart(__name__)
    routes_shell.register_routes(
        app, SimpleNamespace(product_skills=fake_skills), settings=_settings(tmp_path)
    )
    return app.test_client()


async def test_api_skills_reloads_empty_cache_instead_of_seed_only(tmp_path):
    class FakeSkills:
        def __init__(self):
            self.cached = {}
            self.calls = 0

        def cached_catalog(self):
            return dict(self.cached)

        async def catalog(self, *, force=False):
            self.calls += 1
            self.cached = {'ext-skill': {
                'id': 'ext-skill', 'name': '外部技能', 'kind': 'writing',
                'summary': '来自真实目录', 'source': 'external',
            }}
            return dict(self.cached)

    fake = FakeSkills()
    http = _client(fake, tmp_path)
    response = await http.get('/api/skills')
    payload = await response.get_json()
    assert response.status_code == 200 and payload['ok'] is True
    assert fake.calls == 1
    assert [row['id'] for row in payload['skills']] == ['ext-skill']


async def test_api_skills_returns_explicit_error_when_catalog_unavailable(tmp_path):
    class BrokenSkills:
        def cached_catalog(self):
            return {}

        async def catalog(self, *, force=False):
            raise RuntimeError('repo unavailable')

    http = _client(BrokenSkills(), tmp_path)
    response = await http.get('/api/skills')
    payload = await response.get_json()
    assert response.status_code == 503
    assert payload['ok'] is False
    assert '技能目录暂时不可用' in payload['error']
    assert 'skills' not in payload


async def test_api_skills_uses_nonempty_cache_without_reload(tmp_path):
    class CachedSkills:
        def __init__(self):
            self.cached = {'cached-skill': {
                'id': 'cached-skill', 'name': '缓存技能', 'kind': 'writing',
                'summary': '缓存', 'source': 'external',
            }}
            self.calls = 0

        def cached_catalog(self):
            return dict(self.cached)

        async def catalog(self, *, force=False):
            self.calls += 1
            return dict(self.cached)

    fake = CachedSkills()
    http = _client(fake, tmp_path)
    response = await http.get('/api/skills')
    payload = await response.get_json()
    assert response.status_code == 200 and payload['ok'] is True
    assert fake.calls == 0
    assert [row['id'] for row in payload['skills']] == ['cached-skill']
