#!/usr/bin/env python3
"""kb_release.py — 把 dist/ 里的安装包挂到 Gitee / GitHub 的发行版上。

为什么需要它：作者上不了 GitHub 网页，Gitee 也不想每次手点上传；
而两边发行版各有各的 API（GitHub 走 uploads.github.com，Gitee 走 multipart attach_files）。

用法：
    python3 scripts/kb_release.py                  # 两个站都发
    python3 scripts/kb_release.py --site github    # 只发 GitHub
    python3 scripts/kb_release.py --site gitee     # 只发 Gitee
    python3 scripts/kb_release.py --dry-run        # 只列出要传什么
    python3 scripts/kb_release.py --check-docs     # 查 README/下载页有没有写死旧版本号

只有一样东西会跳过：远端已经同名同大小的附件（避免重复上传 67MB）。
发行版说明取自 CHANGELOG.md 里该版本那一节。

发行版只保留当前主线版本：当前版本的两个安装包都上传成功并核对大小后，
才删除同一站点的旧发行版。Git 标签与 CHANGELOG 保留。当前版本不齐时保留旧版，不清理。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse

# 仓库根跟随脚本位置（scripts/ 的上一级）：隔离副本/克隆里校验与上传的都是本副本
REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
CFG = os.path.join(REPO, "config.py")
DIST = os.path.join(REPO, "dist")
CRED = os.path.expanduser("~/.config/knowledgehub")
GH_SLUG = os.environ.get("KB_GH_SLUG", "ningxialaofnag/knowledge")
GT_SLUG = os.environ.get("KB_GT_SLUG", "pcmsc/knowledge")


def version():
    src = open(CFG, encoding="utf-8").read()
    m = re.search(r"VERSION = _env\('KB_VERSION', '([0-9.]+)'\)", src)
    return m.group(1)


def notes(ver):
    """CHANGELOG 里 ## [ver] 那一节，去掉标题行当作发行说明。"""
    txt = open(os.path.join(REPO, "CHANGELOG.md"), encoding="utf-8").read()
    m = re.search(rf"^## \[{re.escape(ver)}\][^\n]*\n(.*?)(?=^## \[)", txt, re.S | re.M)
    body = (m.group(1).strip() if m else f"知识中枢 {ver}")
    return body


def gh_asset_name(name, ver):
    """GitHub 附件名只认 ASCII（中文会被过滤成 "-0.0.63-macOS.dmg"），
    所以发行版里统一用 KnowledgeHub-<ver>-macOS.dmg；本地 dist/ 仍保留中文名。"""
    if name.endswith("-macOS.dmg"):
        return f"KnowledgeHub-{ver}-macOS.dmg"
    if name.endswith("-Windows-x64.zip"):
        return f"KnowledgeHub-{ver}-Windows-x64.zip"
    return name


def artifacts(ver):
    out = []
    for name in (f"知识中枢-{ver}-macOS.dmg", f"kb-agent_{ver}_all.fpk",
                 f"知识中枢-{ver}-Windows-x64.zip"):
        p = os.path.join(DIST, name)
        if os.path.exists(p):
            out.append((name, p, os.path.getsize(p)))
    return out


def artifacts_complete(ver, files):
    """macOS / NAS / Windows 三个包都在，才允许把旧发行版清掉。"""
    names = {nm for nm, _, _ in files}
    return all(n in names for n in
               (f"知识中枢-{ver}-macOS.dmg", f"kb-agent_{ver}_all.fpk",
                f"知识中枢-{ver}-Windows-x64.zip"))


def older_tag(tag, ver):
    """只认标准版本标签，并且只清理严格旧于当前版本的发行版。"""
    m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", tag or "")
    return bool(m) and tuple(map(int, m.groups())) < tuple(int(x) for x in ver.split("."))


def curl(args, binary=False):
    r = subprocess.run(["curl", "-sS", "-m", "900"] + args, capture_output=True)
    out = r.stdout if binary else r.stdout.decode("utf-8", "replace")
    return r.returncode, out


