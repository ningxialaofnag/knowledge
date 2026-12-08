#!/usr/bin/env python3
"""tests/test_t47_ocr_env.py — OCR 被「环境」打死的回归测试（ADR-64）。

事故（2026-12-05）
------------------
cron 起入库守护时 HOME 取自 passwd = `/home/trim.openclaw`，这台机器上没有这个
目录。paddle 于是退到 `/tmp/.cache/paddle`（root 建的空壳，服务账号写不进去）：

    PermissionError: [Errno 13] Permission denied: '/tmp/.cache/paddle'

第一次 OCR 就撞上它，**失败的 import 把 paddle 留成半初始化状态**，此后同进程
每次重试都是

    No module named 'paddle.base.libpaddle.pir'; 'paddle.base.libpaddle' is not a package

队列 532 份一份都过不去、每 15 分钟再来一遍；其中 32 份还因为是 PermissionError
（不在引擎错误名单里）被写进了「永久失败」清单——环境问题把文件判了死刑。

这个测试守四件事：
    1. `paddle_boot.py` 在坏 HOME 下也能把缓存钉到可写位置，并且**真能 import paddle**；
    2. 对照组：没有 paddle_boot 时同样的环境确实会失败（证明这条测试有牙，不是摆设）；
    3. `env.sh` source 之后 HOME / PADDLE_HOME / PADDLE_PDX_CACHE_HOME 都可写、
       且不再指向 /tmp/.cache；
    4. 缓存/Home 类 PermissionError 被归为「引擎异常」（重试），文件自身权限问题
       不被误判成引擎异常（否则那份文件会无限重试）。

跑法：
    ./venv/bin/python tests/test_t47_ocr_env.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, 'venv', 'bin', 'python')

OK = 0
FAIL = 0
SKIP = 0


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}' + (f'\n       {detail}' if detail else ''))


def skip(name, why):
    global SKIP
    SKIP += 1
    print(f'  skip {name} —— {why}')


def run(code, home=None, extra_env=None, timeout=240):
    """用干净环境跑一段 python，模拟 cron（只有最小变量）。"""
    env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}
    if home is not None:
        env['HOME'] = home
    if extra_env:
        env.update(extra_env)
    p = subprocess.run([PY, '-c', code], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr)


BAD_HOME = '/home/trim.openclaw'          # 本机 passwd 里的 HOME，实际不存在
if os.path.isdir(BAD_HOME):
    BAD_HOME = '/nonexistent/kb-test-home'


def main() -> int:
    print('[1] 坏 HOME 下 import paddle：对照组（不加载 paddle_boot）')
    rc, out = run('import paddle; print("imported", paddle.__version__)', home=BAD_HOME)
    tail = out.strip().splitlines()[-1] if out.strip() else ''
    if rc == 0:
        skip('没有 paddle_boot 时应当失败',
             '/tmp/.cache/paddle 现在可写了，这条对照失去意义（环境已被人改过）')
    else:
        check('坏 HOME + 默认缓存 → import paddle 确实失败（事故可复现）',
              'Permission' in out or 'libpaddle' in out, tail)

    print('[2] 坏 HOME 下加载 paddle_boot：缓存必须可写')
    code = (
        'import os, json, paddle_boot\n'
        'print(json.dumps({"home": os.environ.get("HOME"),\n'
        '                  "paddle_home": os.environ.get("PADDLE_HOME"),\n'
        '                  "paddlex": os.environ.get("PADDLE_PDX_CACHE_HOME")}))'
    )
    rc, out = run(code, home=BAD_HOME)
    info = {}
    if rc == 0:
        try:
            info = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            info = {}
    check('paddle_boot 能加载并给出路径', rc == 0 and bool(info), out.strip()[-300:])
    home = info.get('home') or ''
    cache = info.get('paddle_home') or ''
    pdx = info.get('paddlex') or ''
    check('HOME 被换成一个真实存在且可写的目录',
          bool(home) and os.path.isdir(home) and os.access(home, os.W_OK), home)
    check('PADDLE_HOME 存在且可写',
          bool(cache) and os.path.isdir(cache) and os.access(cache, os.W_OK), cache)
    check('PADDLE_PDX_CACHE_HOME 不再指向 /tmp/.cache',
          bool(pdx) and not pdx.startswith('/tmp/.cache'), pdx)

    print('[3] 坏 HOME 下真能 import paddle 与事故里那个子模块')
    rc, out = run('import paddle_boot, paddle\n'
                  'import paddle.base.libpaddle.pir as pir\n'
                  'print("pir-ok", paddle.__version__, bool(pir))', home=BAD_HOME)
    check('加载 paddle_boot 后 import paddle 成功（回归本体）',
          rc == 0 and 'pir-ok' in out, out.strip()[-300:])
    pir_line = next((ln for ln in out.splitlines() if ln.startswith('pir-ok')), '')
    check('事故里的 paddle.base.libpaddle.pir 也能导入',
          rc == 0 and pir_line.endswith('True'), pir_line or out.strip()[-200:])

    print('[4] env.sh：source 之后三个变量都可写')
    sh = ('source ./env.sh && '
          'python3 -c "import os,json;'
          'print(json.dumps({\'home\':os.environ.get(\'HOME\'),'
          '\'paddle\':os.environ.get(\'PADDLE_HOME\'),'
          '\'pdx\':os.environ.get(\'PADDLE_PDX_CACHE_HOME\')}))"')
    env = {'PATH': '/usr/bin:/bin', 'HOME': BAD_HOME}
    p = subprocess.run(['/bin/bash', '-c', sh], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=60)
    einfo = {}
    if p.returncode == 0:
        try:
            einfo = json.loads(p.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            einfo = {}
    check('env.sh 在坏 HOME 下仍能 source 成功', p.returncode == 0,
          (p.stdout + p.stderr).strip()[-300:])
    ehome, epaddle, epdx = (einfo.get('home') or '', einfo.get('paddle') or '',
                            einfo.get('pdx') or '')
    check('env.sh 导出的 HOME 可写', bool(ehome) and os.access(ehome, os.W_OK), ehome)
    check('env.sh 导出的 PADDLE_HOME 可写',
          bool(epaddle) and os.access(epaddle, os.W_OK), epaddle)
    check('env.sh 导出的 PADDLE_PDX_CACHE_HOME 不是 /tmp/.cache',
          bool(epdx) and not epdx.startswith('/tmp/.cache'), epdx)
    check('env.sh 把 paddlex 模型目录钉在 models/ 下（不进 data/ 备份）',
          epdx.startswith(os.path.join(ROOT, 'models')), epdx)
    om = os.path.join(epdx, 'official_models')
    if os.path.isdir(om):
        check('那下面确实已经有模型（离线也能 OCR）',
              bool(os.listdir(om)), om)
    else:
        skip('那下面已经有模型', '本机这份缓存里还没有 official_models（首次 OCR 会去下载）')
    check('env.sh 里没有写死本机路径',
          '/vol2/' not in open(os.path.join(ROOT, 'env.sh'), encoding='utf-8').read())

    print('[5] 错误分类：环境问题算引擎异常，文件问题不算')
    sys.path.insert(0, ROOT)
    import bulk_ingest as bi  # 顶层没有重依赖，导入很快
    check('缓存目录不可写 → 引擎异常（重试，不判死刑）',
          bi.is_engine_error("PermissionError: [Errno 13] Permission denied: '/tmp/.cache/paddle'"))
    check('半初始化 paddle → 引擎异常',
          bi.is_engine_error("No module named 'paddle.base.libpaddle.pir'; "
                             "'paddle.base.libpaddle' is not a package"))
    check('文件自身权限问题不算引擎异常（不能让一份坏文件无限重试）',
          not bi.is_engine_error("[Errno 13] Permission denied: "
                                 "'/vol2/@appdata/trim.openclaw/rag-stack/sources/a.docx'"))
    check('坏 docx 不算引擎异常', not bi.is_engine_error("Package not found at '/x/a.docx'"))
    check('连击上限已定义（到点退出换进程）', bi.OCR_ENGINE_STREAK_LIMIT >= 2,
          str(bi.OCR_ENGINE_STREAK_LIMIT))
    check('EngineBroken 异常存在', issubclass(bi.EngineBroken, Exception))
    fake = type('Fake', (), {'engine_broken': True, 'overheat': False,
                             'stop_event': type('E', (), {'is_set': lambda self: False})(),
                             'timed_out': False})()
    check('退出状态不会被 finally 里的 finished 盖掉（写 engine_error）',
          bi._final_status(fake) == 'engine_error', bi._final_status(fake))

    print('[6] 启动顺序：paddle_boot 必须先于 config/paddle')
    src = open(os.path.join(ROOT, 'bulk_ingest.py'), encoding='utf-8').read()
    check('bulk_ingest.py 里 import paddle_boot 在 import config 之前',
          0 <= src.find('import paddle_boot') < src.find('import config'))
    osrc = open(os.path.join(ROOT, 'ocr_engine.py'), encoding='utf-8').read()
    check('ocr_engine.py 里 import paddle_boot 在 PaddleOCR 之前',
          0 <= osrc.find('import paddle_boot') < osrc.find('from paddleocr import'))

    print('[7] doctor 在坏 HOME 下不误报、并点出环境性失败')
    env = {'PATH': '/usr/bin:/bin', 'HOME': BAD_HOME}
    p = subprocess.run([PY, os.path.join(ROOT, 'doctor.py'), '--json'],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    rows = {}
    try:
        for row in json.loads(p.stdout):
            rows[row.get('name')] = (row.get('level'), row.get('detail'))
    except (ValueError, TypeError):
        # 兼容单行输出
        try:
            for row in json.loads(p.stdout.strip().splitlines()[-1]):
                rows[row.get('name')] = (row.get('level'), row.get('detail'))
        except (ValueError, IndexError, TypeError):
            pass
    check('doctor 能跑出 JSON', bool(rows), (p.stdout + p.stderr).strip()[-300:])
    lvl, dt = rows.get('HOME 可写', ('MISSING', ''))
    check('坏 HOME 下 doctor 自己先自愈（报 OK 并给出路径）', lvl == 'OK', f'{lvl} {dt}')
    lvl2, dt2 = rows.get('paddle 缓存', ('MISSING', ''))
    check('doctor 报出 paddle 缓存目录', lvl2 in ('OK', 'WARN') and bool(dt2), f'{lvl2} {dt2}')

    print()
    print(f'{OK} 通过 / {FAIL} 失败 / {SKIP} 跳过')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
