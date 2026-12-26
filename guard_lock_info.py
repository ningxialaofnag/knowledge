#!/usr/bin/env python3
"""guard_lock_info.py — 守护锁被占时，报出「是谁占着」。

背景：`health_guard.sh` 用一个 flock 防止两轮守护并发重启服务。这个锁曾经被
「顺手启动的网关进程」永久继承（`nohup python3 kb_gateway.py &` 没关 fd 9），
于是之后每一轮守护都在加锁处静默 `exit 0` —— 自愈等于关掉，而且日志里一片安静，
看起来「一切正常」。这个脚本把持有者（pid + 命令行）打出来，让这种失效变成日志里
一眼能看见的一行。

两种失效形态都要能认：

  A) 创建锁的进程还活着 —— /proc/locks 里的 pid 直接可读，最好办。
  B) 创建锁的守护已经退出，但某个子进程继承了那个 fd 还在跑 ——
     /proc/locks 里记的还是那个已消失的 pid，光看它只能得到「查不到」。
     这时按 fd 反查 /proc/*/fd，把真正还开着这个文件的活进程找出来
     （2026-12-05 18:03 实测撞到过一次这样的空档）。

判定顺序：**先按 fd 反查**（最可靠，直接看谁开着这个文件），再用 /proc/locks
里的创建者 pid 兜底（root 进程的 fd 可能读不到，但它的命令行通常还读得到）。
只看 inode 不看设备号是故意的：本机 btrfs 子卷的 st_dev 和 /proc/locks 里
显示的块设备号不一致（00:39 vs 00:37），硬比设备号会永远查不到人；
所以最终以「有没有真的开着这个文件」为准，避免 inode 撞号误伤。

用法：python3 guard_lock_info.py logs/.guard.lock
输出：`1234 /usr/bin/python3 kb_gateway.py` / `5678 sleep 30（fd 继承…）`；
      查不到则输出空并以 0 退出。
"""
import os
import sys

# 检查者自己会继承 fd 9（health_guard.sh 调这个脚本时没有也不需要关它），
# 扫 fd 时必须把「自己和自己的祖先进程」排除，否则会误报「锁被自己占着」。
_SELF_CMD_MARK = 'guard_lock_info'


def _ppid(pid):
    try:
        with open('/proc/%d/stat' % pid, encoding='utf-8') as f:
            s = f.read()
        return int(s.rsplit(')', 1)[1].split()[1])
    except (OSError, IndexError, ValueError):
        return None


def _ancestors():
    out, pid = set(), os.getpid()
    while pid and pid not in out:
        out.add(pid)
        pid = _ppid(pid)
    return out


def _cmdline(pid):
    try:
        with open('/proc/%d/cmdline' % pid, 'rb') as cf:
            return cf.read().replace(b'\0', b' ').decode('utf-8', 'replace').strip()
    except OSError:
        return ''


def _lock_pids(path):
    """返回 /proc/locks 里「inode 相同」的 pid 列表（设备号容错，见文件头说明）。"""
    try:
        want_ino = os.stat(path).st_ino
    except OSError:
        return []
    try:
        with open('/proc/locks', encoding='utf-8') as f:
            lines = f.readlines()
    except OSError:
        return []
    out = []
    for line in lines:
        parts = line.split()
        if len(parts) < 6:
            continue
        try:
            pid = int(parts[4])
            ino = int(parts[5].rsplit(':', 1)[1])
        except (ValueError, IndexError):
            continue
        if ino == want_ino and pid not in out:
            out.append(pid)
    return out


def _fd_holders(path, skip):
    """按 fd 反查：哪些活进程还开着这个锁文件。返回 [(pid, cmd), ...]。"""
    try:
        want = os.stat(path)
    except OSError:
        return []
    out = []
    for ent in os.listdir('/proc'):
        if not ent.isdigit():
            continue
        pid = int(ent)
        if pid in skip:
            continue
        fdd = '/proc/%d/fd' % pid
        try:
            names = os.listdir(fdd)
        except OSError:
            continue
        for n in names:
            try:
                st = os.stat(os.path.join(fdd, n))
            except OSError:
                continue
            if st.st_dev != want.st_dev or st.st_ino != want.st_ino:
                continue
            cmd = _cmdline(pid)
            if _SELF_CMD_MARK in cmd:      # 检查者自己的临时进程
                break
            out.append((pid, cmd or '(命令行不可读)'))
            break
    return out


def _holder(path):
    try:
        os.stat(path)
    except OSError:
        return None

    cand = _lock_pids(path)
    live = _fd_holders(path, _ancestors())

    if live:
        # 同时出现在 /proc/locks 里的那个优先（那就是「创建者还活着」的形态）
        live.sort(key=lambda pc: pc[0] not in cand)
        pid, cmd = live[0]
        if cmd != '(命令行不可读)':
            if pid in cand:
                return '%d %s' % (pid, cmd[:120])
            parent = _ppid(pid)
            extra = '，父 %d' % parent if parent else ''
            more = '（另有 %d 个进程也开着它）' % (len(live) - 1) if len(live) > 1 else ''
            born = ('，由已退出的 %d 创建' % cand[0]) if cand else ''
            return '%d %s（fd 继承%s%s）%s' % (pid, cmd[:100], born, extra, more)
        return '%d %s' % (pid, cmd)

    if cand:
        pid = cand[0]
        cmd = _cmdline(pid)
        if cmd:
            return '%d %s' % (pid, cmd[:120])
        # 创建者已退出，我们又没有权限看别人的 fd —— 只能说「正在释放」
        return '%d (持有者已退出，锁即将释放)' % pid
    return None


def main(argv):
    if len(argv) < 2:
        print('用法：python3 guard_lock_info.py <lockfile>', file=sys.stderr)
        return 2
    h = _holder(argv[1])
    if h:
        print(h)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
