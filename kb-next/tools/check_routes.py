#!/usr/bin/env python3
"""A-07/A-40 路由检查。

范围（明确边界）：
  * 枚举 **最小产品壳 app**（create_app，不启动 Plugin Runtime/完整 boot）的路由；
  * 断言它不挂 /api/v1、/mcp 与已清退的 RAG 入口；
  * 对照 docs/ROUTE-MAP.md，已挂载的产品壳路由不得仍被标成「暂缓/删除」，
    且审计点名的 /api/fs/*、/api/dirsync* 必须标「保留」。
完整 boot 额外挂载的 /mcp、/api/v1、/admin、/llms.txt 不在本脚本枚举范围，
由 tools/smoke_a07_mcp.py 与 tools/smoke_a07_backend.py 用真实启动验证。
"""
from __future__ import annotations

import asyncio
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

FORBIDDEN_PREFIXES = ("/api/v1", "/mcp")
FORBIDDEN_EXACT = ("/home/knowledge",)
RETIRED_PATHS = (
    SRC / "langbot" / "pkg" / "rag",
    SRC / "langbot" / "pkg" / "vector",
    SRC / "langbot" / "pkg" / "api" / "http" / "service" / "knowledge.py",
)


class _FakeKnowledge:
    ready = True
    workers = 0

    def status(self) -> dict:
        return {"ready": True, "workers": 0}


async def _product_routes(tmp: Path) -> tuple[list[str], dict[str, int]]:
    sys.path.insert(0, str(SRC))
    from langbot.pkg.product.app import create_app
    from langbot.pkg.product.settings import load_settings

    settings = load_settings(
        {
            "KB_PROFILE": "test",
            "KB_ROOT": str(tmp / "kb-root"),
            "KB_OUTPUT_DIR": str(tmp / "outputs"),
            "LANGBOT_DATA_ROOT": str(tmp / "langbot-data"),
        }
    )
    app = create_app(settings, knowledge=_FakeKnowledge())
    rules = {
        str(rule.rule): sorted(rule.methods - {"HEAD", "OPTIONS"})
        for rule in app.url_map.iter_rules()
    }
    client = app.test_client()
    statuses = {}
    retired_paths = (
        "/api/v1/knowledge",
        "/api/v1/knowledge/engines",
        "/api/v1/models",
        "/mcp",
        "/home/knowledge",
    )
    for path in retired_paths:
        response = await client.get(path)
        statuses[path] = response.status_code
    return rules, statuses


def _route_map() -> dict[tuple[str, str], str]:
    """读 docs/ROUTE-MAP.md 的「旧路径 + 方法 → 处置」。"""
    text = (ROOT / "docs" / "ROUTE-MAP.md").read_text(encoding="utf-8")
    rows: dict[tuple[str, str], str] = {}
    for line in text.splitlines():
        if not line.startswith("|") or line.startswith("|---"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 8 or not cells[0].isdigit():
            continue
        path = cells[2].strip("`")
        method = cells[3]
        disposition = cells[5].strip("*")
        rows[(method, path)] = disposition
    return rows


def main() -> int:
    problems: list[str] = []
    for path in RETIRED_PATHS:
        if path.exists():
            problems.append(f"未清退的 LangBot RAG 入口仍存在：{path}")
    with tempfile.TemporaryDirectory(prefix="kb-next-route-check-") as tmp:
        try:
            rules, statuses = asyncio.run(_product_routes(Path(tmp)))
        except Exception as exc:  # noqa: BLE001 - 检查器必须报告启动失败
            print(f"FAIL: 无法枚举产品路由：{type(exc).__name__}: {exc}")
            return 1
    for rule, methods in rules.items():
        if any(rule == prefix or rule.startswith(prefix + "/") for prefix in FORBIDDEN_PREFIXES):
            problems.append(f"产品面挂了禁用路由：{rule}")
        if rule in FORBIDDEN_EXACT:
            problems.append(f"产品面挂了禁用路由：{rule}")
    mapped = _route_map()
    if len(mapped) != 197:
        problems.append(f"ROUTE-MAP.md 应有 197 条旧路由去向，实际 {len(mapped)}")
    for (method, path), disposition in mapped.items():
        mounted = path in rules and method in rules[path]
        if mounted and disposition in ("暂缓", "删除"):
            problems.append(f"ROUTE-MAP 标「{disposition}」但产品壳已挂载：{method} {path}")
    for key in (("GET", "/api/fs/list"), ("GET", "/api/fs/tree"), ("POST", "/api/fs/upload"),
                ("GET", "/api/dirsync"), ("POST", "/api/dirsync/scan"),
                ("POST", "/mcp")):
        if mapped.get(key) != "保留":
            problems.append(f"ROUTE-MAP 应把 {key[0]} {key[1]} 标为保留，实际 {mapped.get(key)}")
    for path, status in statuses.items():
        if status != 404:
            problems.append(f"最小产品壳路径 {path} 返回 {status}，应为 404")
    if problems:
        print("\n".join(problems))
        print(f"FAIL: {len(problems)}")
        return 1
    print(
        f"OK: 最小产品壳路由 {len(rules)} 条，未挂控制面 /api/v1 与 /mcp；"
        f"ROUTE-MAP {len(mapped)} 条已挂载项无「暂缓/删除」漂移；"
        "完整 boot 的 /mcp、/api/v1、/admin、/llms.txt 由 "
        "tools/smoke_a07_mcp.py / smoke_a07_backend.py 验证"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
