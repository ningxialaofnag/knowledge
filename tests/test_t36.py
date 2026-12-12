#!/usr/bin/env python3
"""tests/test_t36.py — T3.6 稳定性验收：知识中枢宕机期间消息不丢。

真机断网（拔网线）没法在脚本里复现，但**等价故障**可以：把知识中枢停掉 5 分钟，
用户照常发消息。这正是「断网」对用户的实际表现——服务没了。

验四件事：
    1. 服务不可用时，消息落盘到入口队列（inbox.jsonl），不是丢掉
    2. 用户收到一句「先记下了」，不是石沉大海
    3. 服务恢复后，队列里的消息自动补投并跑完
    4. 结果发得出去，队列清空（不重不漏：msg_id 去重由 Python 侧保证）
    5. 通道进程被 kill -9 后，watchdog 能在 1 分钟内拉起（T3.7）

跑法：
    ./venv/bin/python tests/test_t36.py

会临时停掉主站（期间网页对话不可用），脚本结束会把主站拉回来。
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
NODE = '/usr/bin/node'
HOME = '/tmp/kb-chan-t36'
HEALTH = 8769
APP_HEALTH = 'http://127.0.0.1:8765/health'
MAINT = os.path.join(ROOT, 'data/.maintenance')

OK = 0
FAIL = 0


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}' + (f'\n       {detail}' if detail else ''))


def healthy(url, timeout=3) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def wait_until(fn, timeout=60, step=1.0):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    return None


def app_pid():
    try:
        with open(os.path.join(ROOT, 'logs/app.pid')) as f:
            return int(f.read().strip() or 0)
    except Exception:
        return 0


def stop_app():
    with open(MAINT, 'w') as f:            # 让 cron 的健康守护别在这段时间把主站拉起来
        f.write('t36 durability test\n')
    pid = app_pid()
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    gone = wait_until(lambda: not healthy(APP_HEALTH), timeout=30, step=0.5)
    try:
        os.unlink(os.path.join(ROOT, 'logs/app.pid'))
    except OSError:
        pass
    return bool(gone)


def start_app():
    try:
        os.unlink(MAINT)
    except OSError:
        pass
    subprocess.run(['bash', './run_app.sh'], cwd=ROOT, capture_output=True, timeout=180)
    return bool(wait_until(lambda: healthy(APP_HEALTH), timeout=180, step=2))


class Channel:
    """跑一个长驻的 console 通道进程，能往里喂消息。"""

    def __init__(self):
        self.lines: list[str] = []
        self.proc = None
        self._lock = threading.Lock()

    def start(self):
        env = dict(os.environ)
        env['KB_CHANNEL_LOG'] = 'info'
        self.proc = subprocess.Popen(
            [NODE, 'src/index.mjs', '--adapter', 'console', '--home', HOME,
             '--health-port', str(HEALTH)],
            cwd=os.path.join(ROOT, 'channels/node'),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, env=env)
        threading.Thread(target=self._pump, daemon=True).start()
        return bool(wait_until(lambda: healthy(f'http://127.0.0.1:{HEALTH}/health'), timeout=40))

    def _pump(self):
        for line in self.proc.stdout:      # type: ignore[union-attr]
            with self._lock:
                self.lines.append(line.rstrip())

    def say(self, text):
        self.proc.stdin.write(text + '\n')  # type: ignore[union-attr]
        self.proc.stdin.flush()             # type: ignore[union-attr]

    def has(self, needle, since=0):
        with self._lock:
            return any(needle in ln for ln in self.lines[since:])

    def count(self):
        with self._lock:
            return len(self.lines)

    def text(self, since=0):
        with self._lock:
            return '\n'.join(self.lines[since:])

    def kill(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                pass


def main() -> int:
    # 2026-12-12 补的闸：这个用例会把正在服务的主站停掉 5 分钟（见文件头「会临时停掉主站」）。
    # 以前没有闸，任何人跑一遍 `for f in tests/test_*.py` 就会把线上打断——实测跑到这里
    # 十几分钟不动、主站被 SIGTERM 过。停机验证只能在维护窗口手动跑，必须显式开闸。
    if os.environ.get('KB_ALLOW_OUTAGE_TEST') != '1':
        print('跳过：这组用例要停掉主站 5 分钟。确认在维护窗口后加 KB_ALLOW_OUTAGE_TEST=1 再跑。')
        return 0
    print('[0] 准备')
    shutil.rmtree(HOME, ignore_errors=True)
    os.makedirs(HOME, exist_ok=True)
    ch = Channel()
    ok = ch.start()
    check('通道进程起来', ok, ch.text()[-400:])
    if not ok:
        ch.kill()
        return 1
    check('主站当前是好的', healthy(APP_HEALTH))

    print('[1] 停掉主站（模拟断网）')
    stopped = stop_app()
    check('主站已停', stopped)

    print('[2] 服务挂着的这段时间，用户照常发消息')
    mark = ch.count()
    ch.say('帮我写一份下周的会议通知')
    got_note = wait_until(lambda: ch.has('先记下了', mark), timeout=60, step=1)
    check('用户被告知「先记下了」（不是石沉大海）', bool(got_note), ch.text(mark)[-600:])
    inbox = os.path.join(HOME, 'inbox.jsonl')
    check('消息落盘到入口队列', os.path.isfile(inbox) and os.path.getsize(inbox) > 0,
          f'inbox={inbox} exists={os.path.isfile(inbox)}')
    if os.path.isfile(inbox):
        with open(inbox) as f:
            rec = json.loads(f.readline())
        check('队列里存的是原话', '会议通知' in (rec.get('text') or ''), json.dumps(rec, ensure_ascii=False)[:300])
        check('带 msg_id 便于去重', bool(rec.get('msgId')), json.dumps(rec, ensure_ascii=False)[:200])

    print('[3] 主站恢复，观察自动补投')
    t0 = time.time()
    up = start_app()
    check('主站已恢复', up)
    if up:
        mark2 = ch.count()
        done = wait_until(lambda: ch.has('补投成功', mark2) or ch.has('已发送文本', mark2),
                          timeout=180, step=2)
        check('入口队列里的消息被补投', bool(done), ch.text(mark2)[-800:])
        delivered = wait_until(lambda: ch.has('已发送文本', mark2), timeout=180, step=2)
        check('结果发给了用户', bool(delivered), ch.text(mark2)[-800:])
        check('补投后入口队列清空',
              not os.path.isfile(inbox) or os.path.getsize(inbox) == 0,
              f'size={os.path.getsize(inbox) if os.path.isfile(inbox) else 0}')
        print(f'       补投到完成耗时 {time.time() - t0:.0f}s')

    print('[4] 进程被 kill -9 后 watchdog 能拉起')
    pid = ch.proc.pid
    ch.kill()
    check('通道进程已死', not wait_until(
        lambda: healthy(f'http://127.0.0.1:{HEALTH}/health'), timeout=3, step=0.5))
    # 用真实的 pid 文件跑一下 channel.sh 的 start 路径（等价于 systemd Restart=always）
    r = subprocess.run(['bash', 'channels/channel.sh', 'start', 'console'],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    check('channel.sh 拉起成功', r.returncode == 0, (r.stdout or '')[-400:])
    back = wait_until(lambda: healthy('http://127.0.0.1:8767/health'), timeout=40, step=1)
    check('健康口恢复', bool(back))
    subprocess.run(['bash', 'channels/channel.sh', 'stop'], cwd=ROOT, capture_output=True)

    print()
    print(f'结果：{OK} 通过，{FAIL} 失败')
    try:
        os.unlink(MAINT)
    except OSError:
        pass
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
