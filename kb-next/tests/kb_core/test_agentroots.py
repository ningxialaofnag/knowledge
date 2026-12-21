from __future__ import annotations

from pathlib import Path

import pytest

from kb_core import config
from kb_core.knowledge import agentroots, docroots


@pytest.fixture()
def env(tmp_path: Path, monkeypatch):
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
    (docs / '通知.md').write_text('这是制度文件正文。', encoding='utf-8')
    monkeypatch.setenv('KB_DIRSYNC_ROOTS', str(nas))
    list_file = kb_root / '知识库位置.txt'
    monkeypatch.setenv('RAG_WORKDOCS_LIST', str(list_file))
    docroots.reset()
    yield {'kb_root': kb_root, 'data': data, 'workdocs': workdocs, 'nas': nas,
           'docs': docs, 'list_file': list_file}
    docroots.reset()


def test_add_remove_writes_shared_list_and_docroots_sees_extra(env):
    assert agentroots.status()['sources'] == []
    out = agentroots.add(str(env['docs']))
    assert out['ok'] is True
    lines = env['list_file'].read_text(encoding='utf-8').splitlines()
    assert lines[0] == str(env['workdocs'].resolve())
    assert lines[-1] == str(env['docs'].resolve())
    docroots.reset()
    roots = docroots.roots()
    assert len(roots) == 2
    assert roots[0]['primary'] is True and roots[1]['path'] == str(env['docs'].resolve())
    assert roots[1]['label'] == '制度文件'
    data = agentroots.status()
    assert data['sources'][0]['label'] == '制度文件'
    assert data['sources'][0]['exists'] is True

    agentroots.remove(str(env['docs']))
    docroots.reset()
    assert len(docroots.roots()) == 1
    assert agentroots.status()['sources'] == []
    with pytest.raises(ValueError):
        agentroots.remove(str(env['docs']))


def test_rejects_outside_inside_overlap_and_duplicates(env, monkeypatch, tmp_path):
    (tmp_path / 'outside').mkdir()
    with pytest.raises(ValueError, match='只能选数据盘'):
        agentroots.add(str(tmp_path / 'outside'))

    monkeypatch.setenv('KB_DIRSYNC_ROOTS', str(env['kb_root']))
    with pytest.raises(ValueError, match='知识库自己的目录'):
        agentroots.add(str(env['data']))
    monkeypatch.setenv('KB_DIRSYNC_ROOTS', str(env['nas']))

    agentroots.add(str(env['docs']))
    with pytest.raises(ValueError, match='已经在'):
        agentroots.add(str(env['docs']))
    parent = env['nas'] / '项目资料'
    parent.mkdir()
    agentroots.add(str(parent))
    child = env['nas'] / '项目资料' / '子目录'
    child.mkdir()
    with pytest.raises(ValueError, match='重叠'):
        agentroots.add(str(child))
    with pytest.raises(ValueError, match='重叠'):
        agentroots.add(str(env['nas']))


def test_doc_read_covers_extra_folder_but_not_outside(env, monkeypatch, tmp_path):
    from kb_core.tools import doc_read
    from kb_core.tools.registry import ToolError

    agentroots.add(str(env['docs']))
    docroots.reset()
    path = env['docs'] / '通知.md'
    assert doc_read.safe_path(str(path)) == str(path.resolve())
    text = doc_read.doc_read(path=str(path))
    assert '这是制度文件正文' in text

    # 只写文件名 / 「标签/文件名」也能落到只读来源里
    assert doc_read.safe_path('通知.md') == str(path.resolve())
    assert doc_read.safe_path('制度文件/通知.md') == str(path.resolve())

    outside = tmp_path / 'outside.md'
    outside.write_text('不该读到', encoding='utf-8')
    with pytest.raises(ToolError):
        doc_read.safe_path(str(outside))

    agentroots.remove(str(env['docs']))
    docroots.reset()
    with pytest.raises(ToolError):
        doc_read.safe_path(str(path))
