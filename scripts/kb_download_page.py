#!/usr/bin/env python3
"""kb_download_page.py — 由发行版自动生成 docs/下载.md 里的下载表。

为什么要有它：这张表手工维护必然过期（0.0.57、0.0.59 已经各栽过一次：代码发到新版，
README 的表还指着旧包）。所以表里的东西全部从 Gitee / GitHub 发行版 API 现取现写：

  最新版 ← 版本号最大的那个 release

  发行版只保留当前主线版本，旧版安装包在发版时清理，所以这里不再列历史版本。

两个站点各取一份：Gitee 当主下载（国内快），GitHub 当镜像。任何一边缺包就留空，不猜。
生成的段落夹在 <!-- AUTO:BEGIN --> / <!-- AUTO:END --> 之间，手写的说明文字在标记之外。

用法：
    python3 scripts/kb_download_page.py            # 重新生成（改完就提交）
    python3 scripts/kb_download_page.py --check    # 只检查：页面是否落后于发行版
    python3 scripts/kb_download_page.py --print    # 只打印生成结果，不写文件
"""
import json
import os
import re
import subprocess
import sys

# 仓库根跟随脚本位置（scripts/ 的上一级）：隔离副本/克隆里校验与上传的都是本副本
REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
PAGE = os.path.join(REPO, "docs", "下载.md")
CFG = os.path.join(REPO, "config.py")
CRED = os.path.expanduser("~/.config/knowledgehub")
GT_SLUG = os.environ.get("KB_GT_SLUG", "pcmsc/knowledge")
GH_SLUG = os.environ.get("KB_GH_SLUG", "ningxialaofnag/knowledge")
GT_WEB = f"https://gitee.com/{GT_SLUG}"
GH_WEB = f"https://github.com/{GH_SLUG}"

BEGIN = "<!-- AUTO:BEGIN 由 scripts/kb_download_page.py 生成，别手改 -->"
END = "<!-- AUTO:END -->"


def version():
    src = open(CFG, encoding="utf-8").read()
    m = re.search(r"VERSION = _env\('KB_VERSION', '([0-9.]+)'\)", src)
    return m.group(1)


def curl_json(url, token=None):
    cmd = ["curl", "-s", "--max-time", "40", "-H", "Accept: application/json"]
    if token:  # 只给 api.github.com 用；Gitee 的令牌走 query 参数
        cmd += ["-H", f"Authorization: Bearer {token}"]
    cmd.append(url)
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        print(f"[warn] 取不到 {url.split('?')[0]}：{out[:120]}", file=sys.stderr)
        return []


def gitee_releases():
    tok = open(os.path.join(CRED, "gitee-token"), encoding='utf-8').read().strip()
    data = curl_json(f"https://gitee.com/api/v5/repos/{GT_SLUG}/releases"
                     f"?access_token={tok}&per_page=100")
    out = {}
    for r in data if isinstance(data, list) else []:
        tag = r.get("tag_name", "")
        if not tag.startswith("v"):
            continue
        assets = {}
        for a in r.get("assets") or []:
            nm = a.get("name", "")
            if nm.endswith("_all.fpk"):
                assets["fpk"] = a.get("browser_download_url")
            elif nm.endswith("-macOS.dmg"):
                assets["dmg"] = a.get("browser_download_url")
            elif nm.endswith("-Windows-x64.zip"):
                assets["win"] = a.get("browser_download_url")
        out[tag] = {
            "date": (r.get("created_at") or "")[:10],
            "name": r.get("name") or tag,
            "page": f"{GT_WEB}/releases/tag/{tag}",
            "assets": assets,
        }
    return out


def github_releases():
    tok = open(os.path.join(CRED, "github_pat"), encoding='utf-8').read().strip()
    data = curl_json(f"https://api.github.com/repos/{GH_SLUG}/releases?per_page=100",
                     token=tok)
    out = {}
    for r in data if isinstance(data, list) else []:
        tag = r.get("tag_name", "")
        if not tag.startswith("v"):
            continue
        assets = {}
        for a in r.get("assets") or []:
            nm = a.get("name", "")
            rec = (a.get("browser_download_url"), a.get("size") or 0)
            if nm.endswith("_all.fpk"):
                assets["fpk"] = rec
            elif nm.endswith("-macOS.dmg"):
                assets["dmg"] = rec
            elif nm.endswith("-Windows-x64.zip"):
                assets["win"] = rec
        out[tag] = assets
    return out


def vkey(tag):
    return tuple(int(x) for x in re.findall(r"\d+", tag))


def mb(n):
    return f"{n / 1048576:.0f} MB" if n else ""