def gh_api(path, method="GET", body=None, token=None, base="https://api.github.com"):
    tok = token or open(os.path.join(CRED, "github_pat"), encoding='utf-8').read().strip()
    args = ["-X", method, "-H", f"Authorization: Bearer {tok}",
            "-H", "Accept: application/vnd.github+json",
            "-w", "\n%{http_code}", base + path]
    if body is not None:
        args = ["-X", method, "-H", f"Authorization: Bearer {tok}",
                "-H", "Accept: application/vnd.github+json",
                "-H", "Content-Type: application/json",
                "-d", json.dumps(body), "-w", "\n%{http_code}", base + path]
    rc, out = curl(args)
    payload, _, code = out.rpartition("\n")
    try:
        return int(code or 0), json.loads(payload) if payload.strip() else None
    except json.JSONDecodeError:
        return int(code or 0), payload


# ---------------- GitHub ----------------
def do_github(ver, files):
    tag, name = f"v{ver}", f"知识中枢 {ver}"
    code, rel = gh_api(f"/repos/{GH_SLUG}/releases/tags/{tag}")
    if code != 200:
        code, rel = gh_api(f"/repos/{GH_SLUG}/releases", "POST",
                           {"tag_name": tag, "name": name, "body": notes(ver),
                            "draft": False, "prerelease": False})
        if code not in (200, 201):
            print(f"  ✗ GitHub 建发行版失败 HTTP {code}: {str(rel)[:200]}")
            return False
    print(f"  GitHub 发行版 {tag} id={rel['id']}（已有附件 {len(rel.get('assets', []))} 个）")

    have = {(a["name"], a["size"]) for a in rel.get("assets", [])}
    ok = True
    tok = open(os.path.join(CRED, "github_pat"), encoding='utf-8').read().strip()
    for nm, path, size in files:
        nm = gh_asset_name(nm, ver)
        if (nm, size) in have:
            print(f"    · 已有，跳过 {nm}")
            continue
        print(f"    ↑ {nm}（{size/1048576:.1f} MB）…", end="", flush=True)
        rc, out = curl(["-X", "POST", "-H", f"Authorization: Bearer {tok}",
                        "-H", "Content-Type: application/octet-stream",
                        "--data-binary", f"@{path}", "-w", "\n%{http_code}",
                        f"https://uploads.github.com/repos/{GH_SLUG}/releases/{rel['id']}/assets?name={urllib.parse.quote(nm)}"])
        payload, _, code = out.rpartition("\n")
        if code == "201":
            print(" ✓")
        else:
            print(f" ✗ HTTP {code} {payload[:160]}")
            ok = False
    if not ok:
        print("  · 当前版本还有附件没传成，保留旧发行版")
        return False

    code, cur = gh_api(f"/repos/{GH_SLUG}/releases/{rel['id']}")
    expected = {(gh_asset_name(nm, ver), size) for nm, _, size in files}
    got = {(a.get("name"), a.get("size")) for a in (cur or {}).get("assets", [])}
    if code != 200 or not expected <= got:
        print(f"  · 当前版本附件核对未通过（缺 {sorted(expected - got)}），保留旧发行版")
        return False

    code, rels = gh_api(f"/repos/{GH_SLUG}/releases?per_page=100")
    if code != 200 or not isinstance(rels, list):
        print(f"  · 读取发行版清单失败 HTTP {code}，当前版本完整，旧发行版未清理")
        return False
    old = [r for r in rels if r.get("id") != rel["id"] and older_tag(r.get("tag_name"), ver)]
    for r in old:
        code, _ = gh_api(f"/repos/{GH_SLUG}/releases/{r['id']}", "DELETE")
        if code not in (200, 204):
            print(f"  · 清理旧发行版 {r.get('tag_name')} 失败 HTTP {code}")
            return False
        print(f"    - 已清理旧发行版 {r.get('tag_name')}（id={r['id']}）")
    print(f"  GitHub 保留当前版本 v{ver}，清理旧发行版 {len(old)} 个")
    return True


