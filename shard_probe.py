#!/usr/bin/env python3
"""并发入库实测采样器：只读 /proc 与温度传感器，不写业务数据。

    ./venv/bin/python shard_probe.py --seconds 620 --interval 5 \
        --out logs/shard_test_samples.csv

输出整机 CPU、load1、温度原始值/10s 中位数、各分片进程 RSS 与 CPU 合计。
"""
import argparse
import csv
import os
import time
from collections import deque

BASE = os.path.dirname(os.path.abspath(__file__))
THERMAL = '/sys/class/thermal/thermal_zone1/temp'
PAGE = os.sysconf('SC_PAGE_SIZE')
CLK = os.sysconf('SC_CLK_TCK')


def temp():
    try:
        with open(THERMAL) as f:
            return int(f.read().strip()) / 1000.0
    except (OSError, ValueError):
        return None


def sys_cpu():
    with open('/proc/stat') as f:
        for line in f:
            if line.startswith('cpu '):
                v = [int(x) for x in line.split()[1:]]
                return sum(v), v[3] + (v[4] if len(v) > 4 else 0)
    return 0, 0


def proc_cpu(pid):
    try:
        with open(f'/proc/{pid}/stat') as f:
            p = f.read().split()
        return int(p[13]) + int(p[14])
    except (OSError, ValueError, IndexError):
        return 0


def proc_rss_mb(pid):
    try:
        with open(f'/proc/{pid}/statm') as f:
            return int(f.read().split()[1]) * PAGE / 1024 / 1024
    except (OSError, ValueError, IndexError):
        return 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seconds', type=float, default=620)
    ap.add_argument('--interval', type=float, default=5)
    ap.add_argument('--out', default='logs/shard_test_samples.csv')
    args = ap.parse_args()

    out = os.path.join(BASE, args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    t0 = time.time()
    prev_t, prev_i = sys_cpu()
    pids = {}
    prev_pcpu = {}
    prev_pt = time.time()
    hist = deque()
    rows = []

    with open(out, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['time', 'elapsed_s', 'sys_cpu_pct', 'load1',
                    'temp_raw_c', 'temp_steady_c', 'shard_procs',
                    'shard_rss_mb', 'shard_cpu_pct'])
        f.flush()
        while time.time() - t0 < args.seconds:
            # 先等一个完整采样间隔，保证第一次 CPU 增量也是有效的
            time.sleep(args.interval)
            now = time.time()
            t, i = sys_cpu()
            dtot = max(t - prev_t, 1)
            didle = max(i - prev_i, 0)
            sysp = (1 - didle / dtot) * 100.0
            sysp = max(0.0, min(100.0, sysp))
            prev_t, prev_i = t, i

            # 刷新分片 pid 列表
            for k in range(4):
                p = os.path.join(BASE, 'logs', f'bulk_ingest.shard{k}.pid')
                try:
                    with open(p) as fh:
                        pid = int(fh.read().strip())
                    if os.path.exists(f'/proc/{pid}'):
                        pids[k] = pid
                except (OSError, ValueError):
                    pass
            alive = {k: p for k, p in pids.items() if os.path.exists(f'/proc/{p}')}
            rss = sum(proc_rss_mb(p) for p in alive.values())
            pc = 0
            pdt = max(now - prev_pt, 1e-6)
            for k, p in alive.items():
                cur = proc_cpu(p)
                pc += (cur - prev_pcpu.get(k, cur)) / CLK / pdt * 100.0
                prev_pcpu[k] = cur
            prev_pt = now

            raw = temp()
            if raw is not None:
                hist.append((now, raw))
            while hist and now - hist[0][0] > 10:
                hist.popleft()
            vals = sorted(v for _, v in hist)
            steady = vals[len(vals) // 2] if vals else raw
            load1 = os.getloadavg()[0]
            row = [time.strftime('%Y-%m-%d %H:%M:%S'), round(now - t0, 1),
                   round(sysp, 1), round(load1, 2), raw, steady,
                   len(alive), round(rss, 0), round(pc, 1)]
            w.writerow(row)
            f.flush()
            rows.append(row)

    if not rows:
        return
    n = len(rows)
    avg = lambda idx: sum(r[idx] for r in rows) / n
    print(f'样本数={n} 时长={rows[-1][1]:.0f}s')
    print(f'整机CPU: 平均={avg(2):.1f}% 最大={max(r[2] for r in rows):.1f}%')
    print(f'load1:   平均={avg(3):.2f} 最大={max(r[3] for r in rows):.2f}')
    print(f'持续温度: 平均={avg(5):.1f}°C 最高={max(r[5] for r in rows):.1f}°C')
    print(f'原始峰值: 最高={max(r[4] for r in rows):.1f}°C')
    print(f'分片RSS: 平均={avg(7):.0f}MB 最高={max(r[7] for r in rows):.0f}MB')
    print(f'分片CPU: 平均={avg(8):.1f}%(单核口径)')
    print(f'明细: {out}')


if __name__ == '__main__':
    main()
