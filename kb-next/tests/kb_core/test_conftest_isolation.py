"""A-24：外部只要预置了 KB_TEST_ROOT，conftest 也必须派生出全部 KB_* 数据根。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"

POISON = (
    "KB_ROOT",
    "KB_DATA_DIR",
    "KB_SOURCES_DIR",
    "KB_WORKDOCS_DIR",
    "KB_INBOX_DIR",
    "KB_LOG_DIR",
    "KB_CONV_DIR",
    "KB_KPAGE_DIR",
    "KB_DB_DIR",
    "KB_VAULT_DIR",
    "KB_AGENT_HOME",
    "KB_MATERIALS_DIR",
    "KB_OUTPUT_DIR",
    "KB_OUTPUT_DIR_FILE",
)


def test_conftest_always_derives_roots_from_test_root(tmp_path):
    root = tmp_path / "kb-test-root"
    env = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "LANG", "LC_ALL", "PYTHONIOENCODING")
        if key in os.environ
    }
    env["KB_TEST_ROOT"] = str(root)
    env.update({name: f"/nonexistent-poison/{name}" for name in POISON})
    env["RAG_AGENT_IM_INBOX"] = "/nonexistent-poison/im-inbox"
    env["RAG_AGENT_ATTACH_DIR"] = "/nonexistent-poison/attachments"

    child = r'''
import json, runpy, sys
runpy.run_path(sys.argv[1], run_name="kb_conftest_probe")
from kb_core import config
names = [
    "KB_ROOT", "KB_DATA_ROOT", "KB_SOURCES_ROOT", "KB_WORKDOCS_DIR",
    "KB_INBOX_DIR", "KB_LOG_DIR", "KB_CONV_DIR", "KB_KPAGE_DIR", "KB_DB_DIR",
    "KB_VAULT_DIR", "KB_AGENT_HOME", "KB_MATERIALS_DIR", "KB_OUTPUT_ROOT",
    "KB_OUTPUT_DIR_FILE", "AGENT_IM_INBOX", "AGENT_ATTACH_DIR",
]
print(json.dumps({n: getattr(config, n) for n in names}, ensure_ascii=False))
'''
    r = subprocess.run([sys.executable, "-c", child, str(CONFTEST)], env=env,
                       capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stderr[-1500:]
    out = json.loads(r.stdout.strip().splitlines()[-1])

    expected = {
        "KB_ROOT": root,
        "KB_DATA_ROOT": root / "data",
        "KB_SOURCES_ROOT": root / "sources",
        "KB_WORKDOCS_DIR": root / "sources" / "workdocs",
        "KB_INBOX_DIR": root / "inbox",
        "KB_LOG_DIR": root / "logs",
        "KB_CONV_DIR": root / "data" / "conversations",
        "KB_KPAGE_DIR": root / "data" / "knowledge_pages",
        "KB_DB_DIR": root / "data" / "lancedb",
        "KB_VAULT_DIR": root / "data" / "wiki",
        "KB_AGENT_HOME": root / "data" / "agent",
        "KB_MATERIALS_DIR": root / "data" / "agent_materials",
        "KB_OUTPUT_ROOT": root / "outputs",
        "KB_OUTPUT_DIR_FILE": root / "data" / "config" / "output_dir.txt",
        "AGENT_IM_INBOX": "",
        "AGENT_ATTACH_DIR": "",
    }
    for name, want in expected.items():
        got = out[name]
        assert got == str(want), f"{name}: expected {want}, got {got}"

    assert all(not str(value).startswith("/nonexistent-poison")
               for value in out.values())