# ---------------- Gitee ----------------
def do_gitee(ver, files):
    tok = open(os.path.join(CRED, "gitee-token"), encoding='utf-8').read().strip()
    tag, name = f"v{ver}", f"知识中枢 {ver}"
    base = f"https://gitee.com/api/v5/repos/{GT_SLUG}"
    rc, out = curl([f"{base}/releases/tags/{tag}?access_token={tok}"])
    rel = None
    if rc == 0 and out.strip().startswith("{"):
        try:
            rel = json.loads(out)
        except json.JSONDecodeError:
            rel = None
    if not rel or "id" not in rel:
        rc, out = curl(["-X", "POST", f"{base}/releases",
                        "-H", "Content-Type: application/json",
                        "-d", json.dumps({"access_token": tok, "tag_name": tag, "name": name,
                                          "body": notes(ver), "target_commitish": "main",
                                          "prerelease": False})])
        try:
            rel = json.loads(out)
        except json.JSONDecodeError:
            print(f"  ✗ Gitee 建发行版失败: {out[:200]}")
            return False
        if "id" not in rel:
            print(f"  ✗ Gitee 建发行版失败: {str(rel)[:200]}")
            return False
    print(f"  Gitee 发行版 {tag} id={rel['id']}（已有附件 {len(rel.get('assets', []))} 个）")

    have = {a.get("name") for a in rel.get("assets", [])}
    ok = True
    for nm, path, size in files:
        if nm in have:
            print(f"    · 已有，跳过 {nm}")
            continue
        print(f"    ↑ {nm}（{size/1048576:.1f} MB）…", end="", flush=True)
        rc, out = curl(["-X", "POST", f"{base}/releases/{rel['id']}/attach_files",
                        "-F", f"access_token={tok}", "-F", f"file=@{path}"])
        try:
            res = json.loads(out)
        except json.JSONDecodeError:
            print(f" ✗ {out[:160]}")
            ok = False
            continue
        if res.get("id"):
            print(" ✓")
        else:
            print(f" ✗ {str(res)[:160]}")
            ok = False
    if not ok:
        print("  · 当前版本还有附件没传成，保留旧发行版")
        return False

    rc, out = curl([f"{base}/releases/{rel['id']}/attach_files?access_token={tok}&per_page=100"])
    try:
        rows = json.loads(out)
    except json.JSONDecodeError:
        rows = None
    expected = {(nm, size) for nm, _, size in files}
    got = {(a.get("name"), a.get("size")) for a in rows or []} if isinstance(rows, list) else set()
    if not isinstance(rows, list) or not expected <= got:
        print(f"  · 当前版本附件核对未通过（缺 {sorted(expected - got)}），保留旧发行版")
        return False

    rc, out = curl([f"{base}/releases?access_token={tok}&per_page=100"])
    try:
        rels = json.loads(out)
    except json.JSONDecodeError:
        rels = None
    if not isinstance(rels, list):
        print("  · 读取发行版清单失败，当前版本完整，旧发行版未清理")
        return False
    old = [r for r in rels if r.get("id") != rel["id"] and older_tag(r.get("tag_name"), ver)]
    for r in old:
        rc, out = curl(["-X", "DELETE", "-w", "\n%{http_code}",
                        f"{base}/releases/{r['id']}?access_token={tok}"])
        _, _, code = out.rpartition("\n")
        if rc != 0 or code not in ("200", "204"):
            print(f"  · 清理旧发行版 {r.get('tag_name')} 失败 HTTP {code or '?'}")
            return False
        print(f"    - 已清理旧发行版 {r.get('tag_name')}（id={r['id']}）")
    print(f"  Gitee 保留当前版本 v{ver}，清理旧发行版 {len(old)} 个")
    return True


