"""S-700：可上传的 md/markdown/txt/csv/html 也必须进入快速/夜间编译。

Windows 2.0.64 实测：上传的 s699-设备巡检制度.txt 在文档清单是 pending，
点击「编译文档」日志却是「待处理=0」；fast_compile.EXTS 与
night_worker.collect_docs 的扩展名列表都漏了这些文本格式（compile_one 却早就
有 md/txt 分支）。修法：收集器加回文本格式，并用 UTF-8 直接读/去 HTML 标签。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _write_fixture(tmp_path):
    content = "设备巡检制度：设备管理员每周五 16:00 前完成全量巡检，异常 2 小时内报修。" * 3
    names = ["巡检.txt", "巡检.md", "巡检.markdown", "巡检.csv", "巡检.html"]
    for name in names:
        path = tmp_path / name
        if name.endswith(".html"):
            path.write_text(
                "<html><head><style>.x{color:red}</style><script>alert('no')</script></head>"
                "<body><h1>设备巡检制度</h1><p>" + content + "</p></body></html>",
                encoding="utf-8",
            )
        else:
            path.write_text(content, encoding="utf-8")
    (tmp_path / "empty.txt").write_text("", encoding="utf-8")
    (tmp_path / "ignore.zip").write_bytes(b"not-a-document")
    return content, names


def test_fast_compile_collects_and_reads_text_formats_without_markitdown(
        tmp_path, monkeypatch):
    import fast_compile as fc

    content, names = _write_fixture(tmp_path)
    files = [tmp_path / name for name in names]
    monkeypatch.setattr(fc.docroots, "walk", lambda: [(str(p), p.name) for p in files])
    got = fc.candidates({"compiled": [], "failed_attempts": {}})
    assert {Path(p).name for p in got} == set(names)

    for name in ("巡检.txt", "巡检.md", "巡检.markdown", "巡检.csv"):
        assert fc.read_text(str(tmp_path / name)) == content
    html_text = fc.read_text(str(tmp_path / "巡检.html"))
    assert "设备巡检制度" in html_text and "异常 2 小时内报修" in html_text
    assert "<script" not in html_text and "alert('no')" not in html_text
    assert "color:red" not in html_text
    # 候选器仍应跳过 0 字节文本与不在允许类型中的文件
    assert all(not p.endswith("empty.txt") and not p.endswith("ignore.zip") for p in got)


def test_night_worker_collects_the_same_text_formats(tmp_path, monkeypatch):
    import night_worker as nw

    _content, names = _write_fixture(tmp_path)
    monkeypatch.setattr(nw.config, "WORKDOCS_DIR", str(tmp_path))
    monkeypatch.setattr(nw, "_unlisted", lambda: set())
    got = {Path(p).name for p in nw.collect_docs(0)}
    assert set(names) <= got
    assert "empty.txt" not in got and "ignore.zip" not in got
