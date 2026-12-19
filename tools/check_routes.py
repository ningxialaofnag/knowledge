#!/usr/bin/env python3
"""V2 路由检查：产品面不得挂禁用入口，LangBot 自带 RAG 入口必须已删除。"""
from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

FORBIDDEN_PREFIXES = ("/api/v1", "/mcp", "/admin")
FORBIDDEN_EXACT = ("/api/v1/knowledge", "/api/v1/knowledge/engines", "/home/knowledge")
RETIRED_PATHS = (
    SRC / "langbot" / "pkg" / "rag",
    SRC / "langbot" / "pkg" / "vector",
    SRC / "langbot" / "pkg" / "api" / "http" / "controller" / "groups" / "knowledge",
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
    rules = [str(rule.rule) for rule in app.url_map.iter_rules()]
    client = app.test_client()
    statuses = {}
    retired_paths = (
        "/api/v1/knowledge",
        "/api/v1/knowledge/engines",
        "/api/v1/models",
        "/mcp",
        "/admin",
        "/admin/",
        "/home/knowledge",
    )
    for path in retired_paths:
        response = await client.get(path)
        statuses[path] = response.status_code
    return rules, statuses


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
    for rule in rules:
        if any(rule == prefix or rule.startswith(prefix + "/") for prefix in FORBIDDEN_PREFIXES):
            problems.append(f"产品面挂了禁用路由：{rule}")
        if rule in FORBIDDEN_EXACT:
            problems.append(f"产品面挂了禁用路由：{rule}")
    for path, status in statuses.items():
        if status != 404:
            problems.append(f"禁用路径 {path} 返回 {status}，应为 404")
    if problems:
        print("\n".join(problems))
        print(f"FAIL: {len(problems)}")
        return 1
    print(f"OK: 产品路由 {len(rules)} 条，无 /api/v1、/mcp、/admin 与知识库入口；禁用路径均 404")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
