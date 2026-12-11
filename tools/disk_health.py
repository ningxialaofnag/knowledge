#!/usr/bin/env python3
"""disk_health.py — /vol1 六盘阵列 + /vol2 系统盘的硬件体检。

回答一个具体问题：**这块盘现在还在报错吗**。
所以只报两件事：链接层是否仍在出错（SATA Phy ICRC / 内核 ata 报错），
以及数据层是否已出现不可读块（SMART 待映射、btrfs 校验错）。

用法：
    python3 tools/disk_health.py              # 打印报告
    python3 tools/disk_health.py --json       # 机器可读
    python3 tools/disk_health.py --log        # 存一次快照到 logs/disk-health.jsonl 并对比上一次

判据（末行 `== DISK: OK|WARN|FAIL ==`）：
    FAIL  SMART 自评失败 / 有待映射扇区(197>0) / btrfs read_io_errs>0
    WARN  上一次快照之后 Phy ICRC 有增长，或本开机内出现过 ata ICRC
    OK    以上都没有

注意：SATA Phy 的 ICRC 计数是**盘内累计值**，掉电不丢。判断"还报不报错"必须看增量，
不能看绝对值 —— 所以 --log 会存基线，下次自动算 delta。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

DATA_DISKS = ["sdb", "sdc", "sdd", "sde", "sdf", "sdg"]  # /vol1 六盘（LVM linear 拼接）
SYS_DISKS = ["sda"]                                     # /vol2 系统盘（md0 单盘）
ALL_DISKS = SYS_DISKS + DATA_DISKS
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "logs", "disk-health.jsonl")
VOL1 = "/vol1"
VOL2 = "/vol2"


def run(cmd: list[str]) -> str:
    """root 直接跑；普通用户走 sudo -n（无密码）。失败返回空串。"""
    if os.geteuid() != 0:
        cmd = ["sudo", "-n"] + cmd
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        return p.stdout + p.stderr
    except Exception:
        return ""


def phy_icrc(dev: str) -> int:
    """SATA Phy 事件计数 0x0001 = Command failed due to ICRC error（累计）。"""
    out = run(["smartctl", "-l", "sataphy", f"/dev/{dev}"])
    m = re.search(r"^0x0001\s+\d+\s+(\d+)\s+Command failed due to ICRC", out, re.M)
    return int(m.group(1)) if m else -1


def smart(dev: str) -> dict:
    out = run(["smartctl", "-aj", f"/dev/{dev}"])
    try:
        j = json.loads(out)
    except Exception:
        return {"health": None, "temp": None, "attr": {}}
    attrs = {}
    for a in (j.get("ata_smart_attributes", {}) or {}).get("table", []) or []:
        attrs[a.get("id")] = a.get("raw", {}).get("value")
    return {
        "health": (j.get("smart_status") or {}).get("passed"),
        "temp": (j.get("temperature") or {}).get("current"),
        "attr": attrs,
        "model": j.get("model_name") or j.get("device", {}).get("name"),
        "hours": attrs.get(9),
    }


def kernel_ata() -> dict:
    """本开机内内核的 ata 报错。"""
    log = run(["dmesg", "-T"])
    icrc = len(re.findall(r"error: \{ ICRC", log))
    ioerr = len(re.findall(r"I/O error, dev sd", log))
    resets = len(re.findall(r"hard resetting link", log))
    last = ""
    for ln in log.splitlines():
        if re.search(r"I/O error, dev sd|error: \{ ICRC|hard resetting link", ln):
            last = ln.split("] ")[0].lstrip("[") if "] " in ln else ln
    return {"icrc": icrc, "io_err": ioerr, "link_resets": resets, "last_at": last}


def btrfs_stats(mnt: str) -> dict:
    out = run(["btrfs", "device", "stats", mnt])
    d = {}
    for k in ("write_io_errs", "read_io_errs", "flush_io_errs", "corruption_errs", "generation_errs"):
        m = re.search(rf"\.{k}\s+(\d+)", out)
        d[k] = int(m.group(1)) if m else -1
    return d


def scrub_summary(mnt: str) -> str:
    out = run(["btrfs", "scrub", "status", mnt])
    bits = []
    for key in ("Status", "Error summary"):
        for ln in out.splitlines():
            if ln.strip().startswith(key):
                bits.append(ln.strip())
    for ln in out.splitlines():
        if "Corrected:" in ln or "Uncorrectable:" in ln:
            bits.append(" ".join(ln.split()))
    return " / ".join(bits) if bits else "no scrub record"


def snapshot() -> dict:
    disks = {}
    for d in ALL_DISKS:
        s = smart(d)
        disks[d] = {
            "icrc": phy_icrc(d),
            "health": s["health"],
            "temp": s["temp"],
            "realloc": s["attr"].get(5),
            "pending": s["attr"].get(197),
            "offline_unc": s["attr"].get(198),
            "crc_attr": s["attr"].get(199),
            "hours": s["hours"],
        }
    return {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "epoch": int(time.time()),
        "disks": disks,
        "kernel": kernel_ata(),
        "vol1": btrfs_stats(VOL1),
        "vol2": btrfs_stats(VOL2),
        "scrub_vol1": scrub_summary(VOL1),
    }


def prev_snapshot() -> dict | None:
    try:
        with open(LOG) as f:
            lines = [ln for ln in f.read().splitlines() if ln.strip()]
        return json.loads(lines[-1]) if lines else None
    except Exception:
        return None


def verdict(cur: dict, prev: dict | None) -> tuple[str, list[str]]:
    notes: list[str] = []
    level = "OK"
    for d, v in cur["disks"].items():
        if v["health"] is False:
            level = "FAIL"
            notes.append(f"{d}: SMART 自评失败")
        if (v["pending"] or 0) > 0:
            level = "FAIL"
            notes.append(f"{d}: 待映射扇区 {v['pending']}")
        if (v["offline_unc"] or 0) > 0:
            level = "FAIL"
            notes.append(f"{d}: 离线不可校正 {v['offline_unc']}")
    if cur["vol1"]["read_io_errs"] > 0 or cur["vol2"]["read_io_errs"] > 0:
        level = "FAIL"
        notes.append("btrfs read_io_errs > 0（有读请求真的失败了）")

    grew = []
    if prev:
        for d, v in cur["disks"].items():
            old = (prev.get("disks", {}).get(d) or {}).get("icrc")
            if old is not None and v["icrc"] >= 0 and old >= 0 and v["icrc"] > old:
                grew.append(f"{d}+{v['icrc'] - old}")
    else:
        grew = []
        notes.append("首次快照：ICRC 只有累计值，无法判断现在是否还在错（下次 --log 起可算增量）")

    if grew and level != "FAIL":
        level = "WARN"
        notes.append("ICRC 有新增：" + " ".join(grew))
    if cur["kernel"]["icrc"] > 0 and level == "OK":
        level = "WARN"
        notes.append(f"本开机内 ata ICRC 报错 {cur['kernel']['icrc']} 次（最后一次 {cur['kernel']['last_at']}）")
    return level, notes


def main() -> int:
    as_json = "--json" in sys.argv
    do_log = "--log" in sys.argv
    cur = snapshot()
    prev = prev_snapshot() if (do_log or not as_json) else None
    level, notes = verdict(cur, prev)

    if as_json:
        print(json.dumps({"verdict": level, "notes": notes, **cur}, ensure_ascii=False, indent=2))
    else:
        k = cur["kernel"]
        print(f"== 磁盘体检 {cur['ts']} ==")
        print(f"内核(本开机)  ata ICRC={k['icrc']}  sd I/O error={k['io_err']}  链路重置={k['link_resets']}  最后一次={k['last_at'] or '无'}")
        print()
        hdr = f"{'盘':<4}{'SMART':<7}{'温度':<5}{'ICRC累计':>9}{'本次增量':>9}{'待映射':>7}{'重映射':>7}{'通电h':>8}"
        print(hdr)
        for d in ALL_DISKS:
            v = cur["disks"][d]
            old = ((prev or {}).get("disks", {}).get(d) or {}).get("icrc")
            delta = "-" if old is None or v["icrc"] < 0 or old < 0 else f"{v['icrc'] - old:+d}"
            health = "PASS" if v["health"] else ("FAIL" if v["health"] is False else "?")
            print(f"{d:<4}{health:<7}{str(v['temp'] or '?'):<5}{v['icrc']:>9}{delta:>9}"
                  f"{str(v['pending'] if v['pending'] is not None else '?'):>7}"
                  f"{str(v['realloc']) if v['realloc'] is not None else '-':>7}"
                  f"{str(v['hours'] or '?'):>8}")
        print()
        for mnt in (VOL1, VOL2):
            st = cur["vol1"] if mnt == VOL1 else cur["vol2"]
            print(f"{mnt} btrfs  read_err={st['read_io_errs']} write_err={st['write_io_errs']} "
                  f"flush_err={st['flush_io_errs']} corrupt={st['corruption_errs']} gen={st['generation_errs']}")
        print(f"上次 scrub: {cur['scrub_vol1']}")
        for n in notes:
            print(f"  · {n}")

    if do_log:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a") as f:
            f.write(json.dumps(cur, ensure_ascii=False) + "\n")

    print(f"\n== DISK: {level} ==")
    return 0 if level == "OK" else (1 if level == "WARN" else 2)


if __name__ == "__main__":
    sys.exit(main())