def link(url, text, size=""):
    if not url:
        return "—"
    tail = f"（{size}）" if size else ""
    return f"[{text}]({url}){tail}"


def render():
    gt = gitee_releases()
    gh = github_releases()
    tags = sorted(set(gt) | set(gh), key=vkey, reverse=True)
    if not tags:
        raise SystemExit("两个站点都没取到发行版，先确认网络/令牌")

    newest = tags[0]
    g = gt.get(newest, {})
    ga = g.get("assets", {})
    ha = gh.get(newest, {})
    date = g.get("date") or ""
    lines = [
        f"### 最新版 · `{newest.lstrip('v')}`（{date}）" if date else f"### 最新版 · `{newest}`",
        "",
        "| 平台 | 安装包 | Gitee（国内快） | GitHub（海外） |",
        "|---|---|---|---|",
    ]
    if ga.get("fpk") or ha.get("fpk"):
        size = mb(ha["fpk"][1]) if ha.get("fpk") else ""
        lines.append(
            f"| **飞牛 fnOS（NAS，x86_64）** | `kb-agent_{newest.lstrip('v')}_all.fpk` | "
            f"{link(ga.get('fpk'), '下载 fpk', size)} | {link((ha.get('fpk') or (None,))[0], '镜像')} |")
    if ga.get("dmg") or ha.get("dmg"):
        size = mb(ha["dmg"][1]) if ha.get("dmg") else ""
        lines.append(
            f"| **macOS 13+**（Apple Silicon / Intel） | `知识中枢-{newest.lstrip('v')}-macOS.dmg` | "
            f"{link(ga.get('dmg'), '下载 dmg', size)} | {link((ha.get('dmg') or (None,))[0], '镜像')} |")
    if ga.get("win") or ha.get("win"):
        size = mb(ha["win"][1]) if ha.get("win") else ""
        lines.append(
            f"| **Windows 10 / 11**（x64，需先装 Python 3.12） | "
            f"`知识中枢-{newest.lstrip('v')}-Windows-x64.zip` | "
            f"{link(ga.get('win'), '下载 zip', size)} | "
            f"{link((ha.get('win') or (None,))[0], '镜像')} |")
    lines += [
        "",
        "> 本表自动生成，**只展示当前主线版本**。旧版安装包不再保留；历史改动见 [CHANGELOG.md](../CHANGELOG.md)。",
    ]
    return "\n".join(lines) + "\n"


def splice(old, block):
    if BEGIN not in old or END not in old:
        raise SystemExit(f"docs/下载.md 里找不到 AUTO 标记（{BEGIN} / {END}）")
    head, rest = old.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{BEGIN}\n\n{block}\n{END}{tail}"


def main():
    new_block = render()
    old = open(PAGE, encoding="utf-8").read()
    new_page = splice(old, new_block)

    if "--print" in sys.argv:
        print(new_block)
        return

    if "--check" in sys.argv:
        ver = version()
        gt = gitee_releases()
        gh = github_releases()
        problems = []
        if new_page != old:
            problems.append("页面与发行版不一致（有新版本或新附件没同步）")
        newest = vkey(new_block.split("### 最新版")[1].split("（")[0].strip(" ·`v"))
        if ".".join(map(str, newest)) != ver:
            problems.append(f"页面最新版 {'.'.join(map(str, newest))} ≠ 代码版本 {ver}（发行版还没发？）")
        for site_name, rels in (("Gitee", gt), ("GitHub", gh)):
            item = rels.get(f"v{ver}") or {}
            assets = item.get("assets", {}) if site_name == "Gitee" else item
            for platform, key in (("飞牛 fpk", "fpk"), ("macOS DMG", "dmg"),
                                  ("Windows zip", "win")):
                if not assets.get(key):
                    problems.append(f"{site_name} 当前版缺 {platform}")
        all_tags = sorted(set(gt) | set(gh), key=vkey, reverse=True)
        extras = [t for t in all_tags if t != f"v{ver}"]
        if extras:
            problems.append("发行版还留着旧版本：" + "、".join(extras))
        if problems:
            print("✗ 下载页不是最新：")
            for p in problems:
                print("  - " + p)
            print("  跑 python3 scripts/kb_download_page.py 重新生成后提交")
            sys.exit(1)
        print(f"✓ 下载页与发行版一致（最新 {ver}）")
        return

    if new_page != old:
        open(PAGE, "w", encoding="utf-8").write(new_page)
        print("已更新 docs/下载.md（记得提交）")
    else:
        print("下载页已是最新，无需改动")


if __name__ == "__main__":
    main()
