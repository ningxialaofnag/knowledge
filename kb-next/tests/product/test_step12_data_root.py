"""第 12B 步：cwd 与 LANGBOT_DATA_ROOT 不同时，数据根隔离的真实 boot 回归。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_boot_uses_data_root_when_cwd_is_not_its_parent() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / 'tools' / 'smoke_step12_data_root.py'), '--json'],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout[-2000:] + '\n' + completed.stderr[-2000:]
    payload = json.loads(completed.stdout[completed.stdout.index('{') :])
    assert payload['pass'] is True
    assert payload['checks']['config_in_data_root'] is True
    assert payload['checks']['db_in_data_root'] is True
    assert payload['checks']['instance_id_in_data_root'] is True
    assert payload['checks']['logs_in_data_root'] is True
