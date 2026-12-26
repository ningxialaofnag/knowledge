"""S-614：豆包 2046 二次验证的桌面壳官方网页登录通道契约。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SHELL = ROOT / 'mac' / 'installer' / 'AppShell.swift'
OLD_MAIN = ROOT / 'templates' / 'main.html'


def test_desktop_shell_opens_official_doubao_login_only_in_same_app():
    text = SHELL.read_text(encoding='utf-8')
    assert 'window.__KB_NATIVE_SHELL__=true;' in text
    assert 'u.path == "/doubao-web-login"' in text
    assert 'openDoubaoWebLogin()' in text
    assert 'https://www.doubao.com/chat/' in text
    assert 'getAllCookies' in text
    assert 'isDoubaoDomain($0.domain)' in text
    assert 'sessionid' in text
    assert '/api/conv/sync/doubao/login/import-browser' in text
    assert 'X-KB-Shell' in text
    block = text.split('func openDoubaoWebLogin()', 1)[1]
    block = block.split('func webView(_ webView: WKWebView, didFailProvisionalNavigation', 1)[0]
    assert 'NSWorkspace.shared.open' not in block
    assert '.close()' not in block
    assert 'orderOut(nil)' in block


def test_old_shell_only_offers_web_login_in_desktop_shell():
    text = OLD_MAIN.read_text(encoding='utf-8')
    assert 'window.__KB_NATIVE_SHELL__' in text
    assert '用豆包官方网页登录（可完成安全验证）' in text
    assert '/doubao-web-login' in text
    assert "l.state==='verify_required'" in text
    assert '请在手机抖音 App 按提示完成验证' in text
