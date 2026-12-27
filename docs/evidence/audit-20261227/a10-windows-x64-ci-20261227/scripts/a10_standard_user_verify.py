#!/usr/bin/env python3
"""Child process run as the fresh standard Windows account.

Uses the same verification core as the administrator run, but replaces its
working directories so the install is entirely inside the standard user's
writable test area. Credentials and the account are never written here.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import a10_windows_x64_verify as verify

if len(sys.argv) != 3:
    raise SystemExit('usage: a10_standard_user_verify.py <work-dir> <out-dir>')
verify.WORK = Path(sys.argv[1]).resolve()
verify.OUT = Path(sys.argv[2]).resolve()
verify.APP = verify.WORK / 'app'
verify.ROOT = verify.WORK / 'kb-root'
verify.ZIP = verify.WORK / verify.ZIP_NAME
raise SystemExit(verify.main())
