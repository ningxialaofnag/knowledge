#!/usr/bin/env python3
"""2026-12-12 审计修掉的四处回归点。

1) `bulk_ingest.release_paddle()` 不能弹 sys.modules —— 弹完再 get_ocr() 必炸
   `No module named 'paddle.base.libpaddle.pir'`，等于「释放内存」把本进程之后的
   OCR 全判死（扫描件返回空串 → 知识页「内容不足」）。
2) `ocr_engine._ocr_budget()` 按页给 OCR 超时：固定 180 秒对 30~40 页扫描件必然不够。
3) `night_worker.PAGE_RETRY_S` 存在：知识页搁置必须能到期复查，不能永久判死。
4) `doc_pipeline` 不再把「markitdown 失败」当 INFO 刷屏（.doc 随后由 catdoc 解析成功）。

跑法：./venv/bin/python tests/test_audit_1212.py
"""
from __future__ import annotations

import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    print('\n== [1] release_paddle 只丢实例，不弹 sys.modules ==')
    import bulk_ingest as bi

    fake = [types.ModuleType('paddle'),
            types.ModuleType('paddle.base'),
            types.ModuleType('paddleocr'),
            types.ModuleType('paddlex')]
    for m in fake:
        sys.modules[m.__name__] = m
    released = {'n': 0}

    def fake_release():
        released['n'] += 1

    import ocr_engine
    saved = ocr_engine.release_ocr
    ocr_engine.release_ocr = fake_release
    try:
        bi.release_paddle()
    finally:
        ocr_engine.release_ocr = saved
    present = [m.__name__ in sys.modules for m in fake]
    for m in fake:
        sys.modules.pop(m.__name__, None)
    check('调了 ocr_engine.release_ocr()', released['n'] == 1, released)
    check('没有弹掉 paddle 模块', all(present), present)
    # 真正的断言在源码里：release_paddle 不得再调 reset_paddle()
    src = open(os.path.join(ROOT, 'bulk_ingest.py'), encoding='utf-8').read()
    seg = src[src.find('def release_paddle'):]
    seg = seg[:seg.find('\ndef ', 10)]
    check('release_paddle 里没有 reset_paddle()', 'reset_paddle()' not in seg, seg[:120])

    print('\n== [2] OCR 超时按页放宽 ==')
    saved_env = {k: os.environ.get(k) for k in
                 ('RAG_OCR_TIMEOUT', 'RAG_OCR_PER_PAGE', 'RAG_OCR_TIMEOUT_MAX')}
    try:
        for k in saved_env:
            os.environ.pop(k, None)
        check('40 页 > 180 秒（原固定值）', ocr_engine._ocr_budget(40) > 180,
              ocr_engine._ocr_budget(40))
        check('30 页扫描件能跑满（>= 900 秒）', ocr_engine._ocr_budget(30) >= 900,
              ocr_engine._ocr_budget(30))
        check('5 页仍是 180 秒起步', ocr_engine._ocr_budget(5) == 180,
              ocr_engine._ocr_budget(5))
        check('有 1200 秒上限', ocr_engine._ocr_budget(5000) <= 1200,
              ocr_engine._ocr_budget(5000))
        os.environ['RAG_OCR_TIMEOUT'] = '0'
        check('RAG_OCR_TIMEOUT=0 表示不限时', ocr_engine._ocr_budget(40) == 0)
        os.environ.pop('RAG_OCR_TIMEOUT')
    finally:
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    print('\n== [3] 知识页搁置会到期复查 ==')
    import night_worker
    check('PAGE_RETRY_S 已定义且 > 0', getattr(night_worker, 'PAGE_RETRY_S', 0) > 0,
          getattr(night_worker, 'PAGE_RETRY_S', None))
    check('默认一周（604800 秒）', getattr(night_worker, 'PAGE_RETRY_S', 0) == 7 * 86400,
          getattr(night_worker, 'PAGE_RETRY_S', None))
    src = open(os.path.join(ROOT, 'night_worker.py'), encoding='utf-8').read()
    check('搁置判断带时间戳（page_fail_at）', 'page_fail_at' in src)
    check('补成功的会清掉搁置记录', '_failed_now' in src)

    print('\n== [4] .doc 解析日志不再刷屏 ==')
    dsrc = open(os.path.join(ROOT, 'doc_pipeline.py'), encoding='utf-8').read()
    check('不再把 markitdown 异常当 INFO 记', "ru.log.info('markitdown 失败" not in dsrc)
    check('只在真没正文时记一条「解析不出正文」', '解析不出正文' in dsrc)
    import doc_pipeline
    check('convert_to_md 仍可调用', callable(doc_pipeline.convert_to_md))

    print('\n== [5] 白天不跑 OCR 的「内容不足」不能记成搁置 ==')
    import graph_tools as gt
    import knot
    calls = []

    def fake_gen_page(p):
        raise ValueError('内容不足')

    saved_gp = knot.gen_page
    knot.gen_page = fake_gen_page
    try:
        made, failed, stopped = gt.ensure_pages(['/tmp/scan.pdf'], allow_ocr=False,
                                                on_fail=lambda p: calls.append(p))
    finally:
        knot.gen_page = saved_gp
    check('没记成失败', (made, failed) == (0, 0), (made, failed))
    check('没回调 on_fail（不累加搁置次数）', calls == [], calls)

    print('\n== [6] 看护闭环：doctor 的定时链路表 + dsh_guard 无授权时的自愈 ==')
    # 6a：/etc/cron.d/trim-kb 有 19 条链路，2026-12-12 之前体检只查 3 条。表必须够宽。
    doc = open(os.path.join(ROOT, 'doctor.py'), encoding='utf-8').read()
    check('doctor 里有定时链路表', '_CRON_WATCH' in doc)
    import re as _re
    block = doc[doc.index('_CRON_WATCH = ('):]
    block = block[:block.index('\n)')]
    rows = _re.findall(r"^\s*\('([^']+)',\s*(.+?),\s*(\d+),\s*'([^']+)'\),?\s*$", block, _re.M)
    check('链路条数 >= 15（覆盖 cron 的绝大多数）', len(rows) >= 15, len(rows))
    check('每条心跳路径都指向某个 logs/ 目录',
          all('LOGS' in r[1] or "'logs'" in r[1] for r in rows),
          [r[1] for r in rows if not ('LOGS' in r[1] or "'logs'" in r[1])])
    check('阈值都给了分钟数（不是 0/空）', all(int(r[2]) > 0 for r in rows))

    # 6a-2：cron 模板必须保留「根 doctor --brief」——系统体检卡片读的就是它写的
    # data/doctor_last.json；2026-12-20 切新壳后模板漏了这行，卡片会停在切换时刻。
    # 同时保留新壳 doctor 的健康日志。模板是重锚唯一来源，必须两边都在。
    anc = open(os.path.join(ROOT, 'deploy', 'reanchor.py'), encoding='utf-8').read()
    check('cron 模板保留根 doctor --brief（体检卡片数据源）',
          'doctor.py --brief > /tmp/kb_doctor.out' in anc)
    check('cron 模板排新壳 doctor', 'kb-next/scripts/doctor.py --brief' in anc)

    # 6b：dsh_guard 的 systemctl restart 在 cron 里必被 polkit 拒（15:24 实测
    #     Interactive authentication required）。必须退化成 TERM 主进程 + 等 systemd 重建，
    #     否则「进程活着但事件循环卡住」这一类根本没救。用假 systemctl 端到端验。
    import subprocess
    import tempfile
    import time

    tmp = tempfile.mkdtemp(prefix='dsguard_')
    victim = subprocess.Popen(['sleep', '300'])
    try:
        fakebin = os.path.join(tmp, 'bin')
        os.makedirs(fakebin)
        sctl = os.path.join(fakebin, 'systemctl')
        with open(sctl, 'w', encoding='utf-8') as f:
            f.write('#!/bin/bash\n'
                    'case "$1" in\n'
                    '  show) echo %d; exit 0;;\n'
                    '  restart) echo "Interactive authentication required." >&2; exit 1;;\n'
                    '  *) exit 0;;\n'
                    'esac\n' % victim.pid)
        os.chmod(sctl, 0o755)
        # 2026-12-18 修（S-173）：dsh_guard 改成 `sudo -n systemctl restart`。
        # 测试里必须有假 sudo，否则 sudo 会用 secure_path 调真实 systemctl 去重启
        # 宿主机上的 dsh-web；假 sudo 把 `-n` 去掉后走 PATH 里的假 systemctl。
        sudo_sh = os.path.join(fakebin, 'sudo')
        with open(sudo_sh, 'w', encoding='utf-8') as f:
            f.write('#!/bin/bash\n'
                    '[ "$1" = "-n" ] && shift\n'
                    'exec "$@"\n')
        os.chmod(sudo_sh, 0o755)
        # macOS 没有 flock（dsh_guard 是 NAS 脚本）；本地跑回归时给个直通的假 flock，
        # 否则脚本在单实例锁那一行就退出、日志不会产生。
        import shutil as _shutil
        if not _shutil.which('flock'):
            fl = os.path.join(fakebin, 'flock')
            with open(fl, 'w', encoding='utf-8') as f:
                f.write('#!/bin/bash\nexit 0\n')
            os.chmod(fl, 0o755)
        env = dict(os.environ)
        env['PATH'] = fakebin + os.pathsep + env['PATH']
        env['DSH_PROBE_URL'] = 'http://127.0.0.1:39999/'
        env['WB_PROBE_URL'] = 'http://127.0.0.1:39998/'
        env['KB_PROBE_URL'] = 'http://127.0.0.1:39997/'
        env['DSH_GUARD_TIMEOUT'] = '1'
        env['DSH_GUARD_FAILS'] = '1'
        env['DSH_GUARD_LOG'] = os.path.join(tmp, 'guard.log')
        env['DSH_GUARD_STATE'] = os.path.join(tmp, 'state')
        env['DSH_GUARD_EV'] = os.path.join(tmp, 'ev.log')
        subprocess.run(['bash', os.path.join(ROOT, 'scripts', 'dsh_guard.sh')],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=180)
        log = open(os.path.join(tmp, 'guard.log'), encoding='utf-8', errors='replace').read()
        check('先试了 sudo -n systemctl restart', '[RESTART] sudo -n systemctl restart dsh-web' in log, log[-400:])
        check('被拒后改发 TERM（不再只记一句 ERROR）', '改发 TERM' in log, log[-400:])
        time.sleep(2)
        check('目标进程真的被 TERM 掉（systemd 才有机会按 Restart=always 重建）',
              victim.poll() is not None, 'poll=%r' % victim.poll())
    finally:
        if victim.poll() is None:
            victim.kill()

    print()
    if FAILS:
        print('FAILED %d: %s' % (len(FAILS), FAILS))
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
