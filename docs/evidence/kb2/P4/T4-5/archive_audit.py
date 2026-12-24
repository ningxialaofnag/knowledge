#!/usr/bin/env python3
"""P4 evidence archive audit (no product code changes).

Checks that T4-1..T4-4 acceptance/evidence exists, summaries agree, failed
attempts are retained, and the P4 stage gate is present with a PASS verdict.
Run from anywhere with the repository Python:
    python3 docs/evidence/kb2/P4/T4-5/archive_audit.py
Writes evidence-audit.txt and evidence-audit.json next to this file.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
P4 = HERE.parent
ROOT = HERE.parents[5]  # docs/evidence/kb2/P4/T4-5 -> repo root

TASKS: dict[str, dict[str, Any]] = {
    "T4-1": {
        "files": [
            "OPENING-CARD.md",
            "ACCEPTANCE.md",
            "commands.txt",
            "matrix.json",
            "verify_matrix.py",
            "tests-focused.txt",
            "check-full.txt",
        ],
        "dirs": [
            "materials",
            "exports",
            "shots",
            "runs/ehs_notice",
            "runs/computer_paper",
            "runs/tech_spec",
        ],
        "success_files": {
            "runs/ehs_notice": ["summary.json", "case.json", "route.json"],
            "runs/computer_paper": ["summary.json", "case.json", "route.json"],
            "runs/tech_spec": ["summary.json", "case.json", "route.json"],
        },
        "attempt_min": 6,
        "summary": "matrix.json",
        "summary_kind": "t41",
        "full_check": "check-full.txt",
    },
    "T4-2": {
        "files": [
            "OPENING-CARD.md",
            "ACCEPTANCE.md",
            "commands.txt",
            "matrix.json",
            "verify_matrix.py",
            "tests-focused.txt",
            "writing-tests.txt",
            "check-full.txt",
        ],
        "dirs": ["runs", "runs/revise", "runs/review", "runs/review_revise", "runs/polish"],
        "success_files": {
            "runs/revise": ["summary.json", "case.json"],
            "runs/review": ["summary.json", "case.json"],
            "runs/review_revise": ["summary.json", "case.json"],
            "runs/polish": ["summary.json", "case.json"],
        },
        "attempt_min": 5,
        "summary": "matrix.json",
        "summary_kind": "t42",
        "full_check": "check-full.txt",
    },
    "T4-3": {
        "files": [
            "OPENING-CARD.md",
            "ACCEPTANCE.md",
            "commands.txt",
            "regression.json",
            "regression_probe.py",
            "regression.txt",
            "ui_probe.py",
            "ui-probe.json",
            "ui-probe.txt",
            "ui-audit.txt",
            "ui-matrix.txt",
            "static-checks.txt",
            "tests-focused.txt",
            "check-full.txt",
        ],
        "dirs": ["shots", "artifacts", "artifacts/templates"],
        "success_files": {},
        "attempt_min": 0,
        "summary": "regression.json",
        "summary_kind": "t43",
        "full_check": "check-full.txt",
        "ui_checks": True,
        "template_count": 8,
    },
    "T4-4": {
        "files": [
            "OPENING-CARD.md",
            "ACCEPTANCE.md",
            "commands.txt",
            "quality.json",
            "quality.md",
            "quality_audit.py",
            "quality-audit.txt",
            "run_write.py",
            "run_revise.py",
            "tests-focused.txt",
            "writing-tests.txt",
            "check-full.txt",
        ],
        "dirs": ["runs/computer_paper", "runs/revise", "production"],
        "success_files": {
            "runs/computer_paper": ["summary.json", "case.json"],
            "runs/revise": ["summary.json", "case.json"],
        },
        "attempt_min": 4,
        "summary": "quality.json",
        "summary_kind": "t44",
        "full_check": "check-full.txt",
    },
}

checks: list[dict[str, Any]] = []
failures: list[str] = []
task_stats: dict[str, dict[str, int]] = {}


def record(ok: bool, scope: str, detail: str) -> None:
    checks.append({"ok": bool(ok), "scope": scope, "detail": detail})
    if not ok:
        failures.append(f"{scope}: {detail}")


def require_file(task: str, rel: str, *, missing_ok: bool = False) -> None:
    path = P4 / task / rel
    record(path.is_file(), f"{task}/{rel}", "exists" if path.is_file() else "missing")


def read_text(task: str, rel: str) -> str:
    return (P4 / task / rel).read_text(encoding="utf-8", errors="replace")


def check_full_exit(task: str, rel: str) -> None:
    path = P4 / task / rel
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    tail = "\n".join(text.splitlines()[-8:])
    ok = "EXIT=0" in tail or "EXIT: 0" in tail
    record(ok, f"{task}/{rel}", "ends with EXIT=0" if ok else "no EXIT=0 in tail")


def load_json(task: str, rel: str) -> Any:
    path = P4 / task / rel
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # pragma: no cover - reported in evidence
        record(False, f"{task}/{rel}", f"invalid JSON: {exc}")
        return None


for task, cfg in TASKS.items():
    for rel in cfg["files"]:
        require_file(task, rel)
    for rel in cfg["dirs"]:
        path = P4 / task / rel
        record(path.is_dir(), f"{task}/{rel}", "directory exists")
    for base, names in cfg["success_files"].items():
        for name in names:
            require_file(task, f"{base}/{name}")
    acceptance = P4 / task / "ACCEPTANCE.md"
    if acceptance.is_file():
        text = acceptance.read_text(encoding="utf-8", errors="replace")
        record("PASS" in text, f"{task}/ACCEPTANCE.md", "contains PASS verdict")
        record("## " in text, f"{task}/ACCEPTANCE.md", "has structured sections")
    attempt_dirs = sorted(p for p in (P4 / task / "runs").glob("attempt-*") if p.is_dir())
    record(
        len(attempt_dirs) >= cfg["attempt_min"],
        f"{task}/runs/attempt-*",
        f"{len(attempt_dirs)} retained (minimum {cfg['attempt_min']})",
    )
    empty_attempts = [p.name for p in attempt_dirs if not any(p.rglob("*"))]
    record(not empty_attempts, f"{task}/runs/attempt-*", "no empty attempt directories")
    total_files = sum(1 for p in (P4 / task).rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    task_stats[task] = {"files": total_files, "attempt_dirs": len(attempt_dirs)}

    data = load_json(task, cfg["summary"])
    if data is not None:
        kind = cfg["summary_kind"]
        if kind == "t41":
            record(data.get("ok") is True, f"{task}/{cfg['summary']}", "ok=true")
        elif kind == "t42":
            record(all(bool(v) for v in data.get("checks", {}).values()), f"{task}/{cfg['summary']}", "all checks true")
            record(data.get("tests", {}).get("all_ok") is True, f"{task}/{cfg['summary']}", "all tests ok")
        elif kind == "t43":
            record(data.get("all") is True, f"{task}/{cfg['summary']}", "all=true")
        elif kind == "t44":
            record(data.get("ok") is True, f"{task}/{cfg['summary']}", "ok=true")
            record(all(bool(v) for v in data.get("checks", {}).values()), f"{task}/{cfg['summary']}", "all checks true")

    check_full_exit(task, cfg["full_check"])

    if cfg.get("ui_checks"):
        for rel, needle in (("ui-audit.txt", "FAIL: 0"), ("ui-matrix.txt", "有问题的页面/视口: 0")):
            text = read_text(task, rel)
            record(needle in text, f"{task}/{rel}", {"ui-audit.txt": "FAIL: 0", "ui-matrix.txt": "有问题的页面/视口: 0"}[rel] + " present")
        templates = sorted((P4 / task / "artifacts" / "templates").glob("*.docx"))
        record(
            len(templates) == cfg["template_count"],
            f"{task}/artifacts/templates",
            f"{len(templates)} docx (expected {cfg['template_count']})",
        )

# T4-5's own evidence and收口检查；check-full.txt is produced by scripts/check.sh.
for rel in (
    "OPENING-CARD.md",
    "ACCEPTANCE.md",
    "commands.txt",
    "ARCHIVE.md",
    "production/state.txt",
):
    require_file("T4-5", rel)
t45_acceptance = P4 / "T4-5" / "ACCEPTANCE.md"
if t45_acceptance.is_file():
    record(
        "PASS" in t45_acceptance.read_text(encoding="utf-8", errors="replace"),
        "T4-5/ACCEPTANCE.md",
        "contains PASS verdict",
    )

t45_check = P4 / "T4-5" / "check-full.txt"
if t45_check.exists():
    check_full_exit("T4-5", "check-full.txt")
else:
    record(False, "T4-5/check-full.txt", "missing")

gate = P4 / "STAGE-GATE.md"
if gate.is_file():
    text = gate.read_text(encoding="utf-8", errors="replace")
    record("PASS" in text, "P4/STAGE-GATE.md", "contains PASS")
    for token in ("T4-1", "T4-2", "T4-3", "T4-4", "T4-5", "S-483"):
        record(token in text, "P4/STAGE-GATE.md", f"mentions {token}")
else:
    record(False, "P4/STAGE-GATE.md", "missing")

all_files = sum(1 for p in P4.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
total_attempts = sum(v["attempt_dirs"] for v in task_stats.values())
ok = not failures

result = {
    "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    "ok": ok,
    "checks_total": len(checks),
    "checks_passed": sum(1 for c in checks if c["ok"]),
    "task_stats": task_stats,
    "p4_files": all_files,
    "attempt_dirs": total_attempts,
    "failures": failures,
    "checks": checks,
}
(HERE / "evidence-audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

lines = [
    "P4 evidence archive audit",
    f"generated_at: {result['generated_at']}",
    "",
]
for c in checks:
    lines.append(f"{'PASS' if c['ok'] else 'FAIL'}  {c['scope']} — {c['detail']}")
lines += [
    "",
    f"tasks: {', '.join(task_stats)}",
    f"p4_files: {all_files}",
    f"attempt_dirs: {total_attempts}",
    f"checks: {result['checks_passed']}/{result['checks_total']} passed",
    f"RESULT: {'PASS' if ok else 'FAIL'}",
]
(HERE / "evidence-audit.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
raise SystemExit(0 if ok else 1)
