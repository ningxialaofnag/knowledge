"""2.0.67 发布回读：GitHub API size/digest 与 Gitee 逐附件完整下载 SHA-256。"""
import hashlib
import json
import os
import pathlib
import subprocess
import tempfile
import urllib.parse
import urllib.request

ROOT = pathlib.Path("/Users/kevin/知识中枢")
VER = "2.0.67"
CRED = pathlib.Path.home() / ".config/knowledgehub"
LOCAL = {
    "kb-agent_2.0.67_all.fpk": ROOT / f"dist/kb-agent_{VER}_all.fpk",
    f"知识中枢-{VER}-macOS.dmg": ROOT / f"dist/知识中枢-{VER}-macOS.dmg",
    f"知识中枢-{VER}-Windows-x64.zip": ROOT / f"dist/知识中枢-{VER}-Windows-x64.zip",
}
GH_NAMES = {
    "kb-agent_2.0.67_all.fpk": "kb-agent_2.0.67_all.fpk",
    f"知识中枢-{VER}-macOS.dmg": f"KnowledgeHub-{VER}-macOS.dmg",
    f"知识中枢-{VER}-Windows-x64.zip": f"KnowledgeHub-{VER}-Windows-x64.zip",
}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def gh(path):
    tok = (CRED / "github_pat").read_text().strip()
    req = urllib.request.Request("https://api.github.com" + path,
                                 headers={"Authorization": "Bearer " + tok,
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


local = {name: (path.stat().st_size, sha(path)) for name, path in LOCAL.items()}
for name, (sz, h) in local.items():
    print(f"LOCAL {name} {sz} {h}", flush=True)

print("--- GitHub ---", flush=True)
rel = gh("/repos/ningxialaofnag/knowledge/releases/tags/v" + VER)
print("HTTP 200 release_id", rel["id"], "tag", rel["tag_name"],
      "prerelease", rel.get("prerelease"), "draft", rel.get("draft"), flush=True)
assets = {a["name"]: a for a in rel.get("assets", [])}
gh_ok = True
for local_name, gh_name in GH_NAMES.items():
    a = assets.get(gh_name)
    if not a:
        print("MISSING_GH", gh_name, flush=True)
        gh_ok = False
        continue
    sz, h = local[local_name]
    digest = str(a.get("digest") or "").removeprefix("sha256:")
    ok = a.get("size") == sz and digest == h
    print("ASSET", gh_name, a.get("size"), digest, "MATCH", ok, flush=True)
    gh_ok = gh_ok and ok
print("GH_ALL_MATCH", gh_ok, flush=True)
rels = gh("/repos/ningxialaofnag/knowledge/releases?per_page=100")
print("GH_RELEASES", [(r.get("tag_name"), r.get("id")) for r in rels], flush=True)

print("--- Gitee ---", flush=True)
gitee_token = (CRED / "gitee-token").read_text().strip()
api = f"https://gitee.com/api/v5/repos/pcmsc/knowledge/releases/tags/v{VER}?access_token={gitee_token}"
with urllib.request.urlopen(api, timeout=30) as r:
    grel = json.load(r)
print("release_id", grel.get("id"), "tag", grel.get("tag_name"),
      "prerelease", grel.get("prerelease"), flush=True)
gassets = {a.get("name"): a for a in grel.get("assets", [])}
gt_ok = True

for local_name, (sz, h) in local.items():
    a = gassets.get(local_name)
    if not a:
        print("MISSING_GITEE", local_name, flush=True)
        gt_ok = False
        continue
    url = a.get("browser_download_url") or ""
    tmp = pathlib.Path(tempfile.mktemp(prefix="kb-remote-2067-"))
    try:
        # 每次重新读取发行版，避免 CDN 临时签名过期。
        with urllib.request.urlopen(api, timeout=30) as r:
            fresh = json.load(r)
        fresh_a = next((x for x in fresh.get("assets", []) if x.get("name") == local_name), a)
        url = fresh_a.get("browser_download_url") or url
        cp = subprocess.run(["curl", "-L", "-sS", "-m", "900", "--retry", "3",
                             "--retry-delay", "3", "-o", str(tmp), "-w", "%{http_code}", url],
                            capture_output=True, text=True)
        code = (cp.stdout or "").strip()
        got = tmp.stat().st_size if tmp.exists() else 0
        gh = sha(tmp) if tmp.exists() else ""
        ok = code == "200" and got == sz and gh == h
        print("DOWNLOAD", local_name, "bytes", got, "expected", sz, "sha256", gh,
              "HTTP", code, "HTTP_OK", code == "200", "MATCH", ok, flush=True)
        gt_ok = gt_ok and ok
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
print("GT_ALL_MATCH", gt_ok, flush=True)
grels = []
for page in (1, 2, 3):
    with urllib.request.urlopen(
            f"https://gitee.com/api/v5/repos/pcmsc/knowledge/releases?access_token={gitee_token}&page={page}&per_page=100",
            timeout=30) as r:
        rows = json.load(r)
    if not rows:
        break
    grels += [(x.get("tag_name"), x.get("id")) for x in rows]
print("GT_RELEASES", grels, flush=True)
raise SystemExit(0 if gh_ok and gt_ok else 1)
