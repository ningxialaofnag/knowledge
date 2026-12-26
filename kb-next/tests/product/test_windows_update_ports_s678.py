"""S-678：Windows 更新不能被误套 mac 的 RAG_API_PORT，旧 worker 的冲突 env 要兼容。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from deploy import self_update as su  # noqa: E402


def test_restart_env_ignores_mac_files_when_running_on_windows(tmp_path, monkeypatch):
    base = tmp_path / 'app'
    (base / 'mac').mkdir(parents=True)
    (base / 'mac' / 'kbctl').write_text('#\n', encoding='utf-8')
    (base / 'mac' / 'env.mac.sh').write_text('#\n', encoding='utf-8')
    monkeypatch.setattr(su.os, 'name', 'nt')

    assert su._restart_env(str(base), {'verify_url': 'http://127.0.0.1:8770/api/version'}) is None


def test_kbctl_ignores_legacy_mac_port_override_on_windows(tmp_path, monkeypatch):
    from windows import kbctl

    monkeypatch.setattr(kbctl.os, 'name', 'nt')
    base = tmp_path / 'app'
    base.mkdir()
    env = {
        'KB_HTTP_PORT': '8765', 'KB_LEGACY_PORT': '8770', 'RAG_PORT': '8770',
        'RAG_API_PORT': '8771', 'KB_AGENT_PORT': '8771',
        'KB_STORAGE_ROOT_FILE': str(tmp_path / 'pointer.txt'),
        'KB_KNOWLEDGE_ROOT': str(tmp_path / 'root'),
    }
    (tmp_path / 'root').mkdir()

    _, layout = kbctl.build_env(str(base), env)

    assert layout['ports'] == {'http': 8765, 'legacy': 8770, 'api': 8766, 'agent': 8771}
