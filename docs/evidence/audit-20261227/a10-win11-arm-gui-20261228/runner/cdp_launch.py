# Test-only launcher: run the shipped windows/kbshell.py unchanged, with
# pywebview's own REMOTE_DEBUGGING_PORT setting so the test harness can read
# the page over CDP. It does not modify product source or user configuration.
import runpy
import sys

import webview

port = int(sys.argv[1])
script = sys.argv[2]
webview.settings['REMOTE_DEBUGGING_PORT'] = port
sys.argv = [script] + sys.argv[3:]
runpy.run_path(script, run_name='__main__')
