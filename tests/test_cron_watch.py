#!/usr/bin/env python3
"""tests/test_cron_watch.py — 「看护清单 ←→ 实际调度」对账的测试。

守的是 2026-12-12 那次：`scripts/dsh_guard.sh` 在体检的心跳表里（要求 2 分钟一次），
却从来不在 cron 里。体检只会说「没动静」，查不出「没人叫它跑」，于是这条自愈
一次都没被调度过，而告警报了两天没人动。

所以这个文件测三件事：
  1. `parse_schedule` 只认真正的调度行（注释、空行、SHELL=/PATH= 都不算）
  2. `missing` 能报出「清单里有、调度里没有」，也能在正常时不误报
  3. `check` 读不到调度文件时**如实报错**，不假装通过（静默通过比报错更危险）
"""
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from tools import cron_watch as CW  # noqa: E402

PASS = 0


def ok(cond, label):
    global PASS
    if not cond:
        raise AssertionError('FAIL: ' + label)
    PASS += 1
    print('  ok  ' + label)


print('== [1] parse_schedule：只认真正的调度行 ==')
text = """# 这是注释
SHELL=/bin/bash
PATH=/usr/local/bin:/usr/bin:/bin

*/2 * * * * kevin /kb/health_guard.sh >> /kb/logs/cron.log 2>&1
30 3 * * * kevin /kb/kb_backup.sh
"""
lines = CW.parse_schedule(text)
ok(len(lines) == 2, '注释/空行/环境变量行都被跳过（2 条调度）')
ok(any('health_guard.sh' in x for x in lines), 'health_guard 那行被识别')
ok(any('kb_backup.sh' in x for x in lines), 'kb_backup 那行被识别')
ok(CW.parse_schedule('') == [], '空文本不炸')
ok(CW.parse_schedule(None) == [], 'None 不炸')

print('== [2] missing：清单里有、调度里没有 ==')
full = '\n'.join(['*/2 * * * * kevin /x ' + pat for pat in CW.EXPECT.values()])
miss = CW.missing(CW.parse_schedule(full))
ok(miss == [], '全部都在 → 不误报（%d 条）' % len(CW.EXPECT))

no_dsh = [l for l in CW.parse_schedule(full) if 'dsh_guard.sh' not in l]
miss = CW.missing(no_dsh)
ok([m[0] for m in miss] == ['dsh_guard'], '抽掉 dsh_guard 那行 → 只报它一个（%s）'
   % [m[0] for m in miss])
ok(miss[0][1] == 'dsh_guard.sh', '报出的是可搜索的片段 dsh_guard.sh')

miss = CW.missing([], expect={'甲': 'a.sh', '乙': 'b.sh'})
ok([m[0] for m in miss] == ['甲', '乙'], '空调度 → 全报（自定义清单）')

print('== [3] check：读不到调度文件如实报错，不假装通过 ==')
with tempfile.TemporaryDirectory() as td:
    good = os.path.join(td, 'trim-kb')
    with open(good, 'w', encoding='utf-8') as f:
        f.write(full + '\n')
    res = CW.check(sources=(good,))
    ok(res['ok'] is True and res['lines'] == len(CW.EXPECT), '可读且齐全 → ok=True')
    ok(res['missing'] == [], '齐全时 missing 为空')

    res = CW.check(sources=(os.path.join(td, 'nope'),))
    ok(res['ok'] is False and res['error'], '文件不存在 → ok=False 且带 error（不会静默通过）')
    ok(res['missing'] == [], '读不到时不谎报缺失项')

# sudo 通道：模拟 open 失败、sudo 成功
def fake_open_denied(*_a, **_k):
    raise OSError('denied')


real_open = open
try:
    import builtins
    builtins.open = fake_open_denied
    ran = []

    def runner(cmd):
        ran.append(cmd)
        return types.SimpleNamespace(returncode=0, stdout=full + '\n', stderr='')
    res = CW.check(sources=('/etc/cron.d/trim-kb',), )
finally:
    pass
# 上面那段只用真实文件路径，跑不出 sudo 分支；单独用例：
lines2, src2 = CW.load_schedule(
    sources=('/definitely/not/readable/trim-kb',),
    runner=lambda cmd: types.SimpleNamespace(returncode=0, stdout=full, stderr=''))
ok(src2 == '/definitely/not/readable/trim-kb' and len(lines2) == len(CW.EXPECT),
   '直接读失败时退到 sudo -n cat（读到 %d 条）' % len(lines2))

lines3, src3 = CW.load_schedule(
    sources=('/definitely/not/readable/trim-kb',),
    runner=lambda cmd: types.SimpleNamespace(returncode=1, stdout='', stderr='no sudo'))
ok(lines3 is None, 'sudo 也不通时返回 None（交给调用方报读不到）')

print('== [4] 与体检那张心跳表对齐 ==')
# 心跳表在 doctor.py 里是 _CRON_WATCH（模块级直接跑检查，import 不了），
# 这里按同样的口径抽：把 doctor.py 里的名字与 EXPECT 比，防两张表漂移。
import re  # noqa: E402
doc = real_open(os.path.join(HERE, 'doctor.py'), encoding='utf-8').read()
block = doc[doc.index('_CRON_WATCH = ('):]
block = block[:block.index('\n)')]
watch_names = re.findall(r"\(\s*'([^']+)'\s*,", block)
ok(len(watch_names) == len(CW.EXPECT),
   '心跳表 %d 条、对账表 %d 条，数量一致' % (len(watch_names), len(CW.EXPECT)))
ok(set(watch_names) == set(CW.EXPECT),
   '两张表名字一一对应（多出：%s / 缺少：%s）'
   % (sorted(set(watch_names) - set(CW.EXPECT)), sorted(set(CW.EXPECT) - set(watch_names))))

print('\n== ALL PASS：%d 项 ==' % PASS)
