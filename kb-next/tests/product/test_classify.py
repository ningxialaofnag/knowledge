from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from kb_core import config
from langbot.pkg.product.app import create_app
from langbot.pkg.product.classify import ClassifyError, ClassifyService, auto_k, valid_name
from langbot.pkg.product.settings import load_settings


class DummyKnowledge:
    ready = True
    workers = 1

    def status(self) -> dict:
        return {'ready': True, 'workers': 1}

    async def aclose(self) -> None:
        return None


class FakeBridge:
    def __init__(self, names):
        self.names = list(names)
        self.calls = 0

    def chat(self, messages, **kwargs):
        name = self.names[self.calls % len(self.names)]
        self.calls += 1
        return json.dumps({'name': name, 'desc': '测试描述'}, ensure_ascii=False)


def _vectors():
    rng = np.random.default_rng(0)
    centers = np.zeros((6, 512), dtype='float32')
    for i in range(6):
        centers[i, i] = 1.0
    src, vec = [], []
    plan = [('业务A', 24), ('业务B', 20), ('业务C', 16), ('对话/dsh', 14), ('对话/豆包', 10)]
    for c, (prefix, n) in enumerate(plan):
        for i in range(n):
            v = centers[c] + rng.normal(scale=0.02, size=512).astype('float32')
            v /= np.linalg.norm(v)
            src.append('%s/主题文档%d.docx' % (prefix, i))
            vec.append(v)
    return src, np.asarray(vec, dtype='float32')


def _settings(tmp_path: Path):
    return load_settings({
        'KB_PROFILE': 'test',
        'KB_ROOT': str(tmp_path / 'kb'),
        'KB_OUTPUT_DIR': str(tmp_path / 'outputs'),
        'LANGBOT_DATA_ROOT': str(tmp_path / 'langbot-data'),
    })


def _service(tmp_path: Path, bridge=None):
    svc = ClassifyService(_settings(tmp_path), model_bridge=bridge)
    src, vec = _vectors()
    svc._load_vectors = lambda: (src, vec)
    svc._load_texts = lambda s: {x: '示例正文' for x in s}
    return svc


def test_auto_k_and_name_rules():
    assert auto_k(10) == 6
    assert auto_k(5857) == 14
    assert auto_k(300000) == 40
    assert valid_name(' 招投标 ') == '招投标'
    with pytest.raises(ClassifyError):
        valid_name('   ')
    with pytest.raises(ClassifyError):
        valid_name('一二三四五六七八九十一二三四五六七')


async def test_draft_naming_apply_rename_and_rollback(tmp_path: Path):
    svc = _service(tmp_path)
    draft = svc.run_now('fast', 'manual', 3)
    assert len(draft['business']['galaxies']) == 3
    assert draft['dialogue']['name'] == '对话记录'
    assert all(c['level'] == 2 and c['parent_id'] == 'conv' for c in draft['dialogue']['children'])
    assert draft['assignments']['biz'] and draft['assignments']['conv']

    # S-28：重名不拦；空名拒绝；name_ai 不被覆盖
    g1 = draft['business']['galaxies'][0]
    g2 = draft['business']['galaxies'][1]
    svc.apply()
    old_ai = g1['name_ai']
    res = svc.rename(g1['id'], '招投标')
    assert res['galaxy']['name'] == '招投标'
    cur = svc.current()
    row = svc._ref(cur, g1['id'])
    assert row['name'] == '招投标'
    assert row['name_ai'] == old_ai
    assert old_ai in (row.get('search_aliases') or [])
    assert '招投标' in (row.get('search_aliases') or [])
    res2 = svc.rename(g2['id'], '招投标')
    assert g1['id'] in res2['duplicates']
    with pytest.raises(ClassifyError):
        svc.rename(g1['id'], ' ')
    svc.restore_name(g1['id'])
    assert svc._ref(svc.current(), g1['id'])['name'] == old_ai

    # 回滚：上一版仍在
    d2 = svc.build_draft('fast', 'auto', None)
    svc._write(svc.draft_path, d2)
    svc.apply()
    assert svc.current()['version'] == 2
    svc.rollback()
    assert svc.current()['version'] == 1
    assert [h['action'] for h in svc.history()][:2] == ['rollback', 'apply']


