from __future__ import annotations

import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEV_ROOT = ROOT.parent / "kb-next-dev"


def test_v0a_scripted_smoke_reruns_in_process(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence"
    kb_root = DEV_ROOT / "pytest-native-core" / uuid.uuid4().hex
    try:
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "tools" / "smoke_native_core.py"),
                "--no-plugin-runtime",
                "--kb-root",
                str(kb_root),
                "--evidence-dir",
                str(evidence),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
    finally:
        shutil.rmtree(kb_root, ignore_errors=True)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((evidence / "report.json").read_text(encoding="utf-8"))
    assert report["passed"] is True
    assert [test["name"] for test in report["tests"]] == [
        "core",
        "context_budget",
        "cancel",
        "concurrency",
    ]
    assert all(test["passed"] for test in report["tests"])
    assert report["metadata"]["localagent_version"] == "0.2.22"
    assert report["metadata"]["upstream_commit"] == "df40f3d9e209f8bd3f2ad08bc26d296103fa6da8"
    guards = report["guards"]
    assert guards["plugin_proxy_init_attempts"] == 0
    assert guards["ws_connection_init_attempts"] == 0
    assert guards["subprocess_attempts"] == 0
    assert guards["blocked_local_service_connects"] == 0
    assert guards["old_data_writes"] == []
