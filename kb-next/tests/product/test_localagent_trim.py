"""A-38：旧 LocalAgent 源码副本已移除，只保留内置 Runner 需要的 manifest。

产品运行时走 ``langbot.pkg.agent.native`` 的移植实现；``localagent/`` 只剩
``manifest.yaml`` 与 ``components/runner/default.yaml`` 两个文件。
测试 conftest 也不再把这个目录注入 sys.path，避免误导入旧 ``pkg/rag.py``。
"""
from __future__ import annotations

import sys
from pathlib import Path

from langbot.pkg.agent.native.descriptor import (
    _LOCAL_AGENT_MANIFEST,
    build_builtin_local_agent_descriptor,
)

ROOT = Path(__file__).resolve().parents[2]
LOCALAGENT = ROOT / 'src' / 'langbot' / 'pkg' / 'agent' / 'native' / 'localagent'


def test_only_manifests_remain():
    files = sorted(
        p.relative_to(LOCALAGENT).as_posix()
        for p in LOCALAGENT.rglob('*') if p.is_file()
    )
    assert files == ['components/runner/default.yaml', 'manifest.yaml'], files
    assert not (LOCALAGENT / 'pkg' / 'rag.py').exists()
    assert not (LOCALAGENT / 'main.py').exists()


def test_conftest_does_not_inject_localagent_syspath():
    conftest = (ROOT / 'tests' / 'conftest.py').read_text(encoding='utf-8')
    assert 'LOCALAGENT' not in conftest
    assert str(LOCALAGENT) not in sys.path


def test_builtin_descriptor_still_loads_kept_manifest():
    assert _LOCAL_AGENT_MANIFEST.is_file()
    descriptor = build_builtin_local_agent_descriptor()
    assert descriptor.runner_name == 'default'
    assert descriptor.source == 'builtin'