async def test_dialogue_top_galaxy_and_fold(tmp_path: Path):
    # S-29：对话记录是独立顶层星系；值守类子类默认折叠
    svc = _service(tmp_path, bridge=FakeBridge(['值守巡检', '知识问答', '写作辅助']))
    draft = svc.run_now('ai', 'manual', 2)
    assert draft['mechanism'] == 'ai'
    assert draft['dialogue']['id'] == 'conv'
    kids = draft['dialogue']['children']
    assert kids and any(k['fold'] for k in kids)
    assert all(k['parent_id'] == 'conv' and k['level'] == 2 for k in kids)


async def test_carry_old_names_when_k_changes(tmp_path: Path):
    svc = _service(tmp_path)
    svc.run_now('fast', 'manual', 3)
    svc.apply()
    old = {g['name'] for g in svc.current()['business']['galaxies']}
    d2 = svc.build_draft('fast', 'manual', 3)  # 同数据同 seed -> 质心一致，应全部继承
    names = {g['name'] for g in d2['business']['galaxies']}
    assert names == old
    assert all(g.get('carried_from') for g in d2['business']['galaxies'])


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    kb_root = tmp_path / 'kb'
    data = kb_root / 'data'
    for p in (data, kb_root / 'sources' / 'workdocs', kb_root / 'inbox', kb_root / 'logs'):
        p.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, 'KB_ROOT', str(kb_root))
    monkeypatch.setattr(config, 'KB_DATA_ROOT', str(data))
    settings = load_settings({
        'KB_PROFILE': 'test',
        'KB_ROOT': str(kb_root),
        'KB_OUTPUT_DIR': str(tmp_path / 'outputs'),
        'LANGBOT_DATA_ROOT': str(tmp_path / 'langbot-data'),
    })
    app = create_app(settings, knowledge=DummyKnowledge())
    svc = app.extensions['classify_service']
    src, vec = _vectors()
    svc._load_vectors = lambda: (src, vec)
    svc._load_texts = lambda s: {x: '示例正文' for x in s}
    svc.run_now('fast', 'manual', 3)
    return app.test_client(), svc


async def test_routes_status_guard_rename_apply(client):
    http, svc = client
    r = await http.get('/api/classify/status')
    assert r.status_code == 200
    data = await r.get_json()
    assert data['ok'] and data['draft'] and data['mechanism'] == 'fast'

    # 无写守卫 -> 403
    r = await http.post('/api/classify/apply', json={})
    assert r.status_code == 403

    h = {'X-KB-Shell': '1'}
    r = await http.post('/api/classify/apply', json={}, headers=h)
    assert r.status_code == 200
    assert (await r.get_json())['current']['version'] == 1

    gid = svc.current()['business']['galaxies'][0]['id']
    r = await http.post('/api/classify/rename', json={'galaxy_id': gid, 'name': '招投标'}, headers=h)
    assert r.status_code == 200
    r = await http.post('/api/classify/rename', json={'galaxy_id': gid, 'name': ' '}, headers=h)
    assert r.status_code == 400
    r = await http.get('/api/classify/health')
    assert (await r.get_json())['ready'] is True
    r = await http.get('/api/classify/history')
    assert (await r.get_json())['items']


async def test_nebula_tree_uses_current_classification(tmp_path: Path, monkeypatch):
    from langbot.pkg.product.web_user import nebula_tree

    svc = _service(tmp_path)
    draft = svc.run_now('fast', 'manual', 3)
    svc._write(svc.current_path, draft)
    monkeypatch.setattr(nebula_tree, 'CLASSIFY', str(svc.data_dir))
    nebula_tree._cache.update({'key': None, 'tree': None})
    tree = nebula_tree.build()
    names = [d['name'] for d in tree['domains']]
    assert '对话记录' in names and '业务文档' in names
    conv = next(d for d in tree['domains'] if d['id'] == 'conv')
    assert conv['children'] and all(c['id'].startswith('conv/') for c in conv['children'])
    node = 'conv/' + conv['children'][0]['id'].split('/')[1]
    rows = nebula_tree.docs_of(node)
    assert rows and all(s.startswith('对话/') for s in rows)
    biz = next(d for d in tree['domains'] if d['id'] == 'biz')
    assert biz['children']


