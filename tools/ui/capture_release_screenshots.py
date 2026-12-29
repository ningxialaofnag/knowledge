#!/usr/bin/env python3
"""为公开发行重截真实界面（默认 1440×1000，另带关键手机视图）。

前置：知识中枢实例在 --base 上运行。发布用截图请在演示数据实例上跑，
不要直接截生产库里的私人文档。脚本不修改业务数据，只操作页面/页签。

用法：
    KB_WEB_BASE=http://127.0.0.1:18765 ./venv/bin/python tools/ui/capture_release_screenshots.py
    python tools/ui/capture_release_screenshots.py --base http://127.0.0.1:8765

2026-12-25 2.0：用户壳改为单页路由（知识概览/语义检索/文档管理/知识页/
评估优化/设置不再套 iframe），移除快速跳转、独立对话记录、运行环境与旧
目录同步/网络采集页；写作页新增技能选择器。选择器按 2.0 实际 DOM 更新。
"""
from __future__ import annotations

import argparse
import glob
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "docs" / "screenshots"


def chromium_path() -> str:
    pw_shell = next((g for g in glob.glob(os.path.expanduser(
        "~/Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"
    )) if os.path.exists(g)), "")
    candidates = (
        os.environ.get("KB_CHROMIUM"),
        "/usr/bin/chromium",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        pw_shell,
    )
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    raise SystemExit("找不到 Chromium；请设置 KB_CHROMIUM")


def tidy(pg, width: int, height: int) -> None:
    """隐藏截图用滚动条并等待字体就绪；不动页面内容。"""
    pg.add_style_tag(content="::-webkit-scrollbar{width:0!important;height:0!important;display:none!important}html{scrollbar-width:none!important}")
    try:
        pg.evaluate("() => document.fonts && document.fonts.ready")
    except Exception:
        pass
    try:
        pg.evaluate("window.scrollTo(0,0); const c=document.querySelector('#contentArea'); if(c) c.scrollTop=0")
    except Exception:
        pass


