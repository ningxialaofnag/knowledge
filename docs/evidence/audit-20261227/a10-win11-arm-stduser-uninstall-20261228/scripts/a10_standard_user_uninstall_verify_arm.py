#!/usr/bin/env python3
"""Child process run as the fresh standard Windows account (Windows 11 ARM64 client).

Fresh install of the public 2.0.72 release followed by the shipped uninstaller
(--yes --remove-program), entirely inside the standard user's writable test
area. Asserts the program directory is removed and the knowledge root plus its
pointer survive.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import a10_windows_11_arm_uninstall as uninstall

if len(sys.argv) != 3:
    raise SystemExit('usage: a10_standard_user_uninstall_verify_arm.py <work-dir> <out-dir>')
uninstall.WORK = Path(sys.argv[1]).resolve()
uninstall.OUT = Path(sys.argv[2]).resolve()
raise SystemExit(uninstall.main())
