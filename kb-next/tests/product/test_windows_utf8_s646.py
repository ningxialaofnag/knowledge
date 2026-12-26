"""S-646：Windows 非中文代码页下不能用系统默认编码读写项目文本。

项目自己的数据文件、日志、报表与进度 JSON 都按 UTF-8 落盘；Windows 默认
`open()` 走 ANSI 代码页，中文可能在写入时 `UnicodeEncodeError`，或在读回
旧数据时乱码/抛 `UnicodeDecodeError`。这里用静态门禁禁止生产源码新增
未指定 encoding 的文本 `open()`，并用 ASCII 默认编码复核一份稳定性样本。
"""
from __future__ import annotations

import ast
import builtins
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _production_python_files():
    files = set(ROOT.glob("*.py"))
    for rel in ("tools", "scripts", "deploy", "mac"):
        files.update((ROOT / rel).rglob("*.py"))
    for rel in (
        "kb-next/gateway",
        "kb-next/src/kb_core",
        "kb-next/src/langbot",
        "kb-next/sdk/src/langbot_plugin",
    ):
        files.update((ROOT / rel).rglob("*.py"))
    bad_dirs = {"__pycache__", ".build", "node_modules", ".venv", "tests"}
    return sorted(p for p in files if not bad_dirs.intersection(p.parts))


def _missing_encoding(call: ast.Call) -> bool:
    if not (isinstance(call.func, ast.Name) and call.func.id == "open"):
        return False
    mode = "r"
    if len(call.args) >= 2 and isinstance(call.args[1], ast.Constant):
        mode = str(call.args[1].value or "r")
    for kw in call.keywords:
        if (kw.arg == "mode" and isinstance(kw.value, ast.Constant)
                and isinstance(kw.value.value, str)):
            mode = kw.value.value
    if "b" in mode:
        return False
    if any(kw.arg == "encoding" for kw in call.keywords):
        return False
    # open(file, mode, buffering, encoding)
    if len(call.args) >= 4 and not isinstance(call.args[3], ast.Constant):
        return False
    if len(call.args) >= 4 and isinstance(call.args[3], ast.Constant):
        return call.args[3].value is None
    return True


def test_production_text_open_always_declares_utf8():
    offenders = []
    for path in _production_python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _missing_encoding(node):
                offenders.append(
                    f"{path.relative_to(ROOT)}:{node.lineno} {ast.unparse(node)[:100]}")
    assert offenders == [], (
        f"{len(offenders)} 处文本 open() 未指定 encoding；Windows 非中文代码页会失败：\n"
        + "\n".join(offenders[:30]))


def test_stability_samples_read_chinese_under_non_utf8_default(monkeypatch, tmp_path):
    import stability

    sample = {"ts": int(time.time()), "note": "中文样本：知识编译"}
    (tmp_path / "2026-12.jsonl").write_text(
        json.dumps(sample, ensure_ascii=False) + "\n", encoding="utf-8")
    real_open = builtins.open

    def ascii_default_open(file, mode="r", *args, **kwargs):
        if ("b" not in mode and "encoding" not in kwargs and len(args) < 2):
            kwargs["encoding"] = "ascii"
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(stability, "STAB_DIR", str(tmp_path))
    monkeypatch.setattr(builtins, "open", ascii_default_open)
    rows = stability._load(1)

    assert rows and rows[0]["note"] == sample["note"]
