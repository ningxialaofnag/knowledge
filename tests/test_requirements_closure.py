#!/usr/bin/env python3
"""tests/test_requirements_closure.py — 安装清单必须覆盖运行时 import 的包。

2026-12-15 审计发现：deploy/requirements-server.txt 缺 Office/PDF/qrcode 依赖，
新机器会「装成功」但 Word/Excel/PPT/PDF 入库/预览/导出/配对全部失败。
本测试把这条口径固定下来：关键模块必须同时出现在服务端清单、macOS 清单、
env_web 探针、mac/install.sh 探针里，并且当前环境能 import。

跑法：./venv/bin/python tests/test_requirements_closure.py
"""
import importlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from env_web import NATIVE_MODS  # noqa: E402

# import 模块名 -> pip 包名
CRITICAL = {
    'docx': 'python-docx',
    'openpyxl': 'openpyxl',
    'pptx': 'python-pptx',
    'mammoth': 'mammoth',
    'fitz': 'pymupdf',
    'qrcode': 'qrcode',
    'olefile': 'olefile',
    'xlrd': 'xlrd',
    'markdown': 'markdown',
    'pdfplumber': 'pdfplumber',
    'pypdf': 'pypdf',
    'reportlab': 'reportlab',
    'PIL': 'pillow',
    'psutil': 'psutil',
    'scipy': 'scipy',
}

AGENT_CRITICAL = {
    'bs4': 'beautifulsoup4',
    'nacl': 'pynacl',
    'lark_oapi': 'lark-oapi',
    'dingtalk_stream': 'dingtalk-stream',
    'discord': 'discord-py',
    'nio': 'matrix-nio',
    'linebot': 'line-bot-sdk',
    'Crypto': 'pycryptodome',
    'telegram': 'python-telegram-bot',
    'slack_sdk': 'slack-sdk',
}


def req_names(path):
    text = open(path, encoding='utf-8').read()
    out = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or line.startswith('-'):
            continue
        out.add(re.split(r'[=<>!~ ;\[]', line)[0].lower())
    return out


def main():
    checks = []
    server = req_names(os.path.join(ROOT, 'deploy', 'requirements-server.txt'))
    mac = req_names(os.path.join(ROOT, 'deploy', 'requirements-mac.txt'))
    agent = req_names(os.path.join(ROOT, 'deploy', 'requirements-agent.txt'))
    mac_sh = open(os.path.join(ROOT, 'mac', 'install.sh'), encoding='utf-8').read()
    fail = 0
    for mod, pkg in CRITICAL.items():
        checks.append((f'server 清单含 {pkg}', pkg in server))
        checks.append((f'mac 清单含 {pkg}', pkg in mac))
        checks.append((f'env_web 探针含 {mod}', mod in NATIVE_MODS))
        checks.append((f'mac/install.sh 探针含 {mod}', f'"{mod}"' in mac_sh))
        try:
            importlib.import_module(mod)
            ok = True
        except Exception as e:  # noqa: BLE001
            ok = False
            print('  ! import %s: %s: %s' % (mod, type(e).__name__, e))
        checks.append((f'当前环境可 import {mod}', ok))
    for mod, pkg in AGENT_CRITICAL.items():
        checks.append((f'agent 清单含 {pkg}', pkg in agent))
        checks.append((f'mac/install.sh 智能体探针含 {mod}', f'"{mod}"' in mac_sh))
    for name, ok in checks:
        print(('  ✓ ' if ok else '  ✗ ') + name)
        if not ok:
            fail += 1
    print('\n%s：%d 通过 / %d 失败' % ('ALL PASS' if not fail else 'FAIL', len(checks) - fail, fail))
    return 0 if not fail else 1


if __name__ == '__main__':
    sys.exit(main())
