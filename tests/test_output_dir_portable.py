#!/usr/bin/env python3
"""tests/test_output_dir_portable.py — 交付目录换机器要能降级（S-95）。

用户 2026-12-12 的原话：
    「这是在这台机器上，你是输出到 vol2/1000，然后下面什么输出文件……
      要别人的机器上，这个可能还得改一下，别人不一定有 vol2 啊。」

以前 `config.EXPORT_DIR` 写死 `/vol2/1000/输出文件/知识中枢输出文件`：本机飞牛能用，
装到群晖（`/volume1`）或普通 Linux（`/mnt/xxx`）上就是一个谁都写不进去的路径，
智能体每次写文件都会报错。现在按四级解析：

    ① 环境变量 RAG_OUTPUT_DIR / RAG_EXPORT_DIR
    ② 用户自己选过的路径（data/config/output_dir.txt，tools/output_dir.py set）
    ③ 自动探测共享盘 /vol<N>/<uid>/输出文件/知识中枢输出文件
    ④ 随程序走 <BASE>/exports（任何机器都写得进去）

跑法：
    ./venv/bin/python tests/test_output_dir_portable.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import config                                        # noqa: E402

OK = 0
FAIL = 0


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}  {detail}')


def eq(name, got, want):
    check(name, got == want, f'期望 {want!r} 实际 {got!r}')


def main() -> int:
    global OK, FAIL
    tmp = tempfile.mkdtemp(prefix='kb_outdir_port_')
    saved_file = config.OUTPUT_DIR_FILE
    real_home = config.OUTPUT_DIR_FILE
    try:
        config.OUTPUT_DIR_FILE = os.path.join(tmp, 'config', 'output_dir.txt')

        print('\n== 1. 本机（飞牛）：认出共享盘 ==')
        d, src = config.resolve_output_dir(env={})
        check('解析出一个绝对路径', os.path.isabs(d), d)
        check('来源能说清楚是谁定的', bool(src), src)
        check('本机落在共享盘上（不是应用目录）', not d.startswith(config.BASE + os.sep), d)
        eq('和 EXPORT_DIR 是同一个', config.EXPORT_DIR, d)

        print('\n== 2. 换到没有 /vol2 的机器：降级到随程序目录 ==')
        d, src = config.resolve_output_dir(
            env={}, choices=['/vol9/1000/输出文件/知识中枢输出文件'],
            isdir=lambda p: False)
        eq('落 <BASE>/exports', d, os.path.join(config.BASE, 'exports'))
        check('来源如实说没找到共享盘', '未找到共享盘' in src, src)
        check('落点可写', os.access(config.BASE, os.W_OK), config.BASE)

        print('\n== 3. 别的布局（群晖 /volume1、普通 Linux /mnt）==')
        d, src = config.resolve_output_dir(
            env={}, choices=['/vol9/1000/输出文件/知识中枢输出文件'],
            isdir=lambda p: p == '/vol9/1000/输出文件')
        eq('有共享盘就用共享盘', d, '/vol9/1000/输出文件/知识中枢输出文件')
        check('来源=自动探测', '探测' in src, src)

        print('\n== 4. 管理员显式指定：环境变量优先 ==')
        d, src = config.resolve_output_dir(env={'RAG_OUTPUT_DIR': '/mnt/data/输出'})
        eq('RAG_OUTPUT_DIR 生效', d, '/mnt/data/输出')
        d, src = config.resolve_output_dir(env={'RAG_EXPORT_DIR': '/mnt/old/导出'})
        eq('旧的 RAG_EXPORT_DIR 仍然认（测试/试跑在用）', d, '/mnt/old/导出')

        print('\n== 5. 用户自己选过的路径，重启后仍然生效 ==')
        chosen = os.path.join(tmp, '共享', '交付')
        eq('set_output_dir 返回真实路径', config.set_output_dir(chosen), os.path.abspath(chosen))
        check('目录被建出来', os.path.isdir(chosen), chosen)
        check('配置文件写下', os.path.isfile(config.OUTPUT_DIR_FILE))
        d, src = config.resolve_output_dir(env={})
        eq('下次启动按用户选的（压过自动探测）', d, os.path.abspath(chosen))
        check('来源指向配置文件', 'output_dir.txt' in src, src)

        print('\n== 6. 选到写不了的目录：当场报错，不留半截 ==')
        try:
            config.set_output_dir('/proc/不许写')
            check('不可写目录当场报错', False, '没报错')
        except Exception:
            check('不可写目录当场报错', True)
        d, _ = config.resolve_output_dir(env={})
        eq('报错后配置没被改坏', d, os.path.abspath(chosen))

        print('\n== 7. 命令行走一遍（装完机器就是跑它）==')
        from tools import output_dir as OD
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = OD.main(['show'])
        out = buf.getvalue()
        eq('show 退出码 0', rc, 0)
        check('show 报出目录', config.EXPORT_DIR in out, out)
        check('show 报出来源', '来源' in out, out)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = OD.main(['check'])
        eq('check 退出码 0', rc, 0)
        check('check 真的写了一次探针', '探针' in buf.getvalue(), buf.getvalue())
    finally:
        config.OUTPUT_DIR_FILE = saved_file
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'\n{"PASS" if FAIL == 0 else "FAIL"}: {OK} 通过 / {FAIL} 失败')
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
