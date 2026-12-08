#!/usr/bin/env python3
"""把某个工作区目录下「磁盘上真实存在」的会话，重新登记回 DSH 的会话侧边栏。

背景：2026-12-06 从 trim.openclaw 迁移到 trim.dsh 后，DSH 的 workspace.json 被重建，
老 rag-stack 工作区记录里只剩迁移后新建的那一个会话。其余会话日志都还在
（~/.dsh/sessions/<bucket>/<session-id>/session.v4.jsonl.zstd），但不再出现在侧边栏。

用法：
    python3 deploy/reindex_workspace.py            # 预览：只列出差异，不写文件、不重启
    python3 deploy/reindex_workspace.py --apply    # 真正执行（自动脱离当前终端/会话）

--apply 会自动用 systemd-run 把自身丢进独立的 transient unit 里跑，
所以即使从 DSH 会话里执行也没问题：停 dsh-web 不会把脚本自己一起杀掉。

流程：备份 workspace.json → 停 dsh-web → 写回会话列表 → 起 dsh-web → 等端口监听；
任何一步失败会自动回滚到备份并重新拉起服务。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

DSH_HOME = os.environ.get("DSH_HOME") or os.path.expanduser("~/.dsh")
STORAGE = os.path.join(DSH_HOME, "storages", "workspace.json")
SESSIONS = os.path.join(DSH_HOME, "sessions")
SERVICE = "dsh-web"
PORT = 18790


def bucket_name(path: str) -> str:
    """DSH 的会话桶目录名（照搬 session-persistence-jsonl 的 projectKey()）。

    分隔符 / \\ : 折叠成单个 '-'，[A-Za-z0-9._-] 原样保留，其余按 UTF-16
    码元写成 ~XXXX，最后去掉开头连字符、两侧包 '--' 并截断到 251 字符。
    """
    readable: list[str] = []
    separator_run = False
    for ch in path:
        if ch in "/\\:":
            if not separator_run:
                readable.append("-")
            separator_run = True
        elif ch != "~" and ch.isascii() and (ch.isalnum() or ch in "._-"):
            readable.append(ch)
            separator_run = False
        else:
            readable.append("~%04X" % ord(ch))
            separator_run = False
    inner = "".join(readable).lstrip("-") or "root"
    return "--" + inner[:251] + "--"


def read_last_time(file_path: str) -> int:
    """会话最后一次活动时间（毫秒）：取日志最后一条带 time 的事件。"""
    try:
        proc = subprocess.run(["zstd", "-dc", file_path], capture_output=True, timeout=120)
        lines = [ln for ln in proc.stdout.split(b"\n") if ln.strip()]
        for ln in reversed(lines):
            try:
                ev = json.loads(ln)
            except Exception:
                continue
            t = ev.get("time")
            if isinstance(t, (int, float)):
                return int(t)
    except Exception:
        pass
    return 0


def read_header(file_path: str) -> dict | None:
    try:
        proc = subprocess.run(["zstd", "-dc", file_path], capture_output=True, timeout=60)
        first = proc.stdout.split(b"\n", 1)[0]
        return json.loads(first.decode("utf-8", "replace")) if first.strip() else None
    except Exception:
        return None


def collect(workspace_path: str, exclude: set[str]) -> list[tuple[float, str]]:
    root = os.path.join(SESSIONS, bucket_name(workspace_path))
    if not os.path.isdir(root):
        raise SystemExit(f"[!] 找不到会话桶目录：{root}")
    found: list[tuple[int, str]] = []
    for sd in glob.glob(os.path.join(root, "*")):
        f = os.path.join(sd, "session.v4.jsonl.zstd")
        if not os.path.isfile(f):
            continue
        sid = os.path.basename(sd)
        if sid.startswith("mnemon-") or sid in exclude:
            continue
        header = read_header(f)
        if not header or header.get("cwd") != workspace_path:
            continue
        found.append((read_last_time(f), sid))
    found.sort(reverse=True)
    return found


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def detach_and_apply(script_path: str, argv: list[str]) -> int:
    """用 systemd-run 把 --apply 放进独立 transient unit 里执行，避免被 dsh-web 停止连带杀掉。"""
    unit = "dsh-reindex-ws-%s" % datetime.now().strftime("%H%M%S")
    cmd = [
        "sudo", "systemd-run", "--collect", "--unit", unit, "--property=Type=oneshot",
        "--property=StandardOutput=journal", "--property=StandardError=journal",
        "--setenv", f"HOME={os.path.expanduser('~')}",
        "--setenv", f"DSH_HOME={DSH_HOME}",
        "--setenv", "REINDEX_DETACHED=1",
        sys.executable, script_path, *argv,
    ]
    print("以独立 systemd unit 执行：", " ".join(cmd))
    subprocess.run(cmd, check=True)
    print(f"\n已在后台单元 {unit} 中执行。约 10~20 秒后 dsh-web 会重新起来，刷新页面即可。")
    print(f"查看日志： sudo journalctl -u {unit} -n 40 --no-pager")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真正写入并重启 dsh-web")
    ap.add_argument("--workspace",
                    default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    help="工作区目录（默认本脚本所在项目根目录）")
    args = ap.parse_args()

    workspace_path = os.path.realpath(args.workspace)

    if args.apply and not os.environ.get("REINDEX_DETACHED"):
        return detach_and_apply(os.path.abspath(__file__), sys.argv[1:])

    doc = json.load(open(STORAGE, encoding="utf-8"))
    archived = set(doc.get("global", {}).get("archivedSessionIds", []))
    records = [(k, v) for k, v in doc["tables"]["workspaces"].items() if v.get("path") == workspace_path]
    if not records:
        print(f"[!] workspace.json 里没有登记路径 {workspace_path}")
        return 2
    record_id, record = records[0]
    current = list(record.get("sessionIds", []))

    candidates = collect(workspace_path, archived)
    missing = [sid for _, sid in candidates if sid not in current]
    disk_order = [sid for _, sid in candidates]
    merged = [sid for sid in disk_order if sid in set(current)] + [sid for sid in current if sid not in set(disk_order)]

    print(f"工作区       {workspace_path}")
    print(f"记录 id      {record_id}")
    print(f"现登记会话   {len(current)}")
    print(f"磁盘上会话   {len(candidates)}")
    print(f"待登记       {len(missing)}")
    for last_ms, sid in candidates:
        mark = "  " if sid in current else "+ "
        stamp = datetime.fromtimestamp(last_ms / 1000).strftime("%m-%d %H:%M") if last_ms else "  -     "
        print(f"  {mark}{stamp}  {sid}")

    if not missing:
        print("无需改动")
        return 0
    if not args.apply:
        print("\n这是预览。确认无误后执行： python3 deploy/reindex_workspace.py --apply")
        return 0

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = f"{STORAGE}.bak.{stamp}"
    shutil.copy2(STORAGE, backup)
    print(f"\n[1/5] 已备份 -> {backup}")

    print(f"[2/5] 停止 {SERVICE}")
    run(["sudo", "systemctl", "stop", SERVICE])

    try:
        record["sessionIds"] = merged
        record["updatedAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        tmp = STORAGE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False)
        os.replace(tmp, STORAGE)
        print(f"[3/5] 已写入 {len(merged)} 个会话")
    except Exception as exc:
        shutil.copy2(backup, STORAGE)
        run(["sudo", "systemctl", "start", SERVICE])
        print(f"[!] 写入失败，已回滚并启动服务：{exc}")
        return 3

    print(f"[4/5] 启动 {SERVICE}")
    run(["sudo", "systemctl", "start", SERVICE])

    for _ in range(40):
        out = subprocess.run(["ss", "-tln"], capture_output=True, text=True).stdout
        if f":{PORT} " in out:
            print(f"[5/5] {PORT} 已监听，完成")
            return 0
        time.sleep(1)

    print("[!] 端口没起来，回滚")
    run(["sudo", "systemctl", "stop", SERVICE])
    shutil.copy2(backup, STORAGE)
    run(["sudo", "systemctl", "start", SERVICE])
    return 4


if __name__ == "__main__":
    sys.exit(main())
