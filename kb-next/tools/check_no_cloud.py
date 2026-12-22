#!/usr/bin/env python3
"""A-07 白牌扫描：云端/市场已按原生能力恢复，产品首屏仍不得出现上游品牌。

LangBot 原生 Space/Cloud/市场代码与默认地址已随 A-07 恢复，因此不能再把
上游域名当作违规。这里只扫描知识中枢自己的用户壳、模板、静态资源与网关，
确保白牌产品入口没有把上游品牌或云端跳转带到用户面前。
"""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = [
    ROOT / "src" / "langbot" / "templates_user",
    ROOT / "src" / "langbot" / "static_user",
    ROOT / "src" / "langbot" / "pkg" / "product" / "web_user",
    ROOT / "gateway",
]
SUFFIXES = {".py", ".yaml", ".yml", ".json", ".toml", ".md", ".html", ".js", ".css"}
FORBIDDEN = re.compile(
    r"api\.langbot\.cloud|cloud\.langbot\.app|space\.langbot\.app|(?:^|[^a-z0-9-])langbot\.app\b",
    re.I,
)


def scan_files() -> tuple[int, list[str]]:
    count = 0
    problems: list[str] = []
    candidates: list[Path] = []
    for directory in SCAN_DIRS:
        if directory.is_dir():
            candidates.extend(
                p for p in sorted(directory.rglob("*")) if p.is_file() and p.suffix in SUFFIXES
            )
    for path in candidates:
        count += 1
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for match in FORBIDDEN.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            problems.append(f"{path}:{line}: 产品壳出现云端地址 {match.group(0)}")
    return count, problems


async def _root_html() -> str:
    sys.path.insert(0, str(ROOT / "src"))
    from langbot.pkg.product.app import create_app
    from langbot.pkg.product.settings import load_settings

    class _FakeKnowledge:
        ready = True
        workers = 0

        def status(self) -> dict:
            return {"ready": True, "workers": 0}

    import tempfile

    with tempfile.TemporaryDirectory(prefix="kb-next-white-label-") as tmp:
        base = Path(tmp)
        settings = load_settings(
            {
                "KB_PROFILE": "test",
                "KB_ROOT": str(base / "kb-root"),
                "KB_OUTPUT_DIR": str(base / "outputs"),
                "LANGBOT_DATA_ROOT": str(base / "langbot-data"),
            }
        )
        app = create_app(settings, knowledge=_FakeKnowledge())
        client = app.test_client()
        response = await client.get("/")
        return await response.get_data(as_text=True)


def main() -> int:
    count, problems = scan_files()
    try:
        html = asyncio.run(_root_html())
    except Exception as e:  # noqa: BLE001
        print(f"FAIL: 无法渲染产品首屏：{e}")
        return 1
    if "LangBot" in html:
        problems.append("产品首屏 / 仍出现上游品牌 LangBot")
    if problems:
        print("\n".join(problems))
        print(f"FAIL: {len(problems)}")
        return 1
    print(f"OK: 扫描产品壳 {count} 个文件，无云端跳转；首屏无上游品牌")
    return 0


if __name__ == "__main__":
    sys.exit(main())
