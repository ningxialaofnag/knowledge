"""A-28：同名覆盖的旧版本进隐藏历史目录，并且每个目标有保留上限。"""
from __future__ import annotations

import io

from kb_core import config
from kb_core.knowledge import docupload, fileops


def _upload(name: str, body: str, folder: str = ''):
    return docupload.save_upload_stream(
        name, io.BytesIO(body.encode('utf-8')), folder=folder
    )


def test_upload_history_is_hidden_bounded_and_deduplicated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'KB_WORKDOCS_DIR', str(tmp_path))
    target = tmp_path / '报告.txt'
    for i in range(8):
        _upload('报告.txt', f'v{i}')
        assert target.read_text(encoding='utf-8') == f'v{i}'

    # 新版本仍在原位置；旧版本只在隐藏目录里，不污染文档管理列表。
    assert not list(tmp_path.glob('*.old.*'))
    archives = sorted((tmp_path / docupload.UPLOAD_HISTORY_DIR).glob('报告.txt.old.*'))
    assert len(archives) == docupload.MAX_UPLOAD_HISTORY == 5
    assert {p.read_text(encoding='utf-8') for p in archives} == {
        'v2', 'v3', 'v4', 'v5', 'v6'
    }

    # 同样内容重复上传不生成新归档。
    before = sorted(p.name for p in archives)
    result = _upload('报告.txt', 'v7')
    assert result['skipped'] == '内容未变'
    assert sorted(p.name for p in archives) == before


def test_upload_history_keeps_the_same_target_under_subfolders_apart(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'KB_WORKDOCS_DIR', str(tmp_path))
    for folder in ('甲目录', '乙目录'):
        for i in range(8):
            _upload('同名.txt', f'{folder}-{i}', folder=folder)

    root = tmp_path / docupload.UPLOAD_HISTORY_DIR
    for folder in ('甲目录', '乙目录'):
        target = tmp_path / folder / '同名.txt'
        assert target.read_text(encoding='utf-8') == f'{folder}-7'
        archives = sorted((root / folder).glob('同名.txt.old.*'))
        assert len(archives) == docupload.MAX_UPLOAD_HISTORY
        assert {p.read_text(encoding='utf-8') for p in archives} == {
            f'{folder}-2', f'{folder}-3', f'{folder}-4', f'{folder}-5', f'{folder}-6'
        }


def test_legacy_old_archives_are_hidden_from_document_list(tmp_path):
    base = tmp_path / 'legacy'
    base.mkdir()
    (base / 'visible.txt').write_text('visible', encoding='utf-8')
    (base / 'notice.txt.old.20260101000000').write_text('old', encoding='utf-8')
    (base / 'notice.txt.old.20260101000000.12345').write_text('old2', encoding='utf-8')
    (base / 'report.old.docx').write_text('legitimate', encoding='utf-8')

    names = {row['name'] for row in fileops._disk_only('', str(base), set())}
    assert 'visible.txt' in names
    assert 'report.old.docx' in names
    assert 'notice.txt.old.20260101000000' not in names
    assert 'notice.txt.old.20260101000000.12345' not in names
