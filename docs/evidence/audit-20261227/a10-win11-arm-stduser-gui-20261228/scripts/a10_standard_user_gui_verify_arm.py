#!/usr/bin/env python3
"""Child process run as the fresh standard Windows account (Windows 11 ARM64 client).

Fresh install of the public 2.0.72 release plus the WebView2 desktop-shell
verification, entirely inside the standard user's writable test area.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import a10_windows_11_arm_gui as gui

if len(sys.argv) != 3:
    raise SystemExit('usage: a10_standard_user_gui_verify_arm.py <work-dir> <out-dir>')
gui.WORK = Path(sys.argv[1]).resolve()
gui.OUT = Path(sys.argv[2]).resolve()
raise SystemExit(gui.main())
