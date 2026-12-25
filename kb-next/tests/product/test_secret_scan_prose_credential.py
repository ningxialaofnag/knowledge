"""S-574：正文式凭据规则 + 个人微信号的 value 级占位豁免。

背景：公开历史 docs/ISSUES.md 的登录证据行把登录串写成 ``FNOS/<值>`` 形式
（正文叙述，不是 password= 赋值），旧规则匹配不到。新规则匹配「一行里同时
有 密码/口令 与反引号里的 账号/值 短串」，并用 value 级豁免：占位词必须出现
在命中片段本身，整行别处或文件路径里的 test 等字样不再豁免它。
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / 'scripts' / 'secret_scan.sh'


def _make_repo(tmp_path: Path, files: dict[str, str], commit: bool = False) -> None:
    (tmp_path / 'scripts').mkdir(parents=True, exist_ok=True)
    shutil.copy2(SCRIPT, tmp_path / 'scripts' / 'secret_scan.sh')
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding='utf-8')
    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    subprocess.run(['git', 'add', '-A'], cwd=tmp_path, check=True)
    if commit:
        subprocess.run(
            ['git', '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-qm', 'x'],
            cwd=tmp_path, check=True)


def _scan(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ['bash', str(tmp_path / 'scripts' / 'secret_scan.sh'), *args],
        cwd=tmp_path, capture_output=True, text=True)


def _prose_line(account: str = 'FNOS', value: str = 'ab12cd') -> str:
    # 反引号用 chr(96) 拼，避免本测试文件自身命中新规则。
    bt = chr(96)
    return f'| 证据 | 输入 {bt}{account}/{value}{bt} → 客户端报 {bt}用户名或密码错误{bt} |\n'


def test_prose_account_slash_value_blocks_worktree(tmp_path):
    _make_repo(tmp_path, {'docs/ISSUES.md': _prose_line()})
    result = _scan(tmp_path)
    assert result.returncode == 1
    assert '正文凭据' in result.stdout
    assert 'docs/ISSUES.md' in result.stdout


def test_prose_account_slash_value_blocks_rev_mode(tmp_path):
    _make_repo(tmp_path, {'docs/ISSUES.md': _prose_line()}, commit=True)
    result = _scan(tmp_path, '--rev', 'HEAD')
    assert result.returncode == 1
    assert '正文凭据' in result.stdout


def test_prose_account_slash_value_blocks_staged(tmp_path):
    _make_repo(tmp_path, {'docs/ISSUES.md': _prose_line()})
    result = _scan(tmp_path, '--staged')
    assert result.returncode == 1
    assert '正文凭据' in result.stdout


def test_prose_placeholder_form_is_exempt(tmp_path):
    bt = chr(96)
    line = f'| 证据 | 输入 {bt}FNOS/<6位值>{bt} → 客户端报 {bt}用户名或密码错误{bt} |\n'
    _make_repo(tmp_path, {'docs/ISSUES.md': line})
    assert _scan(tmp_path).returncode == 0


def test_prose_placeholder_word_inside_match_is_exempt(tmp_path):
    _make_repo(tmp_path, {'docs/ISSUES.md': _prose_line(value='test12345')})
    assert _scan(tmp_path).returncode == 0


def test_prose_without_password_keyword_is_not_matched(tmp_path):
    bt = chr(96)
    line = f'输入 {bt}FNOS/ab12cd{bt} → 跳转桌面\n'
    _make_repo(tmp_path, {'docs/ISSUES.md': line})
    assert _scan(tmp_path).returncode == 0


def _wechat_value() -> str:
    # 运行时拼接，避免本测试文件出现连续的真实微信号而自身被扫描拦截。
    return 'fang' + 'zn' + '600' + '795'


def test_wechat_value_scope_ignores_placeholder_word_elsewhere_on_line(tmp_path):
    line = f'加微信 your_wechat: {_wechat_value()}\n'
    _make_repo(tmp_path, {'docs/交付记录.md': line})
    result = _scan(tmp_path)
    assert result.returncode == 1
    assert '个人微信号' in result.stdout


def test_wechat_still_allowed_in_readme(tmp_path):
    line = f'联系微信：{_wechat_value()}\n'
    _make_repo(tmp_path, {'README.md': line})
    assert _scan(tmp_path).returncode == 0