def check_docs(ver):
    """README 里还留着别的版本的下载链接 = 读者会一直下到旧包。

    0.0.59 就栽在这：代码、发行版都是 0.0.59，README 的表却指着 0.0.57。
    所以改成「README 不写版本号，只给指向发行版的链接」，每次发版再查一遍：
    任何一处写死的旧版本号都算没发完。返回 [(文件, 陈旧版本号, 出处)]。
    """
    pats = (
        (re.compile(r"releases/download/v(\d+\.\d+\.\d+)"), "发行版直链"),
        (re.compile(r"version-(\d+\.\d+\.\d+)"), "版本徽章"),
        (re.compile(r"kb-agent_(\d+\.\d+\.\d+)_all"), "附件名"),
        (re.compile(r"知识中枢-(\d+\.\d+\.\d+)-Windows-x64"), "Windows 附件名"),
        (re.compile(r"^(?:\*\*)?(\d+\.\d+\.\d+)（", re.M), "项目状态"),
        (re.compile(r"当前版本[：:]\s*(?:\*\*)?(\d+\.\d+\.\d+)"), "README 当前版本"),
        (re.compile(r"Current version[:：]\s*(?:\*\*)?(\d+\.\d+\.\d+)"), "README current version"),
    )
    stale = []
    for name in ("README.md", "README.en.md", "docs/下载.md"):
        p = os.path.join(REPO, name)
        if not os.path.exists(p):
            continue
        text = open(p, encoding="utf-8").read()
        # 下载页里自动生成的当前版本表由 kb_download_page.py 负责，跳过自动区再查写死的旧版本号
        text = re.sub(r"<!-- AUTO:BEGIN.*?<!-- AUTO:END -->", "", text, flags=re.S)
        for pat, why in pats:
            for v in sorted(set(pat.findall(text))):
                if v != ver:
                    stale.append((name, v, why))
    return stale


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="kb_release.py",
        description="把 dist/ 里的安装包挂到 Gitee / GitHub 的发行版上。",
    )
    parser.add_argument("--check-docs", action="store_true",
                        help="只检查 README/下载页有没有写死旧版本号")
    parser.add_argument("--dry-run", action="store_true",
                        help="只列出当前版本要上传的包，不发请求")
    parser.add_argument("--site", choices=("both", "github", "gitee"), default="both",
                        help="发布到哪一个站（默认 both）")
    args = parser.parse_args(argv)
    if args.check_docs:
        ver = version()
        stale = check_docs(ver)
        if stale:
            print(f"✗ 当前版本 {ver}，但文档里还写着旧版本号：")
            for name, v, why in stale:
                print(f"  {name}: v{v}（{why}）")
            sys.exit(1)
        print(f"✓ 文档里没有陈旧的版本下载链接（当前 {ver}）")
        return
    if args.dry_run:
        print(f"版本 {version()}，要传：")
        for nm, path, size in artifacts(version()):
            print(f"  {nm}  {size/1048576:.1f} MB")
        return
    site = args.site
    ver = version()
    files = artifacts(ver)
    if not files:
        sys.exit(f"dist/ 里没有 {ver} 的安装包，先打包")
    if not artifacts_complete(ver, files):
        sys.exit(f"dist/ 里 {ver} 的 fpk / DMG / Windows zip 不齐，不上传，也不清理旧发行版")
    print(f"发布 {ver}：{len(files)} 个包")
    results = {}
    if site in ("both", "github"):
        results["GitHub"] = do_github(ver, files)
    if site in ("both", "gitee"):
        results["Gitee"] = do_gitee(ver, files)
    if any(results.values()):
        # 发行版变了，下载页的表就得跟着变——那张表是从发行版抓的，不是手写的
        page = os.path.join(REPO, "scripts", "kb_download_page.py")
        gen = subprocess.run([sys.executable, page], capture_output=True, text=True)
        print(gen.stdout.strip() or gen.stderr.strip())
        chk = subprocess.run([sys.executable, page, "--check"], capture_output=True, text=True)
        print(chk.stdout.strip() or chk.stderr.strip())
        results["下载页"] = chk.returncode == 0
    stale = check_docs(ver)
    if stale:
        print("⚠ 文档还写着旧版本号，读者会下到旧包：")
        for name, v, why in stale:
            print(f"  {name}: v{v}（{why}，改掉再收工，或跑 --check-docs 复查）")
        results["文档"] = False
    print("结果：" + "，".join(f"{k}={'✓' if v else '✗'}" for k, v in results.items()))
    sys.exit(0 if all(results.values()) else 1)


if __name__ == "__main__":
    main()
