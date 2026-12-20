#!/usr/bin/env python3
"""列出当前 kb-next venv 里的第三方包及其许可元数据（只读）。"""

from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _license_of(dist: metadata.Distribution) -> str:
    meta = dist.metadata
    name = (meta.get("Name") or "").strip()
    if name.lower() == "langbot-plugin":
        return "Apache-2.0 (local SDK; LICENSES/LangBot-Plugin-SDK-Apache-2.0.txt)"
    if name.lower() == "protobuf-py-ext":
        return "Apache-2.0 (same project as protobuf-py; metadata has no license field)"
    expression = (meta.get("License-Expression") or "").strip()
    if expression:
        return expression
    license_value = (meta.get("License") or "").strip()
    if license_value and license_value.upper() != "UNKNOWN" and len(license_value) < 200:
        return " ".join(license_value.split())
    classifiers = [value for value in meta.get_all("Classifier") or [] if value.startswith("License ::")]
    if classifiers:
        return "; ".join(value.split(" :: ")[-1] for value in classifiers)
    license_file = (meta.get("License-File") or "").strip()
    if license_file:
        path = Path(dist._path) / license_file
        try:
            head = path.read_text(encoding="utf-8", errors="replace")[:400].lower()
        except OSError:
            head = ""
        if "mit license" in head or "permission is hereby granted, free of charge" in head:
            return "MIT (from packaged LICENSE file)"
    return "UNKNOWN"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "evidence" / "step-2" / "third-party.json")
    parser.add_argument("--markdown", type=Path, default=None, help="可选：同时生成 Markdown 清单")
    args = parser.parse_args()

    rows = []
    for dist in metadata.distributions():
        name = (dist.metadata.get("Name") or "").strip()
        if not name or name.lower() == "knowledgehub":
            continue
        rows.append(
            {
                "name": name,
                "version": dist.version,
                "license": _license_of(dist),
                "home": (dist.metadata.get("Home-page") or "").strip() or None,
            }
        )
    rows.sort(key=lambda row: row["name"].lower())

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.markdown:
        lines = [
            "# 第三方包许可清单（当前 kb-next venv）",
            "",
            "生成命令：`.venv/bin/python tools/scan_third_party.py --markdown docs/THIRD-PARTY-INVENTORY.md`",
            "",
            "| 包 | 版本 | 许可（元数据） |",
            "|---|---|---|",
        ]
        for row in rows:
            license_value = row["license"].replace("|", "\\|")
            lines.append(f"| {row['name']} | {row['version']} | {license_value} |")
        lines.extend(
            [
                "",
                "> 许可值来自安装包的 METADATA / LICENSE 文件；来源/许可证文本的最终逐项复核在 V11。",
                "",
            ]
        )
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text("\n".join(lines), encoding="utf-8")
    print(f"packages={len(rows)} out={args.out}")
    unknown = [row["name"] for row in rows if row["license"] == "UNKNOWN"]
    print(f"unknown_license={len(unknown)}: {', '.join(unknown) if unknown else '-'}")
    for row in rows:
        print(f"{row['name']}=={row['version']}  {row['license']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