async def test_rollback_can_cycle_between_versions(tmp_path: Path):
    """B-13：回滚后当前版要留成可识别的历史，可连续回滚回去。"""
    svc = _service(tmp_path)
    svc.run_now('fast', 'manual', 3)
    svc.apply()
    v1 = svc.current()['version']
    d2 = svc.build_draft('fast', 'auto', None)
    svc._write(svc.draft_path, d2)
    svc.apply()
    v2 = svc.current()['version']
    assert v2 != v1
    svc.rollback()
    assert svc.current()['version'] == v1
    svc.rollback()
    assert svc.current()['version'] == v2


async def test_background_draft_write_waits_for_rename_lock(tmp_path: Path):
    """B-14：后台任务写草稿前必须等 _lock，不能覆盖并发改名。"""
    import threading
    import time

    svc = _service(tmp_path)
    draft = svc.build_draft('fast', 'manual', 3)
    svc.build_draft = lambda *a, **k: draft  # type: ignore[method-assign]
    svc._lock.acquire()
    t = threading.Thread(target=svc._run_job, args=('fast', 'manual', 3), daemon=True)
    t.start()
    time.sleep(0.3)
    blocked = not svc.draft_path.exists()
    svc._lock.release()
    t.join(timeout=5)
    assert blocked, '后台任务在持锁期间写了草稿'
    assert svc.draft_path.exists()


async def test_concurrent_apply_only_once(tmp_path: Path):
    """B-15：同一草稿并发 apply，第二次必须失败且不写重复版本历史。"""
    import threading

    svc = _service(tmp_path)
    svc.run_now('fast', 'manual', 3)
    svc.apply()
    d2 = svc.build_draft('fast', 'auto', None)
    svc._write(svc.draft_path, d2)
    out = []

    def worker():
        try:
            out.append(('ok', svc.apply()['ok']))
        except ClassifyError as exc:
            out.append(('err', str(exc)))

    ts = [threading.Thread(target=worker) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=5)
    assert sorted(x[0] for x in out) == ['err', 'ok'], out
    versions = sorted(p.name for p in svc.versions_dir.glob('v*.json'))
    assert len(versions) == 1, versions


async def test_persisted_running_without_thread_reports_interrupted(tmp_path: Path):
    """B-16：state.json 残留 running 且线程不在时，必须返回 interrupted 而非永久 running。"""
    import json

    svc = _service(tmp_path)
    svc.state_path.parent.mkdir(parents=True, exist_ok=True)
    svc.state_path.write_text(json.dumps({'status': 'running', 'stage': 'vectors'}), encoding='utf-8')
    st = svc.state()
    assert st['running'] is False
    assert st['status'] == 'interrupted'
    assert '中断' in st.get('message', '')


async def test_classify_writes_reject_non_object_and_non_bool(client):
    """B-17：数组/字符串请求体返回 400；draft="false" 不被当真。"""
    http, svc = client
    h = {'X-KB-Shell': '1'}
    r = await http.post('/api/classify/run', json=[1], headers=h)
    assert r.status_code == 400
    r = await http.post('/api/classify/run', json='x', headers=h)
    assert r.status_code == 400
    gid = svc.draft()['business']['galaxies'][0]['id']
    r = await http.post('/api/classify/rename', json={'galaxy_id': gid, 'name': '测试', 'draft': 'false'}, headers=h)
    assert r.status_code == 400
    r = await http.post('/api/classify/restore', json={'galaxy_id': gid, 'draft': 'false'}, headers=h)
    assert r.status_code == 400
    r = await http.post('/api/classify/draft/names', json=['x'], headers=h)
    assert r.status_code == 400


async def test_save_draft_names_all_or_nothing(tmp_path: Path):
    """B-18：批量改名中第二个名字非法时，第一个也不能已经落盘。"""
    svc = _service(tmp_path)
    svc.run_now('fast', 'manual', 3)
    gs = svc.draft()['business']['galaxies']
    g1, g2 = gs[0], gs[1]
    old1, old2 = g1['name'], g2['name']
    with pytest.raises(ClassifyError):
        svc.save_draft_names({g1['id']: '新名一', g2['id']: ' '})
    after = svc.draft()
    assert svc._ref(after, g1['id'])['name'] == old1
    assert svc._ref(after, g2['id'])['name'] == old2
    res = svc.save_draft_names({g1['id']: '新名一', g2['id']: '新名二'})
    assert {x['id'] for x in res['saved']} == {g1['id'], g2['id']}
    after = svc.draft()
    assert svc._ref(after, g1['id'])['name'] == '新名一'
    assert svc._ref(after, g2['id'])['name'] == '新名二'
