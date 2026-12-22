from __future__ import annotations

import os
from pathlib import Path

import pytest

from kb_core import config
from kb_core.knowledge import docadmin, docroots


@pytest.fixture()
def env(tmp_path: Path, monkeypatch):
    kb_root = tmp_path / 'kb'
    data = kb_root / 'data'
    sources = kb_root / 'sources'
    workdocs = sources / 'workdocs'
    for path in (data, workdocs, kb_root / 'inbox', kb_root / 'logs',
                 data / 'knowledge_pages'):
        path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, 'KB_ROOT', str(kb_root))
    monkeypatch.setattr(config, 'KB_DATA_ROOT', str(data))
    monkeypatch.setattr(config, 'KB_SOURCES_ROOT', str(sources))
    monkeypatch.setattr(config, 'KB_WORKDOCS_DIR', str(workdocs))
    monkeypatch.setattr(config, 'KB_KPAGE_DIR', str(data / 'knowledge_pages'))
    monkeypatch.setattr(config, 'KB_INBOX_DIR', str(kb_root / 'inbox'))
    monkeypatch.setattr(config, 'KB_LOG_DIR', str(kb_root / 'logs'))
    monkeypatch.delenv('RAG_WORKDOCS_LIST', raising=False)

    calls: list[str] = []
    monkeypatch.setattr(docadmin.wiki, 'delete_source', lambda rel: calls.append(rel))
    monkeypatch.setattr(docadmin, '_kp_by_source', lambda: {})
    monkeypatch.setattr(docadmin, '_remove_from_night_state', lambda *a, **k: 0)
    monkeypatch.setattr(docadmin, '_clear_caches', lambda **k: None)
    monkeypatch.setattr(docadmin.unlisted, 'add', lambda *a, **k: None)
    monkeypatch.setattr(docadmin.graph_tools, 'notify_removed', lambda *a, **k: 0)
    docroots.reset()
    yield {'workdocs': workdocs, 'calls': calls, 'tmp': tmp_path}
    docroots.reset()


def test_delete_paths_rejects_backslash_escape(env):
    workdocs = env['workdocs']
    outside_file = env['tmp'] / 'outside.txt'
    outside_file.write_text('outside-secret', encoding='utf-8')
    outside_dir = env['tmp'] / 'outside_dir'
    outside_dir.mkdir()
    (outside_dir / 'secret.txt').write_text('outside-dir-secret', encoding='utf-8')
    rel_file = os.path.relpath(outside_file, workdocs).replace(os.sep, '\\')
    rel_dir = os.path.relpath(outside_dir, workdocs).replace(os.sep, '\\')

    with pytest.raises(ValueError, match='路径不合法'):
        docadmin.delete_paths([rel_file], delete_files=True)
    assert outside_file.is_file()
    assert env['calls'] == []

    with pytest.raises(ValueError, match='路径不合法'):
        docadmin.delete_paths([rel_dir], delete_files=True)
    assert (outside_dir / 'secret.txt').is_file()
    assert env['calls'] == []


def test_delete_paths_still_removes_normal_file_and_dir(env):
    workdocs = env['workdocs']
    keep = workdocs / 'keep.txt'
    keep.write_text('ok', encoding='utf-8')
    result = docadmin.delete_paths(['keep.txt'], delete_files=True)
    assert result['deleted'] == 1 and not keep.exists()

    sub = workdocs / 'sub'
    sub.mkdir()
    (sub / 'inside.txt').write_text('ok', encoding='utf-8')
    result = docadmin.delete_paths(['sub'], delete_files=True)
    assert result['deleted'] == 1 and not sub.exists()
