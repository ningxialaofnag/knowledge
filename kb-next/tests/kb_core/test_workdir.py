from __future__ import annotations

from pathlib import Path

import pytest

from kb_core import config
from kb_core.knowledge import agentroots, dirsync, docroots, workdir


@pytest.fixture()
def env(tmp_path: Path, monkeypatch):
    kb_root = tmp_path / 'kb'
    data = kb_root / 'data'
    sources = kb_root / 'sources'
    workdocs = sources / 'workdocs'
    outputs = tmp_path / 'outputs'
    for path in (data, workdocs, kb_root / 'inbox', kb_root / 'logs', outputs):
        path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, 'KB_ROOT', str(kb_root))
    monkeypatch.setattr(config, 'KB_DATA_ROOT', str(data))
    monkeypatch.setattr(config, 'KB_SOURCES_ROOT', str(sources))
    monkeypatch.setattr(config, 'KB_WORKDOCS_DIR', str(workdocs))
    monkeypatch.setattr(config, 'KB_INBOX_DIR', str(kb_root / 'inbox'))
    monkeypatch.setattr(config, 'KB_LOG_DIR', str(kb_root / 'logs'))
    monkeypatch.setattr(config, 'KB_KPAGE_DIR', str(data / 'knowledge_pages'))
    monkeypatch.setattr(config, 'KB_DB_DIR', str(data / 'lancedb'))
    monkeypatch.setattr(config, 'KB_VAULT_DIR', str(data / 'wiki'))
    monkeypatch.setattr(config, 'KB_OUTPUT_ROOT', str(outputs))
    monkeypatch.delenv('KB_DIRSYNC_ROOTS', raising=False)
    monkeypatch.delenv('RAG_DIRSYNC_ROOTS', raising=False)
    list_file = kb_root / '知识库位置.txt'
    monkeypatch.setenv('RAG_WORKDOCS_LIST', str(list_file))
    (workdocs / '合同').mkdir(parents=True)
    (workdocs / '合同' / '甲.md').write_text('甲', encoding='utf-8')
    (workdocs / '制度').mkdir()
    (workdocs / '制度' / '乙.txt').write_text('乙', encoding='utf-8')
    readonly = tmp_path / '只读资料'
    readonly.mkdir()
    list_file.write_text(f'{workdocs}\n{readonly}\n', encoding='utf-8')
    docroots.reset()
    yield {'tmp': tmp_path, 'kb_root': kb_root, 'data': data,
           'workdocs': workdocs, 'readonly': readonly, 'list_file': list_file}
    docroots.reset()


def test_set_primary_copies_files_keeps_old_and_preserves_extras(env):
    target = env['tmp'] / '新工作目录'
    target.mkdir()
    before = workdir.status()
    assert before['current'] == str(env['workdocs'].resolve())
    assert before['pending'] is False and before['exists'] is True
    result = workdir.set_primary(str(target))
    assert result['ok'] is True
    assert result['copied_files'] == 2
    assert result['copied_bytes'] == 6
    assert (target / '合同' / '甲.md').read_text(encoding='utf-8') == '甲'
    assert (target / '制度' / '乙.txt').read_text(encoding='utf-8') == '乙'
    # 旧目录原样保留，不删不改。
    assert (env['workdocs'] / '合同' / '甲.md').read_text(encoding='utf-8') == '甲'
    lines = env['list_file'].read_text(encoding='utf-8').splitlines()
    assert lines[0] == str(target.resolve())
    assert lines[1] == str(env['readonly'].resolve())
    # 待重启期间再加只读来源，不能把旧主目录插回第一行、把新目录降级成只读。
    extra = env['tmp'] / '再加一个只读'
    extra.mkdir()
    agentroots.add(str(extra))
    lines = env['list_file'].read_text(encoding='utf-8').splitlines()
    assert lines[0] == str(target.resolve())
    assert str(extra.resolve()) in lines
    after = workdir.status()
    assert after['pending'] is True and after['saved'] == str(target.resolve())
    # 重启前仍按当前配置使用旧目录，不能把新首行误当只读附加来源。
    docroots.reset()
    roots = docroots.roots()
    assert roots[0]['path'] == str(env['workdocs'].resolve())
    assert [r['path'] for r in roots[1:]] == [str(env['readonly'].resolve()), str(extra.resolve())]
    # 模拟重启后配置读到新首行。
    config.KB_WORKDOCS_DIR = str(target.resolve())
    docroots.reset()
    roots = docroots.roots()
    assert roots[0]['path'] == str(target.resolve())
    assert [r['path'] for r in roots[1:]] == [str(env['readonly'].resolve()), str(extra.resolve())]
    assert workdir.status()['pending'] is False


def test_rejects_nonempty_relative_overlap_and_internal_dirs(env, monkeypatch):
    target = env['tmp'] / '已有文件'
    target.mkdir()
    (target / 'x.txt').write_text('x', encoding='utf-8')
    with pytest.raises(ValueError, match='已经有文件'):
        workdir.set_primary(str(target))
    with pytest.raises(ValueError, match='绝对路径'):
        workdir.set_primary('relative-dir')
    with pytest.raises(ValueError, match='已经是当前工作目录'):
        workdir.set_primary(str(env['workdocs']))
    child = env['workdocs'] / '子目录'
    child.mkdir()
    with pytest.raises(ValueError, match='不能放在当前工作目录里面'):
        workdir.set_primary(str(child))
    with pytest.raises(ValueError, match='软件自己的数据目录'):
        workdir.set_primary(str(env['data']))
    # 与已登记的资料目录重叠也拒绝。
    source = env['tmp'] / '来源'
    source.mkdir()
    dirsync.add_source(str(source))
    empty = env['tmp'] / '空的'
    empty.mkdir()
    monkeypatch.delenv('KB_DIRSYNC_ROOTS', raising=False)
    # 直接把来源路径本身当目标：非空或重叠都应在落盘前拒绝。
    with pytest.raises(ValueError):
        workdir.set_primary(str(source))
    # 目标仍空、当前配置未变。
    assert workdir.status()['current'] == str(env['workdocs'].resolve())
    assert env['list_file'].read_text(encoding='utf-8').splitlines()[0] == str(env['workdocs'].resolve())


def test_copy_failure_leaves_current_and_target_untouched(env, monkeypatch):
    target = env['tmp'] / '新位置'
    target.mkdir()
    old_lines = env['list_file'].read_text(encoding='utf-8')
    real_copy = workdir.shutil.copy2

    def boom(src, dst):
        raise OSError('模拟外接盘复制中断')

    monkeypatch.setattr(workdir.shutil, 'copy2', boom)
    with pytest.raises(RuntimeError, match='当前工作目录未改动'):
        workdir.set_primary(str(target))
    monkeypatch.setattr(workdir.shutil, 'copy2', real_copy)
    assert env['list_file'].read_text(encoding='utf-8') == old_lines
    assert list(target.iterdir()) == []
    assert workdir.status()['pending'] is False
    # 临时复制目录已清掉。
    assert not list(env['tmp'].glob('.kb-workdir-*'))


def test_second_switch_blocked_while_waiting_for_restart(env):
    first = env['tmp'] / '第一处'
    second = env['tmp'] / '第二处'
    first.mkdir()
    second.mkdir()
    workdir.set_primary(str(first))
    with pytest.raises(ValueError, match='先重启'):
        workdir.set_primary(str(second))
    assert env['list_file'].read_text(encoding='utf-8').splitlines()[0] == str(first.resolve())
