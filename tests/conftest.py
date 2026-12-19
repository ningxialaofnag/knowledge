from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCALAGENT = ROOT / "src" / "langbot" / "pkg" / "agent" / "native" / "localagent"

for path in (ROOT / "src", LOCALAGENT):
    value = str(path)
    if value not in sys.path:
        sys.path.insert(0, value)

# 任何 pytest 进程都不得读写生产知识数据。kb_core 在 import 时计算路径，
# 所以必须在测试模块导入前就把临时根固定下来。
if not os.environ.get("KB_TEST_ROOT"):
    _root = tempfile.mkdtemp(prefix="kb-next-test-")
    os.environ["KB_TEST_ROOT"] = _root
    os.environ["KB_ROOT"] = _root
    os.environ["KB_DATA_DIR"] = str(Path(_root) / "data")
    os.environ["KB_SOURCES_DIR"] = str(Path(_root) / "sources")
    os.environ["KB_OUTPUT_DIR"] = str(Path(_root) / "outputs")
    os.environ["KB_AGENT_HOME"] = str(Path(_root) / "data" / "agent")
    for _p in (Path(_root) / "data", Path(_root) / "sources" / "workdocs",
               Path(_root) / "outputs", Path(_root) / "data" / "agent"):
        _p.mkdir(parents=True, exist_ok=True)
