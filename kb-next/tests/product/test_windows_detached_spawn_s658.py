"""S-658：Windows 上没有 setsid，不能给 Popen 传 start_new_session=True。

后台任务（知识页/重处理/刷新/目录同步/官方自升级）原来都直接传
start_new_session=True；CPython 的 Windows Popen 会抛 ValueError，
任务在启动前就失败。统一改用平台适配的 detached_process_kwargs()。
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
KB_SRC = ROOT / "kb-next" / "src"
for entry in (str(ROOT), str(KB_SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)


def test_detached_kwargs_use_start_new_session_on_posix(monkeypatch):
    import rag_utils as ru

    monkeypatch.setattr(ru, "_IS_WINDOWS", False)
    assert ru.detached_process_kwargs() == {"start_new_session": True}


def test_detached_kwargs_use_creationflags_on_windows(monkeypatch):
    import rag_utils as ru

    from kb_core import rag_utils as core_ru

    for module in (ru, core_ru):
        monkeypatch.setattr(module, "_IS_WINDOWS", True)
        assert module.detached_process_kwargs() == {
            "creationflags": 0x08000000 | 0x00000200
        }


def test_update_engine_launches_windows_worker_without_start_new_session(
    tmp_path, monkeypatch
):
    import rag_utils as ru
    import update_engine as ue

    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "self_update.py").write_text("", encoding="utf-8")
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    monkeypatch.setattr(ru, "_IS_WINDOWS", True)
    monkeypatch.setattr(ue, "_knowledge_log_dir", lambda base: str(tmp_path / "logs"))
    captured = {}

    def fake_popen(*args, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(pid=4321)

    monkeypatch.setattr(ue.subprocess, "Popen", fake_popen)
    pid, how = ue._launch_detached(str(tmp_path), "job.json")
    assert pid == 4321 and how == "setsid"
    assert "start_new_session" not in captured
    assert captured["creationflags"] == 0x08000000 | 0x00000200


def test_background_task_call_sites_use_cross_platform_spawn():
    expected = {
        "app.py": 6,
        "update_engine.py": 1,
        "kb-next/src/kb_core/knowledge/dirsync.py": 1,
    }
    for rel, count in expected.items():
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert text.count("**ru.detached_process_kwargs()") == count
