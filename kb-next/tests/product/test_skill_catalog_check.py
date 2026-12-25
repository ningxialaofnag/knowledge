"""T1-4：技能目录只读体检脚本（KB 规范 SK-01～SK-08、SK-11、SK-14）。"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import stat
import sys
from collections import Counter
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL_PATH = REPO_ROOT / "tools" / "skill_catalog_check.py"

_spec = importlib.util.spec_from_file_location("skill_catalog_check_t14", TOOL_PATH)
assert _spec is not None and _spec.loader is not None
checker = importlib.util.module_from_spec(_spec)
sys.modules["skill_catalog_check_t14"] = checker
_spec.loader.exec_module(checker)

DEFAULT_DESCRIPTION = "用于测试技能目录体检的完整说明文字，至少二十个有效字符。"
DEFAULT_BODY = "# 测试技能\n\n这是一段用于体检样例的正文。\n"


def _write_package(
    parent: Path,
    dirname: str = "alpha",
    *,
    fields: dict | None = None,
    remove: tuple[str, ...] = (),
    body: str | None = None,
    files: dict[str, str | bytes] | None = None,
    skill_text: str | None = None,
) -> Path:
    package = parent / dirname
    package.mkdir(parents=True, exist_ok=True)
    if skill_text is None:
        meta = {
            "name": dirname,
            "display_name": f"显示-{dirname}",
            "description": DEFAULT_DESCRIPTION,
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
        frontmatter = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
        text = "---\n" + frontmatter + "---\n" + (DEFAULT_BODY if body is None else body)
        (package / "SKILL.md").write_text(text, encoding="utf-8")
    else:
        (package / "SKILL.md").write_text(skill_text, encoding="utf-8")
    for relative, content in (files or {}).items():
        target = package / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return package


def _codes(report: dict) -> list[str]:
    return [item["code"] for item in report["issues"]]


def _package(report: dict, name: str) -> dict:
    return next(item for item in report["packages"] if item["name"] == name)


def _snapshot(root: Path) -> list[tuple]:
    rows = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        info = path.lstat()
        if stat.S_ISREG(info.st_mode):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            rows.append((relative, info.st_mode, info.st_size, info.st_mtime_ns, digest))
        elif stat.S_ISDIR(info.st_mode):
            rows.append((relative, "dir", info.st_mode))
    return rows


def test_clean_repository_passes_without_issues(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha")
    _write_package(root, "beta")

    report = checker.check_paths([root])

    assert report["status"] == "clean"
    assert report["ok"] is True
    assert report["exit_code"] == 0
    assert report["summary"]["packages"] == 2
    assert report["issues"] == []
    assert checker.main(["--json", str(root)]) == 0


def test_missing_and_multiple_skill_md_are_errors(tmp_path: Path) -> None:
    root = tmp_path / "missing"
    (root / "alpha").mkdir(parents=True)
    (root / "alpha" / "README.md").write_text("not a skill\n", encoding="utf-8")
    report = checker.check_paths([root])
    assert any(item["code"] == "invalid_package" and "缺少 SKILL.md" in item["message"] for item in report["issues"])
    assert report["status"] == "failed"

    root2 = tmp_path / "multiple"
    _write_package(root2, "alpha", files={"references/SKILL.md": "nested copy\n"})
    report2 = checker.check_paths([root2])
    assert any("多个 SKILL.md" in item["message"] for item in report2["issues"])
    assert report2["status"] == "failed"


def test_actual_seed_catalogs_are_read_only_and_report_known_issues() -> None:
    report = checker.check_paths([REPO_ROOT / "builtin" / "skills", REPO_ROOT / "builtin" / "user_skills"])

    assert report["summary"]["packages"] == 24
    assert report["summary"]["errors"] == 0
    assert report["status"] == "needs_confirmation"
    assert report["exit_code"] == 2
    counts = Counter(_codes(report))
    assert counts["license_missing"] == 1
    assert counts["legacy_kind"] == 4
    assert counts["trigger_conflict"] == 0
    assert counts["display_name_conflict"] == 0
    assert [item["package"] for item in report["issues"] if item["code"] == "license_missing"] == ["capital-21c"]
    assert _package(report, "capital-21c")["license_source"] == "none"
    assert all(item["rule"] and item["path"] for item in report["issues"])

    builtin = checker.check_paths([REPO_ROOT / "builtin" / "skills"])
    assert builtin["summary"]["errors"] == 0
    assert builtin["summary"]["confirmations"] == 0
    assert builtin["status"] == "warnings"
    assert builtin["exit_code"] == 0


@pytest.mark.parametrize(
    ("field", "needle"),
    [("name", "name"), ("description", "description")],
)
def test_missing_required_field_is_an_error(tmp_path: Path, field: str, needle: str) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", remove=(field,))

    report = checker.check_paths([root])

    issue = next(item for item in report["issues"] if item["code"] == "invalid_package")
    assert issue["level"] == "error"
    assert issue["rule"] == "SK-02"
    assert issue["field"] == field
    assert needle in issue["message"]
    assert Path(issue["path"]).name == "SKILL.md"
    assert report["status"] == "failed"
    assert report["exit_code"] == 1


def test_missing_kind_is_a_quality_hint_not_an_error(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", remove=("kind",))

    report = checker.check_paths([root])

    issue = next(item for item in report["issues"] if item["code"] == "missing_optional_field")
    assert issue["level"] == "warning"
    assert issue["field"] == "kind"
    assert report["status"] == "warnings"
    assert report["exit_code"] == 0
    assert report["summary"]["errors"] == 0


def test_legacy_nested_kind_is_normalized_with_hint(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(
        root,
        "alpha",
        remove=("kind", "triggers"),
        fields={"metadata": {"kb.kind": "office", "kb.triggers": ["旧格式", "测试"]}},
    )

    report = checker.check_paths([root])

    package = _package(report, "alpha")
    assert package["kind"] == "writing"
    assert package["kind_raw"] == "office"
    assert package["triggers"] == ["旧格式", "测试"]
    codes = _codes(report)
    assert "legacy_kind" in codes
    assert "missing_optional_field" not in codes
    assert report["status"] == "warnings"


def test_display_name_conflict_is_hint_on_each_package(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", fields={"display_name": "重名显示"})
    _write_package(root, "beta", fields={"display_name": "重名显示"})

    report = checker.check_paths([root])

    conflicts = [item for item in report["issues"] if item["code"] == "display_name_conflict"]
    assert len(conflicts) == 2
    assert all(item["level"] == "warning" for item in conflicts)
    assert any("beta" in item["message"] for item in conflicts)
    assert report["status"] == "warnings"
    assert report["exit_code"] == 0


def test_trigger_conflict_is_hint_on_each_package(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", fields={"triggers": ["共同触发"]})
    _write_package(root, "beta", fields={"triggers": ["共同触发"]})

    report = checker.check_paths([root])

    conflicts = [item for item in report["issues"] if item["code"] == "trigger_conflict"]
    assert len(conflicts) == 2
    assert all(item["level"] == "warning" for item in conflicts)
    assert report["status"] == "warnings"
    assert report["exit_code"] == 0


def test_description_short_and_body_over_hint_are_warnings(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", fields={"description": "太短"}, body="字" * 24_001)

    report = checker.check_paths([root])

    codes = _codes(report)
    assert "description_too_short" in codes
    assert "body_over_budget" in codes
    assert all(item["level"] == "warning" for item in report["issues"])
    assert report["status"] == "warnings"
    assert report["exit_code"] == 0


def test_body_over_hard_limit_is_an_error(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", body="字" * 100_001)

    report = checker.check_paths([root])

    issue = next(item for item in report["issues"] if item["code"] == "too_large")
    assert issue["level"] == "error"
    assert issue["field"] == "body"
    assert report["status"] == "failed"
    assert report["exit_code"] == 1


def test_missing_license_is_confirmation_not_silent_pass(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", remove=("license",))

    report = checker.check_paths([root])

    issue = next(item for item in report["issues"] if item["code"] == "license_missing")
    assert issue["level"] == "confirm"
    assert report["status"] == "needs_confirmation"
    assert report["ok"] is False
    assert report["exit_code"] == 2
    assert _package(report, "alpha")["license_source"] == "none"


def test_builtin_missing_license_inherits_project_mit(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", fields={"source": "builtin"}, remove=("license",))

    report = checker.check_paths([root])

    package = _package(report, "alpha")
    assert package["license"] == "MIT"
    assert package["license_source"] == "builtin_project"
    assert report["issues"] == []
    assert report["status"] == "clean"


def test_invalid_license_without_file_is_error_but_file_is_accepted(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", fields={"license": "Not-A-Real-SPDX"})
    report = checker.check_paths([root])
    issue = next(item for item in report["issues"] if item["code"] == "license_invalid")
    assert issue["level"] == "error"
    assert report["status"] == "failed"

    root2 = tmp_path / "skills2"
    _write_package(
        root2,
        "alpha",
        fields={"license": "Not-A-Real-SPDX"},
        files={"LICENSE": "MIT License\n"},
    )
    report2 = checker.check_paths([root2])
    assert report2["issues"] == []
    assert _package(report2, "alpha")["license_source"] == "license_file"
    assert report2["status"] == "clean"


def test_script_and_executable_files_require_confirmation(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    package = _write_package(
        root,
        "alpha",
        files={
            "scripts/run.py": "print('x')\n",
            "run": "#!/bin/sh\necho hi\n",
            "helper.txt": "echo hi\n",
        },
    )
    (package / "helper.txt").chmod(0o755)

    report = checker.check_paths([root])

    issues = [item for item in report["issues"] if item["code"] == "script_requires_confirm"]
    assert len(issues) == 3
    assert all(item["level"] == "confirm" for item in issues)
    assert set(_package(report, "alpha")["script_files"]) == {
        "helper.txt",
        "run",
        "scripts/run.py",
    }
    assert report["status"] == "needs_confirmation"
    assert report["exit_code"] == 2


def test_symlink_and_hardlink_are_rejected(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    package = _write_package(root, "alpha")
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    (package / "link.txt").symlink_to(outside)

    report = checker.check_paths([root])

    issues = [item for item in report["issues"] if item["code"] == "path_escape"]
    assert any(Path(item["path"]).name == "link.txt" for item in issues)
    assert report["status"] == "failed"

    package2 = _write_package(tmp_path / "skills2", "beta")
    try:
        os.link(package2 / "SKILL.md", package2 / "copy.md")
    except OSError:
        pytest.skip("当前文件系统不支持硬链接")
    report2 = checker.check_paths([tmp_path / "skills2"])
    assert any(item["code"] == "path_escape" and "硬链接" in item["message"] for item in report2["issues"])


def test_unknown_binary_and_archive_are_flagged(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", files={"data.dat": b"\x00\x01\x02", "payload.zip": b"PK\x03\x04"})

    report = checker.check_paths([root])

    codes = _codes(report)
    assert "invalid_package" in codes
    assert "unsupported_archive" in codes
    assert report["status"] == "failed"


def test_duplicate_name_is_error(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", fields={"name": "dup"})
    _write_package(root, "beta", fields={"name": "dup"})

    report = checker.check_paths([root])

    issues = [item for item in report["issues"] if item["code"] == "invalid_package" and item.get("field") == "name"]
    assert len(issues) == 2
    assert all(item["level"] == "error" for item in issues)
    assert report["status"] == "failed"


def test_trigger_limits_are_errors(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", fields={"triggers": [f"t{i:02d}" for i in range(65)]})
    _write_package(root, "beta", fields={"triggers": ["超" * 65]})

    report = checker.check_paths([root])

    issues = [
        item for item in report["issues"] if item["code"] == "invalid_package" and item.get("field") == "triggers"
    ]
    assert len(issues) == 2
    assert all(item["level"] == "error" for item in issues)
    assert report["status"] == "failed"


def test_entry_limit_is_error(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    files = {f"files/{index:03d}.txt": "x\n" for index in range(500)}
    _write_package(root, "alpha", files=files)

    report = checker.check_paths([root])

    issue = next(item for item in report["issues"] if item["code"] == "too_many_entries")
    assert issue["level"] == "error"
    assert report["summary"]["errors"] == 1
    assert report["status"] == "failed"
    assert report["exit_code"] == 1


def test_wrapped_package_is_discovered(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write_package(root / "wrapper", "alpha")

    report = checker.check_paths([root])

    assert report["summary"]["packages"] == 1
    assert report["packages"][0]["name"] == "alpha"
    assert Path(report["packages"][0]["path"]).name == "alpha"


def test_checker_does_not_modify_skill_files(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha", files={"references/checklist.md": "- 检查项\n"})
    before = _snapshot(root)

    report = checker.check_paths([root])
    checker.format_text(report)

    assert report["status"] == "clean"
    assert _snapshot(root) == before


def test_cli_exit_codes_and_json_shape(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    clean_root = tmp_path / "clean"
    _write_package(clean_root, "alpha")
    assert checker.main(["--json", str(clean_root)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == checker.SCHEMA
    assert payload["status"] == "clean"
    assert payload["summary"]["packages"] == 1

    confirm_root = tmp_path / "confirm"
    _write_package(confirm_root, "alpha", remove=("license",))
    assert checker.main([str(confirm_root)]) == 2
    assert "需要确认" in capsys.readouterr().out

    error_root = tmp_path / "error"
    _write_package(error_root, "alpha", remove=("description",))
    assert checker.main([str(error_root)]) == 1
    assert "不通过" in capsys.readouterr().out


def test_credentials_in_skill_text_are_errors_and_never_echoed(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    secret = "sk-proj-1234567890abcdefghijklmnop"  # test placeholder
    _write_package(root, "alpha", body=f"# 示例\n\napi_key = \"{secret}\"\n")

    report = checker.check_paths([root])

    issue = next(item for item in report["issues"] if item["code"] == "credential_detected")
    assert issue["level"] == "error"
    assert issue["rule"] == "SK-09"
    assert secret not in issue["message"]
    assert report["status"] == "failed"
    assert report["packages"][0]["credential_files_scanned"] >= 1


def test_declared_tests_are_located_and_missing_tests_warn(tmp_path: Path) -> None:
    with_samples = tmp_path / "with"
    _write_package(
        with_samples,
        "alpha",
        fields={"tests": "tests"},
        files={"tests/case.md": "# 样例\n\n输入与预期。\n"},
    )
    report = checker.check_paths([with_samples])
    package = _package(report, "alpha")
    assert package["sample"]["declared"] is True
    assert package["sample"]["locatable"] is True
    assert package["sample"]["files"] == 1
    assert "sample_missing" not in _codes(report)

    missing = tmp_path / "missing"
    _write_package(missing, "alpha", fields={"tests": "tests"})
    missing_report = checker.check_paths([missing])
    issue = next(item for item in missing_report["issues"] if item["code"] == "sample_missing")
    assert issue["level"] == "warning"
    assert issue["field"] == "tests"
    assert missing_report["status"] == "warnings"
    assert missing_report["exit_code"] == 0


def test_require_samples_flags_external_package_without_tests(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    _write_package(root, "alpha")

    report = checker.check_paths([root], require_samples=True)

    issue = next(item for item in report["issues"] if item["code"] == "sample_missing")
    assert issue["level"] == "warning"
    assert report["status"] == "warnings"
    assert report["exit_code"] == 0
