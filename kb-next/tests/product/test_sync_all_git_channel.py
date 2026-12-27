"""S-712：kb_sync_all.sh 的 GitHub 通道与安全闸门范围回归。

背景：本机到 GitHub 的 HTTPS 持续传输会被掐，定时同步在 `ls-remote` 为空时
又让闸门退化成 `git ls-files` 全树扫描（历史证据里的手机号样式误报拖慢约 15 分钟）。
本测试用本地裸仓 + git/curl shim 跑真实脚本，不触网。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / 'scripts' / 'kb_sync_all.sh'
GIT = shutil.which('git')

pytestmark = pytest.mark.skipif(
    sys.platform == 'win32' or not GIT or shutil.which('bash') is None,
    reason='kb_sync_all.sh 回归测试需要 bash 与 git',
)

GIT_SHIM = r'''#!/bin/bash
sub=""
for a in "$@"; do
  case "$a" in ls-remote|push|fetch|pull) sub="$a"; break ;; esac
done
if [ -n "${FAKE_SYMREF_FAIL:-}" ]; then
  for a in "$@"; do
    if [ "$a" = "--symref" ]; then echo "fatal: fake symref unreachable" >&2; exit 128; fi
  done
fi
args=()
for a in "$@"; do
  case "$a" in
    ssh://git@ssh.github.com*|https://github.com:443/*|https://gitee.com/*)
      if [ -n "$sub" ]; then
        if [ -n "${FAKE_SSH_FAIL:-}" ]; then
          case "$a" in ssh://git@ssh.github.com*) echo "fatal: fake ssh unreachable" >&2; exit 128 ;; esac
        fi
        printf '%s\t%s\n' "$sub" "$a" >> "$FAKE_GIT_LOG"
        a="$FAKE_GIT_REMOTE"
      fi ;;
  esac
  args+=("$a")
done
exec "__REAL_GIT__" "${args[@]}"
'''

CURL_SHIM = '''#!/bin/sh
if [ "${FAKE_CURL_OK:-0}" = 1 ]; then printf 200; else printf 000; fi
'''


def _git(*args: str, cwd=None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        [GIT, *args], cwd=cwd, capture_output=True, text=True, check=check)


def _setup(tmp_path: Path, *, old_evidence: bool = True,
           remote_branch: str | None = 'main', ahead: bool = True):
    bare = tmp_path / 'remote.git'
    repo = tmp_path / 'repo'
    _git('init', '-q', '--bare', str(bare))
    _git('-C', str(bare), 'symbolic-ref', 'HEAD', 'refs/heads/main')
    _git('init', '-q', str(repo))
    _git('-C', str(repo), 'config', 'user.email', 'a@b.c')
    _git('-C', str(repo), 'config', 'user.name', 't')
    _git('-C', str(repo), 'checkout', '-q', '-b', 'sync-055')
    _git('-C', str(repo), 'remote', 'add', 'origin',
         'https://github.com/example/repo.git')
    if old_evidence:
        evidence = repo / 'docs' / 'old' / 'evidence.txt'
        evidence.parent.mkdir(parents=True, exist_ok=True)
        # 这串 sha256 样式里的 11 位数字会被手机号规则命中，历史上正是它拖垮全树扫描；
        # 源码里拆开拼，避免测试文件本身被闸门命中
        evidence.write_text('hash ab' + '138' + '0013' + '8000' + 'cd\n', encoding='utf-8')
    (repo / 'base.txt').write_text('base\n', encoding='utf-8')
    _git('-C', str(repo), 'add', '-A')
    _git('-C', str(repo), 'commit', '-q', '-m', 'base')
    if remote_branch:
        _git('-C', str(repo), 'push', '-q', str(bare),
             f'HEAD:refs/heads/{remote_branch}')
    if ahead:
        (repo / 'new.txt').write_text('safe\n', encoding='utf-8')
        _git('-C', str(repo), 'add', 'new.txt')
        _git('-C', str(repo), 'commit', '-q', '-m', 'change')
    return repo, bare


def _env(tmp_path: Path, repo: Path, bare: Path, extra: dict | None = None) -> dict:
    home = tmp_path / 'home'
    config_dir = home / '.config' / 'knowledgehub'
    config_dir.mkdir(parents=True, exist_ok=True)
    key = config_dir / 'gh_deploy_key'
    key.write_text('fake', encoding='utf-8')
    tmp = tmp_path / 'tmp'
    tmp.mkdir(exist_ok=True)
    shim_dir = tmp_path / 'bin'
    shim_dir.mkdir(exist_ok=True)
    git_shim = shim_dir / 'git'
    git_shim.write_text(GIT_SHIM.replace('__REAL_GIT__', GIT), encoding='utf-8')
    git_shim.chmod(0o755)
    curl_shim = shim_dir / 'curl'
    curl_shim.write_text(CURL_SHIM, encoding='utf-8')
    curl_shim.chmod(0o755)
    conf = tmp_path / 'sync.conf'
    conf.write_text(str(repo) + '\n', encoding='utf-8')
    env = {
        **os.environ,
        'HOME': str(home),
        'TMPDIR': str(tmp),
        'PATH': f'{shim_dir}:{os.environ.get("PATH", "")}',
        'KB_SYNC_CONF': str(conf),
        'KB_SYNC_LOG': str(tmp_path / 'kbsync.log'),
        'KB_GH_KEY': str(key),
        'FAKE_GIT_REMOTE': str(bare),
        'FAKE_GIT_LOG': str(tmp_path / 'git-url.log'),
    }
    if extra:
        env.update(extra)
    return env


def _run(env: dict) -> tuple[subprocess.CompletedProcess, float]:
    started = time.monotonic()
    result = subprocess.run(
        ['bash', str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)
    return result, time.monotonic() - started


def _head(repo_or_bare: Path, ref: str = 'HEAD') -> str:
    return _git('-C', str(repo_or_bare), 'rev-parse', ref).stdout.strip()


def test_github_prefers_ssh_and_gate_only_scans_new_commits(tmp_path):
    repo, bare = _setup(tmp_path)
    env = _env(tmp_path, repo, bare)

    result, _ = _run(env)
    out = result.stdout + result.stderr

    assert result.returncode == 0, out
    assert '✓ github 分支已推' in out
    assert _head(bare, 'refs/heads/main') == _head(repo)
    urls = Path(env['FAKE_GIT_LOG']).read_text(encoding='utf-8')
    assert 'ssh://git@ssh.github.com:443/example/repo.git' in urls
    assert '用 SSH over 443' in Path(env['KB_SYNC_LOG']).read_text(encoding='utf-8')


def test_unreachable_remote_refs_skip_instead_of_full_tree_scan(tmp_path):
    repo, bare = _setup(tmp_path)
    before = _head(bare, 'refs/heads/main')
    env = _env(tmp_path, repo, bare, {'FAKE_SYMREF_FAIL': '1'})

    result, elapsed = _run(env)
    out = result.stdout + result.stderr

    assert result.returncode == 1
    assert '读不到远端引用' in out
    assert '安全闸门拦下' not in out
    assert '[闸门]' not in out
    assert elapsed < 15
    assert _head(bare, 'refs/heads/main') == before


def test_target_branch_missing_skips_without_full_tree_scan(tmp_path):
    repo, bare = _setup(tmp_path, remote_branch='other')
    other_before = _head(bare, 'refs/heads/other')
    env = _env(tmp_path, repo, bare)

    result, _ = _run(env)
    out = result.stdout + result.stderr

    assert result.returncode == 1
    assert '远端没有分支 main' in out
    assert '安全闸门拦下' not in out
    assert '[闸门]' not in out
    assert _git('-C', str(bare), 'rev-parse', '--verify', '-q',
                'refs/heads/main', check=False).returncode != 0
    assert _head(bare, 'refs/heads/other') == other_before


def test_empty_remote_first_push_still_pushes(tmp_path):
    repo, bare = _setup(tmp_path, old_evidence=False, remote_branch=None)
    env = _env(tmp_path, repo, bare)

    result, _ = _run(env)
    out = result.stdout + result.stderr

    assert result.returncode == 0, out
    assert '✓ github 分支已推' in out
    assert _head(bare, 'refs/heads/main') == _head(repo)


def test_https_pin_fallback_when_ssh_ls_remote_fails(tmp_path):
    repo, bare = _setup(tmp_path)
    env = _env(tmp_path, repo, bare,
               {'FAKE_SSH_FAIL': '1', 'FAKE_CURL_OK': '1'})

    result, _ = _run(env)
    out = result.stdout + result.stderr

    assert result.returncode == 0, out
    assert '✓ github 分支已推' in out
    urls = Path(env['FAKE_GIT_LOG']).read_text(encoding='utf-8')
    assert 'https://github.com:443/example/repo.git' in urls
    assert 'ssh://git@ssh.github.com' not in urls
    assert '用 IP ' in Path(env['KB_SYNC_LOG']).read_text(encoding='utf-8')


def test_new_secret_in_diff_still_blocked(tmp_path):
    repo, bare = _setup(tmp_path)
    before = _head(bare, 'refs/heads/main')
    # 运行时拼出敏感样式，源码里不留连续字面量，免得测试文件自己被闸门拦
    leak = 'pass' + 'word = "' + 'qwerty' + '12345' + '"\n'
    (repo / 'leak.txt').write_text(leak, encoding='utf-8')
    _git('-C', str(repo), 'add', 'leak.txt')
    _git('-C', str(repo), 'commit', '-q', '-m', 'leak')
    env = _env(tmp_path, repo, bare)

    result, _ = _run(env)
    out = result.stdout + result.stderr
    log = Path(env['KB_SYNC_LOG']).read_text(encoding='utf-8')

    assert result.returncode == 1
    assert '安全闸门拦下' in out
    assert 'leak.txt' in log
    assert 'evidence.txt' not in log
    assert _head(bare, 'refs/heads/main') == before


def test_temporary_branch_is_skipped_and_remote_main_untouched(tmp_path):
    """S-715：定时同步切在临时分支时，绝不能把临时提交推到远端 main。"""
    repo, bare = _setup(tmp_path, old_evidence=False)
    before = _head(bare, 'refs/heads/main')
    _git('-C', str(repo), 'checkout', '-q', '-b', 'temp-verify-branch')
    (repo / 'temp.txt').write_text('temp\n', encoding='utf-8')
    _git('-C', str(repo), 'add', 'temp.txt')
    _git('-C', str(repo), 'commit', '-q', '-m', 'temporary verification')
    env = _env(tmp_path, repo, bare)

    result, _ = _run(env)
    out = result.stdout + result.stderr
    log = Path(env['KB_SYNC_LOG']).read_text(encoding='utf-8')

    assert result.returncode == 0, out
    assert '不是发布主线' in out
    assert 'temp-verify-branch' in out
    assert '→ github 推' not in out
    assert _head(bare, 'refs/heads/main') == before
    assert '未推任何远端' in log
    assert not Path(env['FAKE_GIT_LOG']).exists()


def test_publish_branch_allowlist_can_be_configured(tmp_path):
    """发布主线名单可由 KB_SYNC_PUBLISH_BRANCHES 覆盖（例如仓库自定的发布分支名）。"""
    repo, bare = _setup(tmp_path, old_evidence=False)
    _git('-C', str(repo), 'checkout', '-q', '-b', 'release-line')
    (repo / 'release.txt').write_text('release\n', encoding='utf-8')
    _git('-C', str(repo), 'add', 'release.txt')
    _git('-C', str(repo), 'commit', '-q', '-m', 'release change')
    env = _env(tmp_path, repo, bare, {'KB_SYNC_PUBLISH_BRANCHES': 'release-line'})

    result, _ = _run(env)
    out = result.stdout + result.stderr

    assert result.returncode == 0, out
    assert '✓ github 分支已推' in out
    assert _head(bare, 'refs/heads/main') == _head(repo)
