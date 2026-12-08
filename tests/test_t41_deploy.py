#!/usr/bin/env python3
"""tests/test_t41_deploy.py — 「装完就有自愈」的验收（T4.1/T4.2 前置）

2026-12-05 自查发现：让服务能自己活下来的三条 crontab（崩溃自愈 / 台账采样 /
开机自启）只存在于**本机**手工敲进去的那份表里。install.sh 和 fpk 都没装它们。
换台机器，装上只是「这一次起来了」：进程崩了没人拉、NAS 重启后没人起、
T4.2 的台账也采不出来 —— 「装完不改代码能跑」和「断线 ≤2 次且自动恢复」
两条验收都悬空。

所以这一组干两件事：
    1. 证明 deploy/cron.sh 能把三条落进 crontab，且幂等、不碰别人的条目
    2. 证明它认得出「已经有人手工登记过同样的活」，不会重复登记
       （重复登记的后果不是报错，是每 10 分钟采两个点、每 2 分钟起两个守护）

跑法：
    ./venv/bin/python tests/test_t41_deploy.py
全部用假的 crontab 命令 + 临时目录，不碰本机真实 crontab。
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CRON_SH = os.path.join(ROOT, 'deploy', 'cron.sh')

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


SHIM = r'''#!/bin/bash
# 假 crontab：读/写一个文件，用来隔离真实 crontab；支持 -u NAME
F="${KB_FAKE_CRONTAB:?}"
U=""
while [ $# -gt 0 ]; do
  case "$1" in
    -u) U="${2:-}"; shift 2 ;;
    *)  break ;;
  esac
done
[ -n "$U" ] && echo "$U" > "${KB_FAKE_CRONTAB}.user"
case "$1" in
  -l) [ -f "$F" ] || { echo "no crontab for test" >&2; exit 1; }; cat "$F"; exit 0 ;;
  -)  cat > "$F"; exit 0 ;;
  *)  [ -f "$1" ] || { echo "shim: no such file $1" >&2; exit 2; }
      cp "$1" "$F"; exit 0 ;;
esac
'''


class Sandbox:
    """一套隔离环境：临时 home（带真脚本名）+ 假 crontab。"""

    def __init__(self, tmp, crontab_text=None, with_crontab=True):
        self.tmp = tmp
        self.home = os.path.join(tmp, 'kb')
        os.makedirs(os.path.join(self.home, 'logs'), exist_ok=True)
        os.makedirs(os.path.join(self.home, 'venv', 'bin'), exist_ok=True)
        for f, body in (
            ('start.sh', '#!/bin/bash\necho start\n'),
            ('health_guard.sh', '#!/bin/bash\necho guard\n'),
            ('stability.py', 'print("sample")\n'),
        ):
            p = os.path.join(self.home, f)
            with open(p, 'w') as fh:
                fh.write(body)
            os.chmod(p, 0o755)
        py = os.path.join(self.home, 'venv', 'bin', 'python')
        with open(py, 'w') as fh:
            fh.write('#!/bin/bash\n')
        os.chmod(py, 0o755)

        self.bin = os.path.join(tmp, 'bin')
        os.makedirs(self.bin, exist_ok=True)
        self.cronfile = os.path.join(tmp, 'crontab.txt')
        if with_crontab:
            p = os.path.join(self.bin, 'crontab')
            with open(p, 'w') as fh:
                fh.write(SHIM)
            os.chmod(p, 0o755)
        if crontab_text is not None:
            with open(self.cronfile, 'w') as fh:
                fh.write(crontab_text)

    def env(self, with_crontab=True):
        env = dict(os.environ)
        if with_crontab:
            env['PATH'] = self.bin + ':' + env.get('PATH', '')
        else:
            # 模拟「系统里没有 crontab」：只给 cron.sh 真用得上的工具，不给 crontab
            env['PATH'] = bare_bin(self.tmp)
        env['KB_FAKE_CRONTAB'] = self.cronfile
        env.pop('TMPDIR', None)
        return env

    def run(self, *args, with_crontab=True):
        return subprocess.run(
            ['bash', CRON_SH, *args, '--home', self.home],
            capture_output=True, text=True, env=self.env(with_crontab), timeout=60,
        )

    def table(self):
        if not os.path.exists(self.cronfile):
            return ''
        with open(self.cronfile) as fh:
            return fh.read()


def bare_bin(tmp):
    """只有 cron.sh 依赖的外部命令、且不含 crontab 的 PATH 目录。"""
    d = os.path.join(tmp, 'barebin')
    os.makedirs(d, exist_ok=True)
    for tool in ('awk', 'cat', 'cut', 'date', 'dirname', 'grep', 'mkdir',
                 'mktemp', 'rm', 'sed', 'bash'):
        src = shutil.which(tool)
        if not src:
            continue
        dst = os.path.join(d, tool)
        if not os.path.exists(dst):
            os.symlink(src, dst)
    return d


def has_dupes(text, needle):
    return sum(1 for ln in text.splitlines() if needle in ln)


def block_lines(text):
    out, ins = [], False
    for ln in text.splitlines():
        if ln.startswith('# >>> kb-agent'):
            ins = True
            continue
        if ln.startswith('# <<< kb-agent'):
            ins = False
            continue
        if ins and ln.strip() and not ln.startswith('#'):
            out.append(ln)
    return out


def main() -> int:
    print('[0] 脚本本身')
    check('deploy/cron.sh 在', os.path.isfile(CRON_SH))
    check('deploy/cron.sh 可执行', os.access(CRON_SH, os.X_OK))
    r = subprocess.run(['bash', '-n', CRON_SH], capture_output=True, text=True)
    check('bash 语法检查通过', r.returncode == 0, r.stderr.strip())

    # ---------------- 1. 空表 → 三条全登记 ----------------
    print('\n[1] 空 crontab：三条保障要一次登记齐')
    with tempfile.TemporaryDirectory() as tmp:
        sb = Sandbox(tmp, crontab_text='')
        r = sb.run('status')
        check('空表 status 判缺（退出码 1）', r.returncode == 1, r.stdout)
        check('空表 status 指明哪条缺', '没登记' in r.stdout, r.stdout)

        r = sb.run('install')
        check('install 退出 0', r.returncode == 0, r.stderr)
        table = sb.table()
        check('写入了登记块标记', 'kb-agent managed cron' in table)
        check('自愈条目（*/2）在', '*/2 * * * * cd ' in table)
        check('台账条目（*/10 --sample）在', 'stability.py --sample' in table)
        check('开机自启条目（@reboot）在', table.count('@reboot') == 1, table)
        _bl = block_lines(table)
        check('三条各一次', sum('health_guard.sh' in x for x in _bl) == 1
              and sum('stability.py' in x for x in _bl) == 1
              and sum('start.sh' in x for x in _bl) == 1, table)
        bl = block_lines(table)
        # 块里每一行都必须是「调度 + 命令」，少写调度 = crontab 直接拒收（2026-12-05 抓到过）
        check('块内 3 行', len(bl) == 3, table)
        check('每行都以调度开头（@reboot 或 5 段）',
              all(re.match(r'^@reboot |^(\S+ ){5}', ln) for ln in bl), bl)
        check('每行都指向真脚本',
              all(any(x in ln for x in ('health_guard.sh', 'stability.py', 'start.sh'))
                  for ln in bl), bl)
        check('用了 sandbox 的 home 路径', sb.home in table)
        check('写回前留了备份', any(n.startswith('crontab.bak.')
                                    for n in os.listdir(os.path.join(sb.home, 'logs'))))
        r = sb.run('status')
        check('装完 status 全绿', r.returncode == 0 and '齐全' in r.stdout, r.stdout)

        # ---------------- 2. 幂等 ----------------
        print('\n[2] 再装一次：不能翻倍')
        before = sb.table()
        r = sb.run('install')
        check('重复 install 退出 0', r.returncode == 0)
        check('表没变长', sb.table().count('\n') == before.count('\n'),
              f'{before.count(chr(10))} -> {sb.table().count(chr(10))}')
        check('自愈仍只有一条', has_dupes(sb.table(), 'health_guard.sh') == 1)
        check('登记块只有一个', sb.table().count('kb-agent managed cron (T4.2) —') == 1)

        # ---------------- 3. remove 只删自己的块 ----------------
        print('\n[3] remove：别人的条目一条不动')
        keep = 'MAILTO=""\n# 我自己加的\n5 4 * * * /usr/bin/backup.sh\n'
        managed = sb.table()
        with open(sb.cronfile, 'w') as fh:
            fh.write(keep + managed)
        r = sb.run('install')
        check('混合表 install 成功', r.returncode == 0, r.stderr)
        check('别人的条目还在', '/usr/bin/backup.sh' in sb.table())
        check('块没被重复加', sb.table().count('kb-agent managed cron (T4.2) —') == 1,
              sb.table())
        r = sb.run('remove')
        check('remove 退出 0', r.returncode == 0)
        table = sb.table()
        check('块已删除', 'kb-agent managed cron' not in table)
        check('手工条目保留', '/usr/bin/backup.sh' in table and 'MAILTO=""' in table)
        check('自愈条目也删了', 'health_guard.sh' not in table)
        r = sb.run('remove')
        check('没块时 remove 不报错', r.returncode == 0 and '没有' in r.stdout, r.stdout)

    # ---------------- 4. 已有等价手工条目：不重复登记 ----------------
    print('\n[4] 本机现状：三条手工条目都在 → 不许重复登记')
    with tempfile.TemporaryDirectory() as tmp:
        sb = Sandbox(tmp)
        manual = (
            'MAILTO=""\n'
            f'*/2 * * * * {sb.home}/health_guard.sh >> {sb.home}/logs/cron.log 2>&1\n'
            f'*/10 * * * * cd {sb.home} && ./venv/bin/python stability.py --sample >> logs/x.log 2>&1\n'
            f'@reboot sleep 25 && {sb.home}/start.sh >> {sb.home}/logs/cron.log 2>&1\n'
        )
        with open(sb.cronfile, 'w') as fh:
            fh.write(manual)
        r = sb.run('status')
        check('手工条目被认（status 全绿）', r.returncode == 0, r.stdout)
        check('status 说明是手工条目', '手工条目' in r.stdout, r.stdout)
        r = sb.run('install')
        check('install 退出 0', r.returncode == 0, r.stderr)
        table = sb.table()
        check('没有加登记块', 'kb-agent managed cron' not in table)
        check('自愈没翻倍', has_dupes(table, 'health_guard.sh') == 1, table)
        check('台账没翻倍', has_dupes(table, 'stability.py') == 1, table)
        check('开机自启没翻倍', table.count('@reboot') == 1, table)

        # ---------------- 5. 调度不同 = 不是同一个活 ----------------
        print('\n[5] 手工条目调度不同（*/5 采台账）：不算覆盖，要补自己那条')
        with open(sb.cronfile, 'w') as fh:
            fh.write(manual.replace('*/10 * * * *', '*/5 * * * *'))
        r = sb.run('status')
        check('status 判台账缺失', r.returncode == 1 and '稳定性台账' in r.stdout, r.stdout)
        r = sb.run('install')
        check('install 补齐', r.returncode == 0, r.stderr)
        table = sb.table()
        check('补了 */10 台账', '*/10' in table and 'stability.py --sample' in table)
        check('*/5 那条原样留着', '*/5' in table)
        check('没重复加守护', has_dupes(table, 'health_guard.sh') == 1)

    # ---------------- 6. 没有 crontab 命令 ----------------
    print('\n[6] 容器/精简系统：没有 crontab 要说清楚，且不能把安装搞挂')
    with tempfile.TemporaryDirectory() as tmp:
        sb = Sandbox(tmp, with_crontab=False, crontab_text='')
        r = sb.run('install', with_crontab=False)
        check('install 退出 0（不阻断安装）', r.returncode == 0, r.stderr)
        check('提示改用 systemd/restart 策略',
              '没有 crontab' in (r.stdout + r.stderr), r.stdout + r.stderr)
        r = sb.run('status', with_crontab=False)
        check('status 退出 2（无法确认）', r.returncode == 2, r.stdout)

    # ---------------- 7. dry-run 不落盘 ----------------
    print('\n[7] --dry-run 只打印')
    with tempfile.TemporaryDirectory() as tmp:
        sb = Sandbox(tmp, crontab_text='MAILTO=""\n')
        r = sb.run('install', '--dry-run')
        check('dry-run 退出 0', r.returncode == 0, r.stderr)
        check('dry-run 打印了未来表', 'health_guard.sh' in r.stdout, r.stdout)
        check('文件没被改', sb.table() == 'MAILTO=""\n', sb.table())

    # ---------------- 8. 表里没有结尾换行 / 尾部有空行 ----------------
    print('\n[8] 别人的表格式怪（无结尾换行、尾部空行）也不能弄坏')
    with tempfile.TemporaryDirectory() as tmp:
        sb = Sandbox(tmp, crontab_text='MAILTO=""\n5 4 * * * /usr/bin/backup.sh')
        r = sb.run('install')
        check('install 退出 0', r.returncode == 0, r.stderr)
        table = sb.table()
        check('原条目一字不改', '5 4 * * * /usr/bin/backup.sh' in table, table)
        check('三条都在', all(x in table for x in ('health_guard.sh', 'stability.py', '@reboot')))
        check('表以换行结尾', table.endswith('\n'), repr(table[-20:]))
        r = sb.run('remove')
        check('remove 后回到原样', sb.table().strip() == 'MAILTO=""\n5 4 * * * /usr/bin/backup.sh',
              repr(sb.table()))

    # ---------------- 9. --home 换目录 ----------------
    print('\n[9] --home 指向别处：命令行要跟着走')
    with tempfile.TemporaryDirectory() as tmp:
        sb = Sandbox(tmp, crontab_text='')
        other = os.path.join(tmp, 'optkb')
        os.makedirs(os.path.join(other, 'logs'), exist_ok=True)
        r = subprocess.run(['bash', CRON_SH, 'install', '--home', other],
                           capture_output=True, text=True, env=sb.env(), timeout=60)
        check('install 退出 0', r.returncode == 0, r.stderr)
        table = sb.table()
        check('用 other 目录', other in table and sb.home not in table, table)

    # ---------------- 10. 装到别的目录也能跑：脚本里不许写死本机路径 ----------------
    print('\n[10] 随包脚本不许写死 /vol2/@appdata/trim.openclaw（换目录/应用中心版就靠这条）')
    shipped = ['start.sh', 'health_guard.sh', 'kb_gateway_start.sh', 'kb_daemon.sh',
               'kb_kpage_daemon.sh', 'night_run.sh', 'night_push_monitor.sh', 'kb.sh',
               'run_app.sh', 'restart_app.sh', 'env.sh',
               'kb_backup.sh', 'kb_restore.sh', 'kb_env.py', 'doctor.py',
               'deploy/cron.sh', 'deploy/install.sh', 'deploy/uninstall.sh',
               'deploy/accept.sh', 'deploy/upgrade.sh', 'deploy/build_fpk.sh']
    hard = []
    for rel in shipped:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            continue
        with open(p, encoding='utf-8', errors='replace') as fh:
            if '/vol2/@appdata/trim.openclaw' in fh.read():
                hard.append(rel)
    check('没有一个写死本机安装路径', not hard, hard)
    for rel in ('start.sh', 'health_guard.sh', 'kb_gateway_start.sh', 'kb_daemon.sh',
                'kb_kpage_daemon.sh', 'night_run.sh', 'night_push_monitor.sh'):
        p = os.path.join(ROOT, rel)
        with open(p, encoding='utf-8', errors='replace') as fh:
            body = fh.read()
        check(f'{rel} 用 BASH_SOURCE 定位自己', 'BASH_SOURCE' in body)
        check(f'{rel} 语法可解析',
              subprocess.run(['bash', '-n', p], capture_output=True).returncode == 0)

    # ---------------- 11. 应用中心版：只登记开机自启，且口径能读回来 ----------------
    print('\n[11] 应用中心版（只登记开机自启 + run.sh 入口）')
    with tempfile.TemporaryDirectory() as tmp:
        sb = Sandbox(tmp, crontab_text='')
        with open(os.path.join(sb.home, 'run.sh'), 'w') as fh:
            fh.write('#!/bin/bash\necho run\n')
        r = sb.run('install', '--services', 'start', '--boot-cmd', './run.sh start')
        check('install 退出 0', r.returncode == 0, r.stderr)
        table = sb.table()
        check('只写了一条', len(block_lines(table)) == 1, table)
        check('入口是 run.sh start', './run.sh start' in table, table)
        check('没有 self-heal/台账', 'health_guard.sh' not in table and 'stability.py' not in table)
        check('块头记下了口径', '# kb-agent: services=start boot=./run.sh start' in table, table)
        r = sb.run('status')
        check('status 不带参数也按块里的口径判（全绿）',
              r.returncode == 0 and '齐全' in r.stdout, r.stdout)
        r = sb.run('status', '--services', 'start,guard,ledger')
        check('显式传三条口径 → 判缺两条', r.returncode == 1, r.stdout)
        r = sb.run('install', '--services', 'start,guard,ledger')
        check('改回三条能补齐', r.returncode == 0 and 'health_guard.sh' in sb.table(), r.stderr)

    # ---------------- 12. --user：root 代应用用户登记 ----------------
    print('\n[12] --user：应用中心版由 root 代的用户 crontab')
    with tempfile.TemporaryDirectory() as tmp:
        sb = Sandbox(tmp, crontab_text='')
        r = sb.run('install', '--services', 'start', '--boot-cmd', './run.sh start',
                   '--user', 'kbuser')
        check('install 退出 0', r.returncode == 0, r.stderr)
        ufile = sb.cronfile + '.user'
        check('用了 -u kbuser', os.path.exists(ufile) and open(ufile).read().strip() == 'kbuser',
              open(ufile).read() if os.path.exists(ufile) else 'no user file')
        check('条目写进了该用户的表', '@reboot' in sb.table(), sb.table())

    # ---------------- 13. 应用中心包真的会去登记 ----------------
    print('\n[13] fpk 安装流程接了开机自启')
    with open(os.path.join(ROOT, 'deploy', 'fpk', 'cmd', 'package'), encoding='utf-8') as fh:
        pkg = fh.read()
    check('install_callback 调用 cron.sh', '_cron_install' in pkg and 'deploy/cron.sh' in pkg, '')
    check('用 run.sh 作入口', "--boot-cmd" in pkg and "run.sh start" in pkg)
    check('卸载会移除定时任务', 'cron.sh" remove' in pkg)
    with open(os.path.join(ROOT, 'deploy', 'install.sh'), encoding='utf-8') as fh:
        inst = fh.read()
    check('裸机安装会登记三条', 'deploy/cron.sh install' in inst)
    check('可 --no-cron 关闭', '--no-cron' in inst)
    with open(os.path.join(ROOT, 'deploy', 'accept.sh'), encoding='utf-8') as fh:
        acc = fh.read()
    check('验收会查自动恢复', 'deploy/cron.sh status' in acc)
    with open(os.path.join(ROOT, 'deploy', 'uninstall.sh'), encoding='utf-8') as fh:
        uni = fh.read()
    check('卸载会移除块', 'deploy/cron.sh remove' in uni)
    with open(os.path.join(ROOT, 'deploy', 'upgrade.sh'), encoding='utf-8') as fh:
        upg = fh.read()
    check('升级会补登记（老版本没这三条）', 'deploy/cron.sh install' in upg)

    print(f'\n结果：{OK} 通过，{FAIL} 失败')
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
