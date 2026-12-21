"""隔离环境旧站页面巡检：首页、概览、文档管理、Wiki、知识图谱、对话记录。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("KB_CLEAN_BASE", "http://127.0.0.1:19765")
OUT = Path(
    os.environ.get(
        "KB_PAGES_OUT",
        "/tmp/kb-release-clean/pages.json",
    )
)
PAGES = [
    ("dash", "知识概览"),
    ("docs", "文档管理"),
    ("wiki", "Wiki知识"),
    ("nebula", "知识图谱"),
    ("conv", "对话记录"),
]


def main() -> int:
    with sync_playwright() as playback:
        browser = playback.chromium.launch(
            executable_path="/usr/bin/chromium",
            args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        errors: list[str] = []
        http_errors: list[str] = []
        page.on(
            "console",
            lambda message: errors.append(f"console.{message.type}: {message.text[:300]}")
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda exc: errors.append("pageerror: " + str(exc)[:300]))
        page.on(
            "response",
            lambda response: http_errors.append(f"{response.status} {response.url[:240]}")
            if response.status >= 400
            else None,
        )

        page.goto(BASE + "/", wait_until="domcontentloaded")
        page.wait_for_function("typeof window.go === 'function'", timeout=30000)
        page.wait_for_timeout(1800)
        root = {
            "url": page.url,
            "title": page.title(),
            "heading": " ".join(page.locator("#pageTitle").inner_text().split()),
            "body_text": " ".join(page.locator("body").inner_text().split())[:400],
            "console_page_errors": list(errors),
            "http_errors": list(http_errors),
        }
        errors.clear()
        http_errors.clear()

        rows = []
        for page_id, label in PAGES:
            page.evaluate(
                """id => {
                    const nav = document.querySelector('.nav-item[data-page="' + id + '"]');
                    go(id, nav);
                }""",
                page_id,
            )
            page.wait_for_timeout(2200)
            current = page.evaluate("typeof CURRENT_PAGE === 'string' ? CURRENT_PAGE : ''")
            row = {
                "page": page_id,
                "label": label,
                "current_page": current,
                "heading": " ".join(page.locator("#pageTitle").inner_text().split()),
                "body_text": " ".join(page.locator("body").inner_text().split())[:500],
                "console_page_errors": list(errors),
                "http_errors": list(http_errors),
            }
            rows.append(row)
            errors.clear()
            http_errors.clear()

        result = {
            "base": BASE,
            "root": root,
            "pages": rows,
            "ok": bool(root["body_text"])
            and not root["console_page_errors"]
            and not root["http_errors"]
            and all(
                row["current_page"] == row["page"]
                and row["label"] in row["heading"]
                and not row["console_page_errors"]
                and not row["http_errors"]
                for row in rows
            ),
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        browser.close()
        return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
