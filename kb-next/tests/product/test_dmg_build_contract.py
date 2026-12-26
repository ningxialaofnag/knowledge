"""S-628：DMG 载荷不能带悬空链接，构建和挂载验收都要过 codesign --strict。"""
from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
BUILD = ROOT / "mac" / "installer" / "build.sh"


def _text() -> str:
    return BUILD.read_text(encoding="utf-8")


def _excludes_block() -> str:
    text = _text()
    start = text.index("EXCLUDES=(")
    return text[start:text.index("\n)", start)]


def test_dmg_payload_excludes_docs_shots_symlink():
    assert '"docs/shots"' in _excludes_block(), "安装包不应复制悬空的 docs/shots 开发符号链接"


def test_dmg_build_rejects_dangling_payload_symlinks():
    text = _text()
    assert "-type l ! -exec test -e {} \\; -print" in text
    assert "悬空符号链接" in text


def test_dmg_build_and_mounted_dmg_require_strict_codesign():
    text = _text()
    signed = text.index('codesign --force --sign -')
    created = text.index('hdiutil create -volname')
    mounted = text.index('hdiutil attach "$DMG"')
    strict = "codesign --verify --strict"
    assert text.count(strict) >= 2, "签名后与本机挂载 DMG 后都要严格验签"
    assert text.index(strict, signed) < created, "打包前必须先严格验签安装器"
    assert text.index(strict, mounted) > mounted, "DMG 挂载后的最终验收必须严格验签"
