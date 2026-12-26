#!/usr/bin/env python3
"""kb_gh_key.py — 把本机的 GitHub deploy key 登记到镜像仓库（只登记，不推送）。

为什么需要它：这台机器到 github.com 的 HTTPS 通道对持续传输会被掐，
git push 只能走 ssh.github.com:443 的 SSH 通道；而 GitHub 网页上不了，
所以用 API 把公钥登记成仓库的 deploy key（写权限），全程不需要浏览器。

用法：
    python3 scripts/kb_gh_key.py            # 登记（已存在则跳过/报告）
    python3 scripts/kb_gh_key.py --list     # 只看远端已登记的 key

依赖：~/.config/knowledgehub/github_pat（scope 需含 repo），
      公钥 ~/.config/knowledgehub/gh_deploy_key.pub（没有就用 ssh-keygen 生成）。
"""
import json
import os
import subprocess
import sys

SLUG = os.environ.get("KB_GH_SLUG", "ningxialaofnag/knowledge")
KEY = os.environ.get("KB_GH_KEY", os.path.expanduser("~/.config/knowledgehub/gh_deploy_key"))
PAT_FILE = os.path.expanduser("~/.config/knowledgehub/github_pat")
API = "https://api.github.com"


def api(path, method="GET", body=None):
    tok = open(PAT_FILE, encoding='utf-8').read().strip()
    cmd = ["curl", "-sS", "-m", "25", "-X", method,
           "-H", f"Authorization: Bearer {tok}",
           "-H", "Accept: application/vnd.github+json",
           "-w", "\n%{http_code}"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(body)]
    cmd.append(API + path)
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    payload, _, code = out.rpartition("\n")
    try:
        return int(code), json.loads(payload) if payload.strip() else None
    except json.JSONDecodeError:
        return int(code or 0), payload


def main():
    if not os.path.exists(KEY + ".pub"):
        sys.exit(f"没有公钥 {KEY}.pub，先生成：ssh-keygen -t ed25519 -N '' -f {KEY}")
    pub = open(KEY + ".pub", encoding='utf-8').read().strip()

    code, keys = api(f"/repos/{SLUG}/keys")
    if code != 200:
        sys.exit(f"读不到 deploy key 列表（HTTP {code}）：{keys if isinstance(keys,str) else ''}")

    if "--list" in sys.argv:
        for k in keys:
            print(f"  #{k['id']:<12} {k['title']:<22} 写={'是' if not k['read_only'] else '否'}")
        return

    for k in keys:
        if k.get("key", "").strip() == pub:
            print(f"✓ 已登记（#{k['id']} {k['title']}，写={'是' if not k['read_only'] else '否'}），无需重复")
            return

    code, resp = api(f"/repos/{SLUG}/keys", "POST",
                     {"title": "dsh-mirror-mac", "key": pub, "read_only": False})
    if code == 201:
        print(f"✓ 已登记 deploy key #{resp['id']}（写权限）→ {SLUG}")
    else:
        sys.exit(f"✗ 登记失败 HTTP {code}：{resp}")


if __name__ == "__main__":
    main()