def goto(pg, base: str, path: str, width: int, height: int, wait_ms: int = 1200) -> None:
    pg.goto(base + path, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(wait_ms)
    tidy(pg, width, height)


def shot(pg, out: Path, name: str) -> None:
    path = out / name
    pg.screenshot(path=str(path), type="jpeg", quality=88)
    print("shot", name, path.stat().st_size)


def frame_for(pg, fragment: str, timeout_ms: int = 20000):
    deadline = 0
    while deadline < timeout_ms:
        for frame in pg.frames:
            if fragment in frame.url and frame is not pg.main_frame:
                return frame
        pg.wait_for_timeout(200)
        deadline += 200
    raise RuntimeError(f"等待 iframe 失败: {fragment}")


def wait_text(target, text: str, timeout_ms: int = 20000) -> None:
    target.wait_for_function(
        "(text) => document.body && document.body.innerText.includes(text)",
        arg=text,
        timeout=timeout_ms,
    )


def capture_desktop(browser, base: str, out: Path) -> None:
    width, height = 1440, 1000
    ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
    pg = ctx.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    pg.on("console", lambda m: errors.append("console: " + m.text[:160]) if m.type == "error" else None)

    # 01 overview
    goto(pg, base, "/?page=dash", width, height, 3500)
    pg.wait_for_selector("#v-dash.active h1")
    shot(pg, out, "01-overview.jpg")

    # 02 semantic search (demo query with hits)
    goto(pg, base, "/?page=nebula&tab=search", width, height, 1500)
    pg.locator("#searchInput").fill("系统音量")
    pg.locator("#searchBtn").click()
    try:
        pg.wait_for_function(
            "() => { const b=document.body.innerText; return b.includes('条结果') || b.includes('结果'); }",
            timeout=30000,
        )
    except Exception:
        pass
    pg.wait_for_timeout(800)
    tidy(pg, width, height)
    shot(pg, out, "02-search.jpg")

    # 03 documents article tab + the other tabs (2.0 内联页面，不是 iframe)
    goto(pg, base, "/?page=docs", width, height, 3200)
    wait_text(pg, "文章管理")
    pg.wait_for_timeout(900)
    shot(pg, out, "03-docs.jpg")
    pg.locator("#docsTabDirs").click()
    pg.wait_for_timeout(1400)
    shot(pg, out, "15-docs-directories.jpg")
    # 后台启用 WPS 同步后文章列表旁才会出现「WPS文档」入口。演示机未授权时如实跳过。
    if pg.locator("#docsTabWps").is_visible():
        pg.locator("#docsTabWps").click()
        pg.wait_for_timeout(1500)
        shot(pg, out, "37-docs-wps.jpg")
    pg.locator("#docsTabExt").click()
    pg.wait_for_timeout(1400)
    shot(pg, out, "16-docs-external.jpg")

    # 04 Wiki library + detail page
    goto(pg, base, "/?page=wiki", width, height, 1800)
    pg.wait_for_selector(".wiki-item", timeout=30000)
    pg.wait_for_timeout(1500)
    shot(pg, out, "04-wiki.jpg")
    items = pg.locator("#wikiList .wiki-item")
    if items.count() > 1:
        items.nth(1).click()
    else:
        items.first.click()
    pg.wait_for_timeout(1500)
    shot(pg, out, "17-wiki-detail.jpg")

    # 05/06/13 + chats: knowledge graph in the current shell (iframe remains)
    goto(pg, base, "/?page=nebula", width, height, 3800)
    nf = frame_for(pg, "/nebula/universe/")
    nf.wait_for_selector(".nav-tab", state="attached", timeout=30000)
    tidy(nf, width, height)
    nf.wait_for_timeout(1800)
    shot(pg, out, "06-universe-graph.jpg")
    try:
        nf.locator('.nav-tab[data-nav="overview"]').click()
        pg.wait_for_timeout(2400)
        tidy(nf, width, height)
        shot(pg, out, "05-graph.jpg")
    except Exception as exc:
        print("skip 05-graph:", str(exc)[:120])
    try:
        nf.locator('.nav-tab[data-nav="library"]').click()
        pg.wait_for_timeout(2400)
        tidy(nf, width, height)
        shot(pg, out, "13-universe-docs.jpg")
    except Exception as exc:
        print("skip 13-universe-docs:", str(exc)[:120])
    try:
        if nf.locator("#nav-chats").count():
            nf.locator("#nav-chats").click()
            pg.wait_for_timeout(2400)
            tidy(nf, width, height)
            shot(pg, out, "18-universe-chats.jpg")
    except Exception as exc:
        print("skip 18-universe-chats:", str(exc)[:120])

    # 07 writing home + 2.0 skill picker
    goto(pg, base, "/writing", width, height, 3000)
    pg.wait_for_selector("#skillBtn", timeout=30000)
    shot(pg, out, "07-agent.jpg")
    pg.locator("#skillBtn").click()
    pg.wait_for_timeout(700)
    pg.locator('#skList .sk-row[data-mode="manual"]').click()
    pg.wait_for_timeout(1400)
    shot(pg, out, "14-skill-picker.jpg")
    pg.keyboard.press("Escape")

    # 20 evaluation
    goto(pg, base, "/?page=eval", width, height, 3200)
    shot(pg, out, "20-evaluation.jpg")

    # 08 settings + feature sections (2.0 设置页签是内联 div，不是旧 iframe hash)
    goto(pg, base, "/?page=settings", width, height, 2600)
    shot(pg, out, "08-settings.jpg")

    def setting(sec: str, filename: str, wait_marker: str | None = None, settle_ms: int = 3500) -> None:
        pg.locator(f'.set-tabs button[data-set="{sec}"]').click()
        pg.wait_for_timeout(settle_ms)
        if wait_marker:
            try:
                wait_text(pg, wait_marker, 15000)
            except Exception:
                pass
        tidy(pg, width, height)
        pg.wait_for_timeout(400)
        shot(pg, out, filename)

    setting("wps", "21-settings-wps.jpg", "WPS 云文档同步")
    setting("agent_channels", "22-settings-channels.jpg")
    setting("agent_flow", "23-settings-workflow.jpg")
    setting("agent_ext", "24-settings-skills.jpg", "已安装插件", 5000)
    # 2.0：插件与技能页下半段（24 条技能与按链接/按名称获取）
    try:
        pg.locator("#agentSkills").scroll_into_view_if_needed()
        pg.wait_for_timeout(1200)
        shot(pg, out, "38-settings-skills-list.jpg")
    except Exception as exc:
        print("skip 38-settings-skills-list:", str(exc)[:120])
    setting("agent_chat", "25-settings-chat.jpg")
    setting("agent_policy", "26-settings-policy.jpg")
    setting("agent_model", "27-settings-model.jpg")
    setting("classify", "39-settings-classify.jpg", "分类设置")
    setting("dirsync", "28-settings-dirsync.jpg")
    setting("task", "30-settings-tasks.jpg")
    setting("graph", "31-settings-graph.jpg")
    setting("about", "32-settings-about.jpg")

    print("desktop page errors:", errors[:10])
    ctx.close()


def capture_mobile(browser, base: str, out: Path) -> None:
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
    pg = ctx.new_page()
    goto(pg, base, "/?page=docs", 390, 844, 3200)
    wait_text(pg, "文章管理")
    pg.wait_for_timeout(900)
    shot(pg, out, "34-mobile-docs.jpg")
    goto(pg, base, "/?page=nebula", 390, 844, 3600)
    nf = frame_for(pg, "/nebula/universe/")
    nf.wait_for_selector(".nav-tab", state="attached", timeout=30000)
    tidy(nf, 390, 844)
    nf.wait_for_timeout(1500)
    shot(pg, out, "35-mobile-nebula.jpg")
    goto(pg, base, "/?page=settings", 390, 844, 2400)
    shot(pg, out, "36-mobile-settings.jpg")
    goto(pg, base, "/writing", 390, 844, 2600)
    pg.wait_for_timeout(600)
    shot(pg, out, "40-mobile-writing.jpg")
    ctx.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("KB_WEB_BASE", "http://127.0.0.1:8765"))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()
    base = args.base.rstrip("/")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=chromium_path(),
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        capture_desktop(browser, base, out)
        capture_mobile(browser, base, out)
        browser.close()


if __name__ == "__main__":
    main()
