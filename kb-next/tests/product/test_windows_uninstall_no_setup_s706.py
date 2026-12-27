"""S-706：卸载器取安装路径时不能导入安装器，避免 paddle_boot 在程序目录造 data/。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TOP_LEVEL = ('config.py', 'storage_root.py', 'rag_utils.py', 'paddle_boot.py')
MARKERS = ('windows/setup.py', 'windows/kbctl.py', 'config.py', 'kb-next/main.py')


def _isolated_app(tmp_path: Path) -> Path:
    base = tmp_path / 'app'
    (base / 'windows').mkdir(parents=True)
    for name in TOP_LEVEL:
        shutil.copy2(ROOT / name, base / name)
    for path in (ROOT / 'windows').glob('*.py'):
        shutil.copy2(path, base / 'windows' / path.name)
    for rel in MARKERS:
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_text('# marker\n', encoding='utf-8')
    return base


def test_uninstall_plan_and_setup_import_do_not_create_program_data(tmp_path: Path) -> None:
    base = _isolated_app(tmp_path)
    root = tmp_path / 'kb-root'
    root.mkdir()
    code = (
        "import json, os, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from windows import uninstall\n"
        "plan = uninstall.build_plan(sys.argv[1], os.environ, root=sys.argv[2], "
        "layout=None, remove_program=True)\n"
        "from windows import setup\n"
        "print(json.dumps({'problem': plan['program_problem'], 'targets': plan['targets'], "
        "'setup_loaded': 'windows.setup' in sys.modules, "
        "'paddle_loaded': 'paddle_boot' in sys.modules, "
        "'has_data': os.path.exists(os.path.join(sys.argv[1], 'data')), "
        "'has_models': os.path.exists(os.path.join(sys.argv[1], 'models'))}))\n"
    )
    env = os.environ.copy()
    env.pop('RAG_DATA_DIR', None)
    env.pop('KB_DATA_DIR', None)
    env['KB_SKIP_PADDLE_BOOT_CACHE'] = ''
    proc = subprocess.run(
        [sys.executable, '-c', code, str(base), str(root)],
        cwd=str(base), env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr[-400:]
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out['problem'] == ''
    assert out['targets'] == [str(base)]
    assert out['setup_loaded'] is True
    assert out['paddle_loaded'] is True
    assert out['has_data'] is False
    assert out['has_models'] is False
