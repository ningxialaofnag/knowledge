"""S-689：Windows /env 无 AVX 时应显示 OCR 具体原因，不再把已安装的 paddle 报成缺包。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import env_web  # noqa: E402


class _R:
    def __init__(self, stdout=''):
        self.returncode = 0
        self.stdout = stdout
        self.stderr = ''


def _fake_probe(monkeypatch, missing=()):
    monkeypatch.setattr(env_web, 'platform_key', lambda: 'windows')
    monkeypatch.setattr(env_web, '_native_python', lambda: sys.executable)
    monkeypatch.setattr(env_web.sys, 'prefix', '/fake-venv')
    monkeypatch.setattr(env_web.sys, 'base_prefix', '/fake-system')
    monkeypatch.setattr(env_web, 'NATIVE_MODS', ['flask'])

    def run(cmd, **kw):
        if '-V' in cmd:
            return _R('Python 3.12.10\n')
        return _R(json.dumps({'missing': list(missing), 'detail': []}) + '\n')

    monkeypatch.setattr(env_web.subprocess, 'run', run)


def test_no_avx_reports_ocr_reason_without_claiming_paddle_is_missing(monkeypatch):
    _fake_probe(monkeypatch)
    monkeypatch.setattr(env_web, '_paddle_runtime_problem',
                        lambda: '当前 Windows 环境的处理器（ARM64）不提供 AVX')
    st = env_web._native_check()
    assert st['deps']['ok'] is True
    assert 'paddle' not in st['deps']['missing']
    assert st['deps']['total'] == 1  # NATIVE_MODS 里没有把 paddle 算进依赖缺失
    assert st['ocr']['ok'] is False
    assert 'AVX' in st['ocr']['problem']
    assert st['ready'] is False


def test_import_failure_still_reports_ocr_unavailable(monkeypatch):
    _fake_probe(monkeypatch, missing=['paddle'])
    monkeypatch.setattr(env_web, '_paddle_runtime_problem', lambda: '')
    st = env_web._native_check()
    assert 'paddle' in st['deps']['missing']
    assert st['ocr']['ok'] is False
    assert 'paddle' in st['ocr']['problem']


def test_env_page_has_ocr_card_and_reason(monkeypatch):
    src = (ROOT / 'templates' / 'env.html').read_text(encoding='utf-8')
    assert 'id="ocrCard"' in src
    assert 'PaddleOCR 无法加载' in src
    assert 'setDotById(\'vOcr\'' in src
