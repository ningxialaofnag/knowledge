#!/usr/bin/env python3
"""plat.py — 平台差异的最小收口：CPU 时间、整机 CPU、内存、线程数、温度。

为什么单开一个模块而不是在业务代码里散 `if Darwin`
------------------------------------------------------
NAS 版全靠 Linux 的 `/proc` 与 `/sys/class/thermal`，macOS 上一个都没有。
把这些判断塞进 bulk_ingest / night_worker / shard_probe，会让「两个平台各走哪一支」
没法一眼看清，也容易在改一处时弄坏另一处。这里按**能力**给函数：

- Linux 上走原来的读取方式，返回的数字与改造前完全一样（不改变 NAS 的任何行为）；
- 读不到就返回 `None` / `0`。调用方原本就把 None 当「不拦」，所以降级是安全的：
  温度读不到 = 不做温度保护，而不是「当成过热」把所有活停掉。

这个模块不 import 项目内任何东西，避免制造循环依赖。
"""
from __future__ import annotations

import os
import sys

IS_LINUX = sys.platform.startswith('linux')
IS_MAC = sys.platform == 'darwin'

THERMAL_ZONE = '/sys/class/thermal/thermal_zone1/temp'
try:
    CLK_TCK = os.sysconf('SC_CLK_TCK')
except (AttributeError, ValueError, OSError):   # 非 POSIX 兜底
    CLK_TCK = 100


def self_cpu_seconds() -> float:
    """本进程累计 CPU 秒数（含所有线程）。

    Linux：/proc/self/stat 的 utime+stime，单位是 jiffies，除以 CLK_TCK 变秒。
    macOS：getrusage 直接给秒。两边都返回**秒**，调用方不需要知道差异。
    """
    if IS_LINUX:
        try:
            with open('/proc/self/stat', 'r', encoding='utf-8') as f:
                parts = f.read().split()
            return (int(parts[13]) + int(parts[14])) / CLK_TCK
        except (OSError, IndexError, ValueError):
            return 0.0
    try:
        import resource
        r = resource.getrusage(resource.RUSAGE_SELF)
        return float(r.ru_utime + r.ru_stime)
    except Exception:  # noqa: BLE001 读不到就当 0，别让采样线程把入库带死
        return 0.0


def sys_cpu_times() -> tuple[int, int]:
    """整机 (total, idle) 累计值。非 Linux 返回 (0, 0) —— 调用方据此不显示百分比。"""
    if IS_LINUX:
        try:
            with open('/proc/stat', 'r', encoding='utf-8') as f:
                for line in f:
                    if line.startswith('cpu '):
                        v = [int(x) for x in line.split()[1:]]
                        return sum(v), v[3] + (v[4] if len(v) > 4 else 0)
        except (OSError, ValueError):
            pass
    return 0, 0


def rss_mb() -> float:
    """本进程常驻内存 MB。macOS 用 ru_maxrss（字节），Linux 用 statm（页）。"""
    if IS_LINUX:
        try:
            with open('/proc/self/statm', 'r', encoding='utf-8') as f:
                pages = int(f.read().split()[1])
            return pages * os.sysconf('SC_PAGE_SIZE') / 1024 / 1024
        except (OSError, ValueError, IndexError):
            return 0.0
    try:
        import resource
        v = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return v / 1024 / 1024 if IS_MAC else v / 1024
    except Exception:  # noqa: BLE001
        return 0.0


def thread_count() -> int:
    """线程数。读不到返回 0（只用于日志，不参与判断）。"""
    if IS_LINUX:
        try:
            with open('/proc/self/status', 'r', encoding='utf-8') as f:
                for line in f:
                    if line.startswith('Threads:'):
                        return int(line.split()[1])
        except (OSError, ValueError):
            pass
    return 0


def read_temp_c():
    """CPU 温度（°C）。读不到返回 None —— 调用方把 None 当「不拦」。"""
    if IS_LINUX:
        try:
            with open(THERMAL_ZONE, 'r', encoding='utf-8') as f:
                return int(f.read().strip()) / 1000.0
        except (OSError, ValueError):
            return None
    # macOS：没有 /sys；读温度要调 powermetrics（需 root 且刷屏），
    # 桌面机有风扇与系统热管理，不做第二套温度闸。
    return None
