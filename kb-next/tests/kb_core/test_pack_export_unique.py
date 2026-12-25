from __future__ import annotations

import shutil
from pathlib import Path

import kb_core.tools.doc_write as doc_write_module
from kb_core.writing import pack as P


def test_same_title_same_second_exports_do_not_collide(tmp_path, monkeypatch):
    exports = tmp_path / 'exports'
    exports.mkdir()
    calls: list[str] = []

    def fake_doc_write(**kwargs):
        name = str(kwargs['filename'])
        calls.append(name)
        path = exports / name
        path.write_text(f'docx:{name}', encoding='utf-8')
        return str(path)

    monkeypatch.setattr(doc_write_module, 'doc_write', fake_doc_write)
    run1 = tmp_path / 'run1'
    run2 = tmp_path / 'run2'
    run1.mkdir()
    run2.mkdir()
    first = P._docx({}, [{'heading': '', 'paragraphs': ['A']}], '通知', str(run1))
    second = P._docx({}, [{'heading': '', 'paragraphs': ['B']}], '通知', str(run2))
    assert calls[0] != calls[1]
    assert Path(first).read_text(encoding='utf-8') == f'docx:{calls[0]}'
    assert Path(second).read_text(encoding='utf-8') == f'docx:{calls[1]}'

    xls_calls: list[str] = []

    def fake_xlsx_write(sheets, **kwargs):
        name = str(kwargs['filename'])
        xls_calls.append(name)
        path = exports / f'{name}.xlsx'
        path.write_text(f'xlsx:{name}', encoding='utf-8')
        return str(path)

    import kb_core.tools.xlsx_write as xlsx_write_module

    monkeypatch.setattr(xlsx_write_module, 'xlsx_write', fake_xlsx_write)
    first_xlsx = P._xlsx({'rows': []}, str(run1))
    second_xlsx = P._xlsx({'rows': []}, str(run2))
    assert xls_calls[0] != xls_calls[1]
    assert Path(first_xlsx).read_text(encoding='utf-8') == f'xlsx:{xls_calls[0]}'
    assert Path(second_xlsx).read_text(encoding='utf-8') == f'xlsx:{xls_calls[1]}'


def test_into_cleans_temp_on_failed_atomic_publish(tmp_path, monkeypatch):
    source = tmp_path / 'source.docx'
    source.write_text('content', encoding='utf-8')
    out_dir = tmp_path / 'out'
    out_dir.mkdir()

    def fail_copy(*args, **kwargs):
        raise OSError('disk full')

    monkeypatch.setattr(shutil, 'copy2', fail_copy)
    result = P._into(str(source), str(out_dir), '定稿_定稿')
    assert result == str(source)
    assert source.is_file()
    assert not list(out_dir.glob('*.tmp-*'))
