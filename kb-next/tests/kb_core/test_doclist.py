from __future__ import annotations

from pathlib import Path

import pytest

from kb_core import config
from kb_core.knowledge import docindex, doclist, fileops


@pytest.fixture()
def env(tmp_path: Path, monkeypatch):
    kb_root = tmp_path / 'kb'
    data = kb_root / 'data'
    sources = kb_root / 'sources'
    workdocs = sources / 'workdocs'
    for path in (data, workdocs, kb_root / 'inbox', kb_root / 'logs'):
        path.mkdir(parents=True, exist_ok=True)
    (workdocs / '通知.md').write_text('通知正文', encoding='utf-8')
    folder = workdocs / '项目'
    (folder / '子目录').mkdir(parents=True)
    (folder / '方案.txt').write_text('方案', encoding='utf-8')
    (folder / '子目录' / '说明.csv').write_text('a,b\n1,2\n', encoding='utf-8')
    (folder / '图.jpg').write_bytes(b'\xff\xd8\xff')
    (workdocs / '空目录' / '空的子目录').mkdir(parents=True)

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
        '项目/方案.txt': {'status': 'failed', 'progress': 0, 'status_note': '解析失败'},
        '项目/子目录/说明.csv': {'status': 'pending', 'progress': 0},
    })
    docindex.invalidate(block=True)
    doclist.invalidate()
    return {'workdocs': workdocs}


def test_list_files_cross_directory_filters_and_pagination(env):
    data = doclist.list_files(limit=2)
    assert data['ok'] is True
    assert data['all_total'] == 4
    assert data['total'] == 4
    assert len(data['files']) == 2 and data['has_more'] is True
    assert data['counts'] == {
        'completed': 1, 'processing': 0, 'pending': 1, 'failed': 1, 'archived': 1,
    }

    page = doclist.list_files(limit=50)
    rows = {row['path']: row for row in page['files']}
    assert set(rows) == {'通知.md', '项目/方案.txt', '项目/子目录/说明.csv', '项目/图.jpg'}
    assert rows['项目/图.jpg']['status'] == 'archived'
    assert rows['项目/图.jpg']['type'] == 'JPG'
    assert rows['项目/图.jpg']['ingested'] is False
    assert rows['项目/方案.txt']['status'] == 'failed'

    folder = doclist.list_files(dir_path='项目')
    assert folder['total'] == 3
    assert folder['all_total'] == 4
    assert {r['path'] for r in folder['files']} == {
        '项目/方案.txt', '项目/子目录/说明.csv', '项目/图.jpg',
    }
    assert folder['counts']['failed'] == 1 and folder['counts']['archived'] == 1

    one = doclist.list_files(q='说明')
    assert one['total'] == 1 and one['files'][0]['path'] == '项目/子目录/说明.csv'
    archived = doclist.list_files(status='archived')
    assert archived['total'] == 1 and archived['files'][0]['path'] == '项目/图.jpg'
    by_name = doclist.list_files(sort='name')
    names = [r['name'] for r in by_name['files']]
    assert names == sorted(names, key=str.lower)
    with pytest.raises(ValueError, match='不支持的文章状态'):
        doclist.list_files(status='nope')


def test_remove_empty_dir_only_and_rejects_non_empty(env):
    workdocs = env['workdocs']
    assert (workdocs / '空目录').is_dir()
    result = doclist.remove_empty_dir('空目录')
    assert result['path'] == '空目录'
    assert not (workdocs / '空目录').exists()
    with pytest.raises(ValueError, match='还有 3 个文件'):
        doclist.remove_empty_dir('项目')
    assert (workdocs / '项目' / '方案.txt').is_file()
    with pytest.raises(ValueError, match='根目录'):
        doclist.remove_empty_dir('')
    with pytest.raises(ValueError):
        doclist.remove_empty_dir('../outside')
