"""S-692：kb_release.py 的 --help/未知参数不能触发真实发布。"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def _module():
    spec = importlib.util.spec_from_file_location(
        'kb_release_s692', ROOT / 'scripts' / 'kb_release.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_help_prints_usage_without_publishing(monkeypatch, capsys):
    mod = _module()
    calls = []
    monkeypatch.setattr(mod, 'do_github', lambda *a: calls.append('github'))
    monkeypatch.setattr(mod, 'do_gitee', lambda *a: calls.append('gitee'))
    with pytest.raises(SystemExit) as exc:
        mod.main(['--help'])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert '--site' in out and '--check-docs' in out and '--dry-run' in out
    assert calls == []


@pytest.mark.parametrize('argv', [
    ['--bogus'],
    ['--site'],
    ['--site', 'bogus'],
])
def test_unknown_or_incomplete_options_fail_before_publishing(argv, monkeypatch):
    mod = _module()
    calls = []
    monkeypatch.setattr(mod, 'do_github', lambda *a: calls.append('github'))
    monkeypatch.setattr(mod, 'do_gitee', lambda *a: calls.append('gitee'))
    with pytest.raises(SystemExit) as exc:
        mod.main(argv)
    assert exc.value.code == 2
    assert calls == []
