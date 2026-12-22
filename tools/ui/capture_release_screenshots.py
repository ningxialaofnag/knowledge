#!/usr/bin/env python3
"""为公开发行重截真实界面（默认 1440×1000，另带关键手机视图）。

前置：知识中枢实例在 --base 上运行。发布用截图请在演示数据实例上跑，
不要直接截生产库里的私人文档。脚本不修改业务数据，只操作页面/页签。

用法：
    KB_WEB_BASE=http://127.0.0.1:18765 ./venv/bin/python tools/ui/capture_release_screenshots.py
    python tools/ui/capture_release_screenshots.py --base http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "docs" / "screenshots"


def chromium_path() -> str:
    candidates = (
        os.environ.get("KB_CHROMIUM"),
        "/usr/bin/chromium",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        os.path.expanduser(
            "~/Library/Caches/ms-playwright/chromium_headless_shell-1208/"
            "chrome-headless-shell-mac-arm64/chrome-headless-shell"
        ),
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
        pg.evaluate(f"window.scrollTo(0,0)")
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


def wait_text(frame, text: str, timeout_ms: int = 20000) -> None:
    frame.wait_for_function(
        "(text) => document.body && document.body.innerText.includes(text)",
        arg=text,
        timeout=timeout_ms,
    )


def capture_desktop(browser, base: str, out: Path) -> None:
    width, height = 1440, 1000
    ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
    pg = ctx.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))

    # 01 overview
    goto(pg, base, "/?page=dash", width, height, 3500)
    pg.wait_for_selector(".view.active h1")
    shot(pg, out, "01-overview.jpg")

    # 14 quick jump
    pg.locator("[onclick='openCmdk()']").first.click()
    pg.wait_for_timeout(600)
    pg.locator("#cmdkInput").fill("文档")
    pg.wait_for_timeout(500)
    shot(pg, out, "14-quickjump.jpg")
    pg.keyboard.press("Escape")

    # 02 semantic search (demo query with hits)
    goto(pg, base, "/?page=search", width, height, 900)
    pg.locator("#q").fill("系统音量")
    pg.locator("#q").press("Enter")
    pg.wait_for_function(
        "() => document.querySelector('.view.active')?.innerText.includes('条结果')",
        timeout=30000,
    )
    pg.wait_for_timeout(500)
    shot(pg, out, "02-search.jpg")

    # 03 documents article tab + the other two tabs
    goto(pg, base, "/?page=docs", width, height, 3200)
    docs = frame_for(pg, "agent-settings?embed=1&page=docs")
    wait_text(docs, "文章管理")
    docs.wait_for_timeout(1000)
    shot(pg, out, "03-docs.jpg")
    docs.locator("#docsTabDirs").click()
    docs.wait_for_timeout(1300)
    shot(pg, out, "15-docs-directories.jpg")
    # 后台启用 WPS 同步后文章列表旁才会出现「WPS文档」入口；演示机未装
    # kdocs-cli 时仍显示入口及真实的「组件未安装」状态，不伪造已连接。
    try:
        docs.wait_for_selector("#docsTabWps", state="visible", timeout=8000)
        docs.locator("#docsTabWps").click()
        docs.wait_for_timeout(1500)
        shot(pg, out, "37-docs-wps.jpg")
    except Exception:
        pass
    docs.locator("#docsTabUpload").click()
    docs.wait_for_timeout(1300)
    shot(pg, out, "16-docs-upload.jpg")

    # 04 Wiki library + detail page
    goto(pg, base, "/?page=wiki", width, height, 1700)
    shot(pg, out, "04-wiki.jpg")
    pg.locator("[onclick=\"openLib('private')\"]").click()
    pg.wait_for_timeout(1800)
    shot(pg, out, "17-wiki-detail.jpg")

    # 05/06/13 + chats: knowledge graph in the current shell
    goto(pg, base, "/?page=nebula", width, height, 3800)
    nf = frame_for(pg, "/nebula/universe/")
    nf.wait_for_selector(".rel-chip", timeout=30000)
    tidy(nf, width, height)
    nf.wait_for_timeout(1500)
    shot(pg, out, "06-universe-graph.jpg")
    nf.locator('.nav-tab[data-nav="overview"]').click()
    pg.wait_for_timeout(2600)
    nt = tidy(nf, width, height)
    nf.wait_for_timeout(900)
    shot(pg, out, "05-graph.jpg")
    nf.locator('.nav-tab[data-nav="library"]').click()
    pg.wait_for_timeout(2600)
    tidy(nf, width, height)
    nf.wait_for_timeout(900)
    shot(pg, out, "13-universe-docs.jpg")
    nf.locator("#nav-chats").click()
    pg.wait_for_timeout(2600)
    tidy(nf, width, height)
    nf.wait_for_timeout(900)
    shot(pg, out, "18-universe-chats.jpg")

    # 07 writing home
    goto(pg, base, "/writing", width, height, 2600)
    shot(pg, out, "07-agent.jpg")

    # conversations + evaluation
    goto(pg, base, "/?page=conv", width, height, 1500)
    shot(pg, out, "19-conversations.jpg")
    goto(pg, base, "/?page=eval", width, height, 2200)
    shot(pg, out, "20-evaluation.jpg")

    # settings: 08 general + key feature sections
    goto(pg, base, "/?page=settings", width, height, 2200)
    shot(pg, out, "08-settings.jpg")

    def setting(sec: str, filename: str, wait_marker: str | None = None, settle_ms: int = 5000) -> None:
        pg.evaluate("sec => setSec(sec,1)", sec)
        pg.wait_for_timeout(settle_ms)
        if wait_marker:
            # select the newest frame for that hash (old frames linger hidden)
            matches = [f for f in pg.frames if f.url.endswith("#" + sec) or f.url.endswith("#" + sec + "?embed=1")]
            if matches:
                try:
                    wait_text(matches[-1], wait_marker, 15000)
                except Exception:
                    pass
        pg.evaluate("() => { document.querySelector('.main')?.scrollTo(0,0); window.scrollTo(0,0); }")
        shot(pg, out, filename)

    setting("wps", "21-settings-wps.jpg", "WPS 云文档同步", 5000)
    setting("agent_channels", "22-settings-channels.jpg", "已载入", 5000)
    setting("agent_flow", "23-settings-workflow.jpg", "写前角色", 5000)
    setting("agent_ext", "24-settings-skills.jpg", "扩展列表", 5000)
    setting("agent_chat", "25-settings-chat.jpg", "已载入", 5000)
    setting("agent_policy", "26-settings-policy.jpg", "已载入", 5000)
    setting("agent_model", "27-settings-model.jpg", "模型 Provider", 5000)
    setting("dirsync", "28-settings-dirsync.jpg", None, 1800)
    setting("collect", "29-settings-collection.jpg", None, 1800)
    setting("task", "30-settings-tasks.jpg", None, 1800)
    setting("graph", "31-settings-graph.jpg", None, 1800)
    setting("about", "32-settings-about.jpg", None, 1800)

    # environment page: wait up to 35s for probe result, then capture whatever is actual
    goto(pg, base, "/env", width, height, 0)
    try:
        pg.wait_for_function(
            "() => !document.body.innerText.includes('检查中…')",
            timeout=35000,
        )
    except Exception:
        pass
    pg.wait_for_timeout(800)
    shot(pg, out, "33-environment.jpg")

    print("desktop page errors:", errors[:5])
    ctx.close()


def capture_mobile(browser, base: str, out: Path) -> None:
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
    pg = ctx.new_page()
    goto(pg, base, "/?page=docs", 390, 844, 3200)
    docs = frame_for(pg, "agent-settings?embed=1&page=docs")
    wait_text(docs, "文章管理")
    docs.wait_for_timeout(800)
    shot(pg, out, "34-mobile-docs.jpg")
    goto(pg, base, "/?page=nebula", 390, 844, 3600)
    nf = frame_for(pg, "/nebula/universe/")
    # 手机把主导航收进手机标签条，桌面 .nav-tab 在 DOM 里但不一定“可见”；
    # 等它挂载即可，不要用 visible 条件把正常手机页面判成超时。
    nf.wait_for_selector(".nav-tab", state="attached", timeout=30000)
    tidy(nf, 390, 844)
    nf.wait_for_timeout(1500)
    shot(pg, out, "35-mobile-nebula.jpg")
    goto(pg, base, "/?page=settings", 390, 844, 2400)
    shot(pg, out, "36-mobile-settings.jpg")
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
