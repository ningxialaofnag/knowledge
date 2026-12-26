"""S-598：桌面壳没有原生 alert/confirm，用户确认必须走页面内弹窗。"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OLD_MAIN = ROOT / 'templates' / 'main.html'
NEW_MAIN = ROOT / 'kb-next' / 'src' / 'langbot' / 'templates_user' / 'main.html'
WRITING = ROOT / 'kb-next' / 'src' / 'langbot' / 'templates_user' / 'writing.html'
SHELL = ROOT / 'mac' / 'installer' / 'AppShell.swift'

NATIVE_CONFIRM = re.compile(r'(?<![\w.])confirm\s*\(')
NATIVE_ALERT = re.compile(r'(?<![\w.])alert\s*\(')


def test_main_shells_use_in_page_confirm_not_native_confirm():
    for path, minimum in ((OLD_MAIN, 8), (NEW_MAIN, 6)):
        text = path.read_text(encoding='utf-8')
        assert 'function kbConfirm(' in text
        assert text.count('await kbConfirm(') >= minimum
        assert not NATIVE_CONFIRM.search(text), path
        assert not NATIVE_ALERT.search(text), path


def test_workdir_save_awaits_in_page_confirm_in_both_shells():
    for path in (OLD_MAIN, NEW_MAIN):
        text = path.read_text(encoding='utf-8')
        start = text.index('async function wdSave()')
        end = text.index('\n}', start)
        block = text[start:end]
        assert 'await kbConfirm(' in block
        assert 'api(\'/api/workdir/set\'' in block
        assert '正在复制现有文档到新目录' in block


def test_writing_page_uses_notice_not_native_alert():
    text = WRITING.read_text(encoding='utf-8')
    assert 'function kbNotice(' in text
    assert text.count('kbNotice(') >= 6
    assert not NATIVE_ALERT.search(text)


def test_native_shell_implements_javascript_panel_delegates():
    text = SHELL.read_text(encoding='utf-8')
    for signature in (
        'runJavaScriptAlertPanelWithMessage message:',
        'runJavaScriptConfirmPanelWithMessage message:',
        'runJavaScriptTextInputPanelWithPrompt prompt:',
    ):
        assert signature in text
