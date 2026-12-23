#!/usr/bin/env python3
"""kb-next 体检：新产品健康 + 旧 worker 心跳；不调用旧主站/API。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# S-467：kb-next 已并入 rag-stack 同仓，旧 worker 根就是 ROOT.parent（可用 KB_LEGACY_ROOT 覆盖）。
LEGACY = Path(os.environ.get("KB_LEGACY_ROOT", str(ROOT.parent)))
BASE = os.environ.get("KB_NEXT_URL", "http://127.0.0.1:8765")
SOCK = Path(os.environ.get("KB_GATEWAY_SOCKET", "/vol2/@appdata/trim.knowledgehub/rag-stack/run/kb.sock"))
APPCENTER_CLI = Path(os.environ.get("KB_APPCENTER_CLI", "/usr/trim/bin/appcenter-cli"))
EXCLUDE = {"web:8765", "api:8766", "索引", "api_server", "app"}
BRIEF = "--brief" in sys.argv
BRIEF_LEVELS = {"WARN", "FAIL", "ALERT"}
rows: list[dict[str, str]] = []


def add(level: str, name: str, detail: str) -> None:
    rows.append({"level": level, "name": name, "detail": detail})


def legacy_rows() -> list[dict[str, str]]:
    try:
        proc = subprocess.run(
            [str(LEGACY / "venv/bin/python"), "doctor.py", "--json"],
            cwd=LEGACY,
            capture_output=True,
            text=True,
            timeout=90,
        )
    except Exception as exc:  # noqa: BLE001
        add("WARN", "旧 worker 体检", f"未执行: {type(exc).__name__}")
        return []
    text = proc.stdout.strip()
    if not text:
        add("WARN", "旧 worker 体检", "无输出")
        return []
    try:
        data = json.loads(text)
    except Exception:
        add("WARN", "旧 worker 体检", "输出不是 JSON")
        return []
    return [row for row in data if isinstance(row, dict) and row.get("name") not in EXCLUDE]


def get_json(url: str) -> tuple[int, dict]:
    import urllib.request

    with urllib.request.urlopen(url, timeout=10) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


try:
    status, health = get_json(f"{BASE}/healthz")
    add("OK" if status == 200 and health.get("code") == 0 else "FAIL", "kb-next 主动健康", f"HTTP {status} code={health.get('code')}")
except Exception as exc:  # noqa: BLE001
    add("FAIL", "kb-next 主动健康", f"连不上: {type(exc).__name__}")

try:
    status, version = get_json(f"{BASE}/api/version")
    add("OK" if status == 200 and version.get("ok") else "FAIL", "kb-next 版本", f"{version.get('version')} {version.get('profile')}")
except Exception as exc:  # noqa: BLE001
    add("FAIL", "kb-next 版本", f"连不上: {type(exc).__name__}")

try:
    status, overview = get_json(f"{BASE}/api/knowledge/overview")
    chunks = int(overview.get("chunks") or 0)
    add("OK" if status == 200 and chunks else "FAIL", "知识索引", f"docs={overview.get('docs')} chunks={chunks}")
except Exception as exc:  # noqa: BLE001
    add("FAIL", "知识索引", f"取不到: {type(exc).__name__}")

add("OK" if SOCK.exists() else "FAIL", "入口 socket", str(SOCK))

if APPCENTER_CLI.exists():
    try:
        proc = subprocess.run(
            ["sudo", "-n", str(APPCENTER_CLI), "status", "trim.knowledgehub"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        lines = [line.strip() for line in (proc.stdout or "").splitlines() if line.strip()]
        state = lines[-1] if lines else ""
        add(
            "OK" if state == "running" else "WARN",
            "飞牛应用入口",
            f"App Center={state or '空'}（桌面图标/另机入口依赖 running）",
        )
    except Exception as exc:  # noqa: BLE001
        add("WARN", "飞牛应用入口", f"未取到 App Center 状态: {type(exc).__name__}")

rows.extend(legacy_rows())

heartbeat = LEGACY / "logs" / ".conv_sync.heartbeat"
if heartbeat.exists():
    age = (time.time() - heartbeat.stat().st_mtime) / 60
    add("OK" if age < 10 else "WARN", "旧 worker 心跳", f"对话同步 {age:.1f} 分钟前")
else:
    add("WARN", "旧 worker 心跳", "未找到 .conv_sync.heartbeat")

for row in rows:
    if not BRIEF or row["level"] in BRIEF_LEVELS:
        print(f"{row['level']:5} {row['name']}  {row['detail']}")
if not BRIEF:
    print(f"结论: {sum(1 for r in rows if r['level'] == 'FAIL')} FAIL / {sum(1 for r in rows if r['level'] == 'WARN')} WARN")
sys.exit(1 if any(r["level"] == "FAIL" for r in rows) else 0)
