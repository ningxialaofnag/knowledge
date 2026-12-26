from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from kb_core import config
from kb_core.knowledge import dirsync


@pytest.fixture()
def env(tmp_path: Path, monkeypatch):
    kb_root = tmp_path / 'kb'
    data = kb_root / 'data'
    sources = kb_root / 'sources'
    workdocs = sources / 'workdocs'
    inbox = kb_root / 'inbox'
    logs = kb_root / 'logs'
    for path in (data, workdocs, inbox, logs):
        path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, 'KB_ROOT', str(kb_root))
    monkeypatch.setattr(config, 'KB_DATA_ROOT', str(data))
    monkeypatch.setattr(config, 'KB_SOURCES_ROOT', str(sources))
    monkeypatch.setattr(config, 'KB_WORKDOCS_DIR', str(workdocs))
    monkeypatch.setattr(config, 'KB_INBOX_DIR', str(inbox))
    monkeypatch.setattr(config, 'KB_LOG_DIR', str(logs))
    monkeypatch.setattr(config, 'KB_KPAGE_DIR', str(data / 'knowledge_pages'))
    monkeypatch.setattr(config, 'KB_DB_DIR', str(data / 'lancedb'))
    monkeypatch.setattr(config, 'KB_VAULT_DIR', str(data / 'wiki'))
    monkeypatch.setattr(config, 'KB_MODEL_PATH', str(kb_root / 'model'))
    monkeypatch.setattr(config, 'KB_ONNX_MODEL_PATH', str(kb_root / 'model.onnx'))
    nas = tmp_path / 'nas'
    docs = nas / '制度文件'
    docs.mkdir(parents=True)
    (docs / '通知.md').write_text('通知正文', encoding='utf-8')
    (docs / 'sub').mkdir()
    (docs / 'sub' / '说明.txt').write_text('说明', encoding='utf-8')
    monkeypatch.setenv('KB_DIRSYNC_ROOTS', str(nas))
    return {'kb_root': kb_root, 'data': data, 'nas': nas, 'docs': docs, 'logs': logs}


def test_add_list_update_remove_and_state_file(env, monkeypatch, tmp_path):
    src = dirsync.add_source(str(env['docs']), label='制度', recursive=True, recheck_min=30)
    assert src['id'].startswith('ds') and src['label'] == '制度'
    state_path = env['data'] / 'dirsync' / 'state.json'
    assert json.loads(state_path.read_text())['sources'][0]['id'] == src['id']
    data = dirsync.status()
    assert data['ok'] is True and len(data['sources']) == 1
    assert data['sources'][0]['due'] is True
    assert data['roots'] == [str(env['nas'].resolve())]

    updated = dirsync.update_source(src['id'], label='制度来源', recheck_min=15, enabled=False)
    assert updated['label'] == '制度来源' and updated['enabled'] is False
    assert dirsync.status()['sources'][0]['recheck_min'] == 15

    dirsync.save_manifest(src['id'], {'files': {'通知.md': {'size': 1}}})
    assert (env['data'] / 'dirsync' / 'manifests' / f'{src["id"]}.json').exists()
    dirsync.remove_source(src['id'])
    assert dirsync.status()['sources'] == []
    assert not (env['data'] / 'dirsync' / 'manifests' / f'{src["id"]}.json').exists()
    with pytest.raises(ValueError):
        dirsync.remove_source(src['id'])


