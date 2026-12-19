from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCALAGENT = ROOT / "src" / "langbot" / "pkg" / "agent" / "native" / "localagent"

for path in (ROOT / "src", LOCALAGENT):
    value = str(path)
    if value not in sys.path:
        sys.path.insert(0, value)

