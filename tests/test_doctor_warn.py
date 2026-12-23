#!/usr/bin/env python3
"""tests/test_doctor_warn.py — 体检警告台账（S-77）。

为什么钉它：
  过去 `doctor.py` 由 cron 每 30 分钟跑一次，整份 40 多行输出全追加进
  `logs/cron.log`。实测那份日志里「结论:」出现 262 次、共 8096 行，
  而 `! 分片1心跳 8280 分钟没更新状态（卡在 ）` 这条真警告在里面躺了
  **5 天多**没人看见 —— 记录存在，却没人读得到，等于没记。

台账要保证四件事，任何一条破了就等于退回「刷屏」：
  1. 同一问题重复报，不重复写（否则又是一份刷屏日志）
  2. 只有数字变（8280 → 8310 分钟）不算「内容变了」，也不能写
  3. 内容真的变了（阈值/原因变了）要写，标记 [变化]
  4. 问题好了要写 [消失]；同一问题挂过 24 小时要再提醒一次 [仍在]
外加端到端：`doctor.py --brief` 只打异常行、且真会去写台账（用假端口造 FAIL）。

跑法：./venv/bin/python tests/test_doctor_warn.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools import warn_ledger  # noqa: E402

PASS = FAIL = 0
FAILED = []


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ✓ %s' % name)
    else:
        FAIL += 1
        FAILED.append(name)
        print('  ✗ %s  %s' % (name, detail))


def read(p):
    try:
        with open(p, encoding='utf-8') as f:
            return f.read()
    except Exception:
        return ''


def main():
    tmp = tempfile.mkdtemp(prefix='dwarn-')
    log = os.path.join(tmp, 'doctor-warn.log')
    st = os.path.join(tmp, 'state.json')
    T0 = 1796000000.0                       # 固定时间，避免跨日跑出不同结果

    # ---- 1. 首次出现：新增 ----
    out = warn_ledger.record([('WARN', '分片1心跳', '8280 分钟没更新状态（卡在 a.pdf）')],
                             log, st, now=T0)
    check('[1] 首次出现记一条 [新增]', len(out) == 1 and '[新增]' in out[0], out)
    check('[1b] 台账行里带上下文', '分片1心跳' in out[0] and 'a.pdf' in out[0], out)

    # ---- 2. 同一问题重复报：不写 ----
    out = warn_ledger.record([('WARN', '分片1心跳', '8280 分钟没更新状态（卡在 a.pdf）')],
                             log, st, now=T0 + 60)
    check('[2] 一模一样重复不再写盘', out == [], out)

    # ---- 3. 只有数字变：不写（这是 cron 每轮的常态）----
    out = warn_ledger.record([('WARN', '分片1心跳', '8310 分钟没更新状态（卡在 a.pdf）')],
                             log, st, now=T0 + 120)
    check('[3] 只有数字变化不算内容变化', out == [], out)

    # ---- 4. 内容真变了：写，标 [变化] ----
    out = warn_ledger.record([('WARN', '分片1心跳', '队列已空但进程还在，卡死')],
                             log, st, now=T0 + 180)
    check('[4] 内容变了记 [变化]', len(out) == 1 and '[变化]' in out[0], out)

    # ---- 5. 挂满 24 小时：再提醒一次 ----
    out = warn_ledger.record([('WARN', '分片1心跳', '队列已空但进程还在，卡死')],
                             log, st, now=T0 + 180 + 86400 + 1)
    check('[5] 超过 24 小时记 [仍在]', len(out) == 1 and '[仍在]' in out[0], out)
    # 第 1/2/3/4 轮各算一次（含「一模一样重复」和「只有数字变」那两轮），这轮是第 5 次
    check('[5b] [仍在] 带累计次数', '第 5 次' in out[0], out)

    # ---- 6. 问题消失：也留一笔 ----
    out = warn_ledger.record([('OK', '分片1心跳', '正常')], log, st, now=T0 + 90000)
    check('[6] 恢复后记 [消失]', len(out) == 1 and '[消失]' in out[0], out)
    check('[6b] 消失后状态清空', json.load(open(st, encoding='utf-8')) == {})

    # ---- 7. 只认 WARN/FAIL，OK/INFO 不进台账 ----
    out = warn_ledger.record([('OK', '磁盘', '剩 743 GB'), ('INFO', '备份', '7 份')],
                             log, st, now=T0 + 100000)
    check('[7] OK/INFO 不进台账', out == [], out)

    # ---- 8. FAIL 比 WARN 高一档，各自独立成行 ----
    out = warn_ledger.record([('WARN', '磁盘', '剩 12 GB'),
                              ('FAIL', '磁盘', '读写全挂')], log, st, now=T0 + 100060)
    check('[8] WARN 与 FAIL 同名也各记一条', len(out) == 2, out)

    # ---- 9. 台账文件是追加的，不是每次覆盖 ----
    body = read(log)
    # [1][4][5][6] + [8] 的 WARN/FAIL 两条 = 6 行，一条都不能被覆盖掉
    check('[9] 台账文件保留全部历史', body.count('\n') >= 6, body.count('\n'))

    # ---- 10. 端到端：doctor --brief 只打异常行 ----
    env = dict(os.environ)
    # 调度对账那一行要读到真 cron 文件：真文件一改（补一条/删一条）这个用例就会
    # 时绿时红。给它一份确定性的清单副本，测的是 doctor 的「读数」，不是本机 cron 的现状。
    fake_cron = os.path.join(tmp, 'cron-e2e')
    from tools import cron_watch as _CW
    with open(fake_cron, 'w', encoding='utf-8') as f:
        f.write('\n'.join('*/5 * * * * kevin /x ' + pat for pat in _CW.EXPECT.values()) + '\n')
    env.update({'RAG_PORT': '9', 'RAG_API_PORT': '9',          # 必然连不上 → FAIL
                'KB_CRON_SOURCES': fake_cron,
                # 版本库那一行看工作区脏不脏：跑测试时工作区常常是脏的（正是它该报的），
                # 但这里要数的「4 项故障」不该被它带偏。把阈值推到天上，测完再不受影响。
                'KB_COMMIT_STALE_H': '999999',
                'KB_DOCTOR_WARN_LOG': os.path.join(tmp, 'e2e.log'),
                'KB_DOCTOR_WARN_STATE': os.path.join(tmp, 'e2e-state.json'),
                # 结论文件也必须指到临时目录：这里故意造了 4 个假 FAIL，
                # 漏指就会把「上次体检 4 项故障」写进真 data/，首页卡片直接变红。
                'KB_DOCTOR_LAST': os.path.join(tmp, 'e2e-last.json')})
    py = os.path.join(ROOT, 'venv', 'bin', 'python')
    p = subprocess.run([py, os.path.join(ROOT, 'doctor.py'), '--brief'],
                       capture_output=True, text=True, timeout=180, env=env, cwd=ROOT)
    brief_line = [ln for ln in p.stdout.splitlines() if ln.startswith('✓ ')]
    check('[10] --brief 不打通过项', brief_line == [], brief_line[:3])
    check('[10b] --brief 仍给结论',
          any(ln.startswith('结论:') for ln in p.stdout.splitlines()), p.stdout[-200:])
    check('[10c] 有 FAIL 时退出码 1', p.returncode == 1, p.returncode)
    e2e = read(os.path.join(tmp, 'e2e.log'))
    check('[10d] --brief 真把 FAIL 记进台账', 'FAIL' in e2e and '[新增]' in e2e, e2e[:200])
    last = json.load(open(os.path.join(tmp, 'e2e-last.json'), encoding='utf-8'))
    _fails = [i for i in (last.get('items') or []) if i.get('level') == 'FAIL']
    check('[10e] --brief 写出结论文件（含假 FAIL）',
          last.get('verdict') == 'fail' and len(_fails) == 4,
          '%s / FAIL %d 项：%s' % (last.get('verdict'), len(_fails),
                                 [i.get('name') for i in (last.get('items') or [])]))

    # ---- 11. 不带 --brief 时只读，不写台账 ----
    p2 = subprocess.run([py, os.path.join(ROOT, 'doctor.py')],
                        capture_output=True, text=True, timeout=180, env=env, cwd=ROOT)
    check('[11] 默认模式仍打完整清单',
          any(ln.startswith('✓ ') for ln in p2.stdout.splitlines()), p2.stdout[:120])
    check('[11b] 默认模式不碰台账（只读原则）',
          read(os.path.join(tmp, 'e2e.log')) == e2e, '台账被默认模式改了')
    check('[11c] 默认模式也不碰结论文件（只读原则）',
          json.load(open(os.path.join(tmp, 'e2e-last.json'), encoding='utf-8')) == last,
          '结论文件被默认模式改了')

    # ---- 12. 网页读的那份结论（tools/doctor_report.py）----
    from tools import doctor_report
    good = os.path.join(tmp, 'doctor_last.json')
    with open(good, 'w', encoding='utf-8') as f:
        json.dump({'at': T0, 'ts': '2026-12-01 08:00:00', 'verdict': 'warn',
                   'total': 24, 'counts': {'ok': 20, 'info': 3, 'warn': 1},
                   'items': [{'level': 'WARN', 'name': '定时链路', 'detail': '1/16 条没动静'}]},
                  f, ensure_ascii=False)
    r = doctor_report.read(path=good, now=T0 + 60)
    check('[12] 读得到时如实给出结论', r['ok'] and r['verdict'] == 'warn'
          and r['items'][0]['name'] == '定时链路' and r['stale'] is False, r)
    r = doctor_report.read(path=good, now=T0 + 3 * 3600, stale_s=7200)
    check('[12b] 超过 2 小时没更新判停摆', r['stale'] is True and '没更新' in r['hint'], r)
    r = doctor_report.read(path=os.path.join(tmp, 'nope.json'), now=T0)
    check('[12c] 文件不存在说「还没跑过」，不说正常', r['missing'] is True
          and r['verdict'] == 'unknown' and r['ok'] is False, r)
    bad = os.path.join(tmp, 'broken.json')
    with open(bad, 'w', encoding='utf-8') as f:
        f.write('{不是 json')
    r = doctor_report.read(path=bad, now=T0)
    check('[12d] 坏文件判「读不出来」，不冒充正常', r['ok'] is False and '读不出来' in r['hint'], r)

    # ---- 13. 版本库心跳（tools/repo_health.py）：存档脚本挂了工作区反而是干净的 ----
    from tools import repo_health
    check('[13] 3 小时没提交 → 判存档停摆', repo_health.stale(3.5, limit_h=3) is True)
    check('[13b] 半小时前刚提交 → 正常', repo_health.stale(0.5, limit_h=3) is False)
    check('[13c] 取不到提交时间不算异常（不误报）', repo_health.stale(None) is False)
    check('[13d] 提示里点明是谁的问题',
          'kb_snapshot' in repo_health.describe(5.0, limit_h=3), repo_health.describe(5.0, 3))
    check('[13e] 快照心跳新鲜 → 干净仓库不算停摆',
          repo_health.stale(3.5, limit_h=3, heartbeat_age_min=5) is False)
    check('[13f] 快照心跳也过期 → 仍判停摆',
          repo_health.stale(3.5, limit_h=3, heartbeat_age_min=180) is True)

    shutil.rmtree(tmp, ignore_errors=True)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    if FAILED:
        print('失败: ' + ', '.join(FAILED))
        return 1
    print('ALL PASS')
    return 0


sys.exit(main())