def test_add_rejects_outside_root_inside_kb_overlap_and_duplicate_label(env, monkeypatch, tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    with pytest.raises(ValueError, match='只能挂'):
        dirsync.add_source(str(outside))

    monkeypatch.setenv('KB_DIRSYNC_ROOTS', str(tmp_path))
    with pytest.raises(ValueError, match='知识库自己的目录'):
        dirsync.add_source(str(env['data']))
    monkeypatch.setenv('KB_DIRSYNC_ROOTS', str(env['nas']))

    parent = dirsync.add_source(str(env['docs']), label='上层')
    child = env['docs'] / 'sub'
    with pytest.raises(ValueError, match='重叠'):
        dirsync.add_source(str(child))
    with pytest.raises(ValueError, match='已经加过'):
        dirsync.add_source(str(env['docs']))

    other = env['nas'] / '另一份'
    other.mkdir()
    with pytest.raises(ValueError, match='同名'):
        dirsync.add_source(str(other), label=parent['label'])
    # 换一个名字可以加，改名撞到已有名字也会被拒绝。
    second = dirsync.add_source(str(other), label='另一份')
    with pytest.raises(ValueError, match='同名'):
        dirsync.update_source(second['id'], label=parent['label'])
    assert dirsync.update_source(second['id'], enabled=False)['enabled'] is False


def test_browse_lists_only_dirs_and_counts_documents(env, monkeypatch):
    (env['docs'] / '.hidden').mkdir()
    (env['docs'] / 'node_modules').mkdir()
    data = dirsync.browse('')
    assert data['path'] == '' and data['roots'] == [str(env['nas'].resolve())]
    data = dirsync.browse(str(env['nas']))
    assert data['path'] == str(env['nas'].resolve())
    assert [x['name'] for x in data['dirs']] == ['制度文件']
    assert data['dirs'][0]['files'] == 1
    data = dirsync.browse(str(env['docs']))
    assert [x['name'] for x in data['dirs']] == ['sub']
    with pytest.raises(ValueError, match='只能浏览'):
        dirsync.browse('/etc')
    with pytest.raises(ValueError, match='目录不存在'):
        dirsync.browse(str(env['nas'] / '不存在'))


def test_default_roots_are_not_hardcoded_to_nas_and_support_any_local_folder(env, monkeypatch):
    monkeypatch.delenv('KB_DIRSYNC_ROOTS', raising=False)
    monkeypatch.delenv('RAG_DIRSYNC_ROOTS', raising=False)
    roots = dirsync.allowed_roots()
    assert '/vol2' not in roots
    assert any(r == '/' for r in roots) or os.name == 'nt'
    # 本机临时目录（不在 /vol2）现在也能浏览。
    data = dirsync.browse(str(env['docs']))
    assert data['path'] == str(env['docs'].resolve())


def test_estimate_reports_docs_and_bytes(env):
    data = dirsync.estimate(str(env['docs']))
    assert data['ok'] is True and data['files'] == 2
    assert data['bytes'] == len('通知正文'.encode()) + len('说明'.encode())
    assert data['partial'] is False


def test_status_marks_missing_or_empty_external_source_offline(env):
    src = dirsync.add_source(str(env['docs']), label='移动硬盘')
    dirsync.save_manifest(src['id'], {'files': {
        '通知.md': {'size': 12, 'mtime': 1, 'sha': 'x'},
    }})
    hidden = env['nas'] / '制度文件-已拔掉'
    env['docs'].rename(hidden)
    offline = dirsync.status(with_progress=False)['sources'][0]
    assert offline['offline'] is True
    assert '未连接' in offline['offline_reason'] or '不可用' in offline['offline_reason']
    # 空的挂载点也不能被当成“源里删光了”：仍有清单记录时是离线。
    hidden.rename(env['docs'])
    (env['docs'] / '通知.md').unlink()
    (env['docs'] / 'sub' / '说明.txt').unlink()
    (env['docs'] / 'sub').rmdir()
    empty = dirsync.status(with_progress=False)['sources'][0]
    assert empty['offline'] is True
    assert '可能移动硬盘/U 盘已断开' in empty['offline_reason']


def test_status_progress_groups_by_source_label(env, monkeypatch):
    from kb_core.knowledge import docindex

    src = dirsync.add_source(str(env['docs']), label='制度')
    smap = {
        '制度/通知.md': {'path': '制度/通知.md', 'status': 'completed', 'status_note': '已解析入库'},
        '制度/sub/说明.txt': {'path': '制度/sub/说明.txt', 'status': 'failed', 'status_note': '解析失败'},
        '其他/x.md': {'path': '其他/x.md', 'status': 'pending', 'status_note': '等待入库'},
    }
    monkeypatch.setattr(docindex, 'status_map', lambda *a, **k: smap)
    data = dirsync.status(with_progress=True)
    ingest = data['sources'][0]['ingest']
    assert ingest['total'] == 2
    assert ingest['completed'] == 1 and ingest['failed'] == 1
    assert ingest['failed_files'][0]['path'] == '制度/sub/说明.txt'
    assert dirsync.status()['sources'][0]['id'] == src['id']


def test_start_scan_invokes_existing_worker(env, monkeypatch, tmp_path):
    worker = tmp_path / 'worker'
    worker.mkdir()
    (worker / 'dirsync.py').write_text(
        'import json, os\n'
        'class _C: pass\n'
        'config = _C()\n'
        'config.DATA_DIR = os.environ.get("RAG_DATA_DIR")\n'
        'config.LOG_DIR = os.environ.get("RAG_LOG_DIR")\n'
        'LOCKF = os.path.join(config.LOG_DIR, ".dirsync.lock")\n'
        'def scan_many(ids=None, limit=60):\n'
        '    open(os.path.join(config.DATA_DIR, "stub-scan.json"), "w").write('
        'json.dumps({"ids": ids, "limit": limit}))\n'
        '    return [{"id": (ids or [None])[0], "copied": 1}]\n'
        'def _process_inbox():\n'
        '    open(os.path.join(config.DATA_DIR, "stub-inbox.txt"), "w").write("1")\n'
        '    return 1\n',
        encoding='utf-8',
    )
    monkeypatch.setenv('KB_WORKER_ROOT', str(worker))
    src = dirsync.add_source(str(env['docs']), label='制度')
    started = dirsync.start_scan(ids=[src['id']], limit=7)
    assert started['ok'] is True and started['started'] is True
    marker = env['data'] / 'stub-scan.json'
    deadline = time.time() + 10
    while time.time() < deadline and not marker.exists():
        time.sleep(0.05)
    assert marker.exists(), '既有目录同步工人没有被调用'
    payload = json.loads(marker.read_text())
    assert payload == {'ids': [src['id']], 'limit': 7}
    inbox_marker = env['data'] / 'stub-inbox.txt'
    while time.time() < deadline and not inbox_marker.exists():
        time.sleep(0.05)
    assert inbox_marker.exists()
    with pytest.raises(ValueError, match='没有这个目录'):
        dirsync.start_scan(ids=['nope'])


def test_start_scan_without_sources_does_not_spawn(env, monkeypatch):
    monkeypatch.setattr(dirsync, '_worker_root', lambda: '')
    result = dirsync.start_scan(ids=None)
    assert result['ok'] is True and result['started'] is False
    src = dirsync.add_source(str(env['docs']), label='制度')
    with pytest.raises(RuntimeError, match='旧目录同步程序不可用'):
        dirsync.start_scan(ids=[src['id']])
