"""S-567：secret_scan 的内网 IP 规则占位豁免看行内容，不看文件路径。

背景：旧规则把 `PLACEHOLDER_RE` 套在「路径:行号:内容」整行上，于是文件路径里
只要有 test 字样，测试文件里的真实内网地址也会被当成占位值放过。内网 IP 规则
改为 content 模式后，路径里的 test 不再豁免；行内容里写明占位标记的仍豁免。
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / 'scripts' / 'secret_scan.sh'

# 拆分书写，避免本测试文件自身被内网 IP 规则命中。
PRIVATE = '.'.join(['192', '168', '77', '66'])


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


def test_ip_rule_not_exempted_by_test_path(tmp_path):
    line = "webhook_prefix = 'http://" + PRIVATE + ":8765'\n"
    _make_repo(tmp_path, {'kb-next/tests/product/test_webhook_prefix.py': line})
    result = _scan(tmp_path)
    assert result.returncode == 1
    assert '内网 IP' in result.stdout


def test_ip_rule_not_exempted_by_test_path_in_rev_mode(tmp_path):
    line = "webhook_prefix = 'http://" + PRIVATE + ":8765'\n"
    _make_repo(tmp_path, {'kb-next/tests/product/test_webhook_prefix.py': line}, commit=True)
    result = _scan(tmp_path, '--rev', 'HEAD')
    assert result.returncode == 1
    assert '内网 IP' in result.stdout


def test_ip_placeholder_marker_in_content_is_exempt(tmp_path):
    line = "# test placeholder: http://" + PRIVATE + ":8765\n"
    _make_repo(tmp_path, {'kb-next/tests/product/test_webhook_prefix.py': line})
    assert _scan(tmp_path).returncode == 0


def test_other_rules_keep_line_level_exemption(tmp_path):
    # 非内网 IP 规则维持原样：路径含 test 时，测试文件里的假密码仍按占位放行。
    line = "password = 'not-a-real-secret-value'\n"
    _make_repo(tmp_path, {'kb-next/tests/product/test_password_fixture.py': line})
    assert _scan(tmp_path).returncode == 0
