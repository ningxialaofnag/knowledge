from __future__ import annotations

import os


def _fresh(monkeypatch, tmp_path):
    from kb_core import materials as am
    monkeypatch.setenv("WORKLIB_DISABLE", "1")
    monkeypatch.setenv("AGENT_MATERIALS_NO_ARCHIVE", "1")
    monkeypatch.setattr(am, "BASE_DIR", str(tmp_path / "agent_materials"))
    return am


def test_sid_isolation_text_add_and_search(monkeypatch, tmp_path):
    am = _fresh(monkeypatch, tmp_path)
    first = am.add_text("sess_a", "会议记录", "一期储能 2027 年 6 月底并网，投资 1.2 亿元。")
    assert am.summary("sess_a")["count"] == 1
    assert am.summary("sess_b")["count"] == 0
    dup = am.add_text("sess_a", "会议记录", "一期储能 2027 年 6 月底并网，投资 1.2 亿元。")
    assert dup["id"] == first["id"]
    hits = am.search("sess_a", "储能并网")
    assert hits and "储能" in hits[0]["text"]


def test_artifact_reference_does_not_copy_bytes(monkeypatch, tmp_path):
    am = _fresh(monkeypatch, tmp_path)
    rec = am.add_file(
        "sess_art", artifact_id="art-0001", name="上级通知.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        text="关于报送年度进展的通知，请于12月20日前报送。",
    )
    assert rec["artifact_id"] == "art-0001"
    assert rec["mime"].startswith("application/vnd")
    files_dir = os.path.join(am._dir("sess_art"), "files")
    assert os.listdir(files_dir) == []
    ev = am.as_evidence("sess_art", "报送年度进展")
    assert ev and ev[0]["source"].startswith("用户资料/")
    assert ev[0]["n"] == 1


def test_file_bytes_without_artifact_are_rejected(monkeypatch, tmp_path):
    am = _fresh(monkeypatch, tmp_path)
    try:
        am.add_file("sess_file", "说明.txt", "安全评估报告正文".encode("utf-8"))
    except ValueError as e:
        assert "artifact_id" in str(e)
    else:
        raise AssertionError("add_file must require an artifact reference")
