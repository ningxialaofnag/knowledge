"""S-665：Windows 首次安装必须真的安装新智能体依赖。

`_agent_env()` 会把 kb-next/src 与 kb-next/sdk/src 放进 PYTHONPATH。旧探针只
问 `find_spec('langbot')`，它只能证明源码路径在，不能证明第三方依赖装好了；
所以全新 venv 会被误判为“依赖齐全”，一键安装直接跳过 requirements-agent.txt。

本测试在真实的全新 venv 上验证：
- 只查 langbot 会假通过（源码可通过 PYTHONPATH 找到）；
- 新的 marker 探针会如实发现缺依赖，并触发 agent 依赖安装。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import setup  # noqa: E402


def _fresh_layout(tmp_path):
    base = tmp_path / "app"
    agent_root = base / "kb-next"
    (agent_root / "src" / "langbot").mkdir(parents=True)
    (agent_root / "src" / "langbot" / "__init__.py").write_text("", encoding="utf-8")
    (agent_root / "sdk" / "src" / "langbot_plugin").mkdir(parents=True)
    (agent_root / "sdk" / "src" / "langbot_plugin" / "__init__.py").write_text(
        "", encoding="utf-8")
    runtime = base / "runtime"
    venv = runtime / "agent-venv"
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(venv)],
        check=True, timeout=60,
    )
    return {
        "base": base,
        "runtime": runtime,
        "agent_root": agent_root,
        "agent_venv": venv,
        "agent_python": setup.venv_python(venv),
        "venv": runtime / "venv",
        "venv_python": Path(sys.executable),
    }


def test_agent_probe_sees_missing_third_party_deps_despite_local_langbot(tmp_path):
    layout = _fresh_layout(tmp_path)
    env = setup._agent_env(layout, {})

    # 旧探针只看 langbot：PYTHONPATH 里有源码，所以全新 venv 也返回空。
    assert setup._module_missing(
        layout["agent_python"], ("langbot",), env) == []

    assert hasattr(setup, "AGENT_BASE_MODULES"), "缺少第三方依赖 marker"
    missing = setup.agent_deps_missing(layout, env)
    assert missing, "全新 venv 没有任何第三方依赖，探针却认为已装好"
    assert "quart" in missing


def test_ensure_deps_installs_agent_requirements_on_fresh_venv(tmp_path, monkeypatch):
    layout = _fresh_layout(tmp_path)
    env = setup._agent_env(layout, {})
    # 测试解释器是否齐备与本次断言无关；只隔离旧站依赖探针。
    monkeypatch.setattr(setup, "BASE_MODULES", ())
    calls = []
    monkeypatch.setattr(
        setup, "_pip_install",
        lambda python, requirements, *a, **k: calls.append((python, requirements)),
    )

    setup.ensure_deps(layout, env)

    agent = layout["agent_python"]
    assert (agent, "deploy/requirements-agent.txt") in calls
