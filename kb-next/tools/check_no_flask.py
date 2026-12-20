#!/usr/bin/env python3
"""V2 知识内核边界扫描：kb_core 不得依赖 HTTP 框架 / LangBot / 旧模型管理器，
也不得把知识库自身当 HTTP/MCP 服务调用。"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB_CORE = ROOT / "src" / "kb_core"

FORBIDDEN_IMPORTS = {
    "flask", "flask_cors", "quart", "langbot", "langbot_plugin",
    "model_manager", "config_manager", "llm_client",
}
SELF_CALL = re.compile(r"127\.0\.0\.1:(?:8765|8766)|localhost:(?:8765|8766)|/mcp")


def scan_imports(path: Path) -> list[str]:
    out = []
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError as e:
        return [f"{path}: 语法错误 {e}"]
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for name in names:
            top = name.split(".")[0]
            if top in FORBIDDEN_IMPORTS:
                out.append(f"{path}:{getattr(node, 'lineno', '?')}: 禁止导入 {name}")
    return out


def scan_text(path: Path) -> list[str]:
    out = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if SELF_CALL.search(line):
            out.append(f"{path}:{i}: 禁止自调用 {line.strip()[:120]}")
    return out


def main() -> int:
    files = sorted(KB_CORE.rglob("*.py"))
    problems: list[str] = []
    for path in files:
        problems.extend(scan_imports(path))
        problems.extend(scan_text(path))
    if problems:
        print("\n".join(problems))
        print(f"FAIL: {len(problems)}")
        return 1
    print(f"OK: {len(files)} 个 kb_core 文件，无 Flask/Quart/LangBot/旧模型管理器/自调用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
