#!/usr/bin/env python3
"""T1-4 缺陷注入反例生成器（只生成临时夹具并调用只读体检脚本）。"""

from __future__ import annotations

import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[5]
KB_NEXT = ROOT / "kb-next"
sys.path.insert(0, str(KB_NEXT / "tools"))

import skill_catalog_check as checker  # noqa: E402

DESCRIPTION = "用于测试技能目录体检的完整说明文字，至少二十个有效字符。"
BODY = "# 测试技能\n\n这是一段用于体检样例的正文。\n"


def write_package(
    parent: Path,
    dirname: str,
    *,
    fields: dict | None = None,
    remove: tuple[str, ...] = (),
    body: str | None = None,
    files: dict[str, str | bytes] | None = None,
) -> Path:
    package = parent / dirname
    package.mkdir(parents=True, exist_ok=True)
    meta = {
        "name": dirname,
        "display_name": f"显示-{dirname}",
        "description": DESCRIPTION,
        "kind": "writing",
        "summary": "测试摘要",
        "triggers": [f"{dirname}-触发"],
        "source": "external",
        "license": "MIT",
        "version": "1.0.0",
    }
    if fields:
        meta.update(fields)
    for key in remove:
        meta.pop(key, None)
    text = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False) + "---\n"
    text += BODY if body is None else body
    (package / "SKILL.md").write_text(text, encoding="utf-8")
    for relative, content in (files or {}).items():
        target = package / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return package


def main() -> None:
    base = Path(tempfile.mkdtemp(prefix="t1-4-defects-"))
    reports = {}

    clean = base / "clean"
    write_package(clean, "alpha")
    reports["clean"] = checker.check_paths([clean])

    warnings = base / "warnings"
    write_package(warnings, "missing-kind", remove=("kind",))
    write_package(warnings, "legacy-kind", fields={"kind": "office"})
    write_package(warnings, "short-desc", fields={"description": "太短"})
    write_package(warnings, "over-budget", body="字" * 24_001)
    write_package(
        warnings,
        "conflict-a",
        fields={"display_name": "重名显示", "triggers": ["共同触发"]},
    )
    write_package(
        warnings,
        "conflict-b",
        fields={"display_name": "重名显示", "triggers": ["共同触发"]},
    )
    reports["warnings"] = checker.check_paths([warnings])

    confirm = base / "confirm"
    write_package(confirm, "no-license", remove=("license",))
    write_package(confirm, "has-script", files={"scripts/run.py": "print('x')\n"})
    reports["confirm"] = checker.check_paths([confirm])

    errors = base / "errors"
    write_package(errors, "missing-description", remove=("description",))
    write_package(errors, "bad-license", fields={"license": "Not-A-Real-SPDX"})
    write_package(errors, "archive", files={"payload.zip": b"PK\x03\x04"})
    write_package(errors, "binary", files={"data.dat": b"\x00\x01"})
    missing_skill = errors / "missing-skill"
    missing_skill.mkdir(parents=True)
    (missing_skill / "README.md").write_text("not a skill\n", encoding="utf-8")
    outside = base / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    symlink_pkg = write_package(errors, "symlink")
    (symlink_pkg / "link.txt").symlink_to(outside)
    reports["errors"] = checker.check_paths([errors])

    assert reports["clean"]["status"] == "clean"
    assert reports["clean"]["exit_code"] == 0

    warning_counts = Counter(item["code"] for item in reports["warnings"]["issues"])
    assert reports["warnings"]["status"] == "warnings"
    assert reports["warnings"]["exit_code"] == 0
    assert reports["warnings"]["summary"]["errors"] == 0
    assert warning_counts["missing_optional_field"] == 1
    assert warning_counts["legacy_kind"] == 1
    assert warning_counts["description_too_short"] == 1
    assert warning_counts["body_over_budget"] == 1
    assert warning_counts["display_name_conflict"] == 2
    assert warning_counts["trigger_conflict"] == 2

    confirm_codes = {item["code"] for item in reports["confirm"]["issues"]}
    assert reports["confirm"]["status"] == "needs_confirmation"
    assert reports["confirm"]["exit_code"] == 2
    assert reports["confirm"]["summary"]["errors"] == 0
    assert confirm_codes == {"license_missing", "script_requires_confirm"}

    error_codes = {item["code"] for item in reports["errors"]["issues"]}
    assert reports["errors"]["status"] == "failed"
    assert reports["errors"]["exit_code"] == 1
    assert {
        "invalid_package",
        "license_invalid",
        "unsupported_archive",
        "path_escape",
    } <= error_codes

    output = {
        "schema": checker.SCHEMA,
        "fixture_root": str(base),
        "scenarios": {
            name: {
                "status": report["status"],
                "exit_code": report["exit_code"],
                "summary": report["summary"],
                "issues": [
                    {
                        "level": issue["level"],
                        "code": issue["code"],
                        "rule": issue["rule"],
                        "package": issue.get("package"),
                        "path": issue["path"],
                        "message": issue["message"],
                    }
                    for issue in report["issues"]
                ],
            }
            for name, report in reports.items()
        },
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
