#!/usr/bin/env python3
"""扫描已导入的 LangBot 源/SDK，生成品牌、云服务与外链清单。

只读，不修改文件。输出 JSON 供 docs/BRAND-EXTERNAL-INVENTORY.md 和
docs/evidence/step-2/upstream-refs.json 使用。第 12 步清退后可用同一命令复核。
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {
    ".css",
    ".html",
    ".ini",
    ".js",
    ".json",
    ".md",
    ".py",
    ".sql",
    ".svg",
    ".toml",
    ".ts",
    ".txt",
    ".yaml",
    ".yml",
}
BRAND_PATTERNS = {
    "LangBot": re.compile(r"LangBot"),
    "langbot": re.compile(r"langbot"),
    "langbot.app": re.compile(r"langbot\.app"),
    "space.langbot.app": re.compile(r"space\.langbot\.app"),
    "api.langbot.cloud": re.compile(r"api\.langbot\.cloud"),
    "github.com/langbot-app": re.compile(r"github\.com/langbot-app"),
    "market/marketplace": re.compile(r"market(?:place)?", re.IGNORECASE),
    "telemetry": re.compile(r"telemetry", re.IGNORECASE),
}
URL_RE = re.compile(r"https?://[^\s\"'<>)\]]+")
SCAN_DIRS = ("src/langbot", "sdk")
SKIP_PARTS = {".git", "__pycache__", ".venv", "node_modules"}


def iter_text_files(root: Path):
    for base in SCAN_DIRS:
        start = root / base
        if not start.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(start):
            dirnames[:] = [d for d in dirnames if d not in SKIP_PARTS]
            for name in filenames:
                path = Path(dirpath) / name
                if path.suffix.lower() not in TEXT_SUFFIXES:
                    continue
                try:
                    if path.stat().st_size > 4 * 1024 * 1024:
                        continue
                except OSError:
                    continue
                yield path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "evidence" / "step-2" / "upstream-refs.json")
    args = parser.parse_args()

    pattern_counts = Counter()
    pattern_files: Counter = Counter()
    pattern_top: dict[str, Counter] = {name: Counter() for name in BRAND_PATTERNS}
    host_counts = Counter()
    host_files: Counter = Counter()
    host_examples: dict[str, str] = {}
    file_count = 0
    total_bytes = 0

    for path in iter_text_files(ROOT):
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        total_bytes += len(raw)
        text = raw.decode("utf-8", "replace")
        rel = path.relative_to(ROOT).as_posix()
        file_count += 1

        for name, regex in BRAND_PATTERNS.items():
            occurrences = len(regex.findall(text))
            if occurrences:
                pattern_counts[name] += occurrences
                pattern_files[name] += 1
                pattern_top[name][rel] += occurrences

        seen_hosts = set()
        for match in URL_RE.finditer(text):
            url = match.group(0).rstrip(".,;:`")
            try:
                host = (urlparse(url).hostname or "").lower()
            except ValueError:
                continue
            if not host:
                continue
            host_counts[host] += 1
            if host not in seen_hosts:
                host_files[host] += 1
                seen_hosts.add(host)
            host_examples.setdefault(host, rel)

    report = {
        "root": str(ROOT),
        "scan_dirs": list(SCAN_DIRS),
        "files_scanned": file_count,
        "bytes_scanned": total_bytes,
        "brand": {
            name: {
                "occurrences": pattern_counts[name],
                "files": pattern_files[name],
                "top_files": [
                    {"path": path, "occurrences": count} for path, count in pattern_top[name].most_common(12)
                ],
            }
            for name in BRAND_PATTERNS
        },
        "external_hosts": [
            {
                "host": host,
                "occurrences": count,
                "files": host_files[host],
                "example": host_examples[host],
            }
            for host, count in host_counts.most_common(60)
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"files={file_count} bytes={total_bytes} out={args.out}")
    for name, item in report["brand"].items():
        print(f"{name}: occurrences={item['occurrences']} files={item['files']}")
    print("top external hosts:")
    for item in report["external_hosts"][:15]:
        print(f"  {item['host']}: occurrences={item['occurrences']} files={item['files']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
