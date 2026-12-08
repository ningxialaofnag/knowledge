#!/usr/bin/env python3
"""tests/test_t41_ports.py — 换端口/换目录装上还能跑（T4.1 的「装完不改代码能跑」）

2026-12-05（T4.1 预演）发现：install.sh 明明有 `--port`，写进 .env 也导出了，
**但只有那一次安装进程看得见**。之后 cron 里的 start.sh / health_guard.sh
不读 .env，重启后按 8765 探活、按 8766 拉 API；run_app.sh 更是把端口赋给了一个
没 export 的 shell 变量，app.py 自己仍然读默认 8765。

后果不是「端口不对」，是「服务起来了但所有人找不到它」：
  · 守护每 2 分钟探 8765 失败 → 认为挂了 → 反复 run_app.sh（而它也在 8765 上等）
  · accept.sh 查 8765 → 报「主站没起来」，用户以为装坏了
  · kb.sh search 打 8766 → 连到本机别的服务或直接拒绝

这一组钉住三件事：
    1. env.sh 是唯一配置源：读 .env、导出端口，其余脚本都 source 它
    2. 运行时脚本里不许再出现写死的 127.0.0.1:8765/8766（注释除外）
    3. kb_kill_local 只认本目录的进程 —— 同机两份安装互不误杀
       （按命令行 pkill 会把别人那份一起杀掉，预演时实测）

跑法：./venv/bin/python tests/test_t41_ports.py
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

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


# 运行时脚本：装到别人机器上真正会跑的那批
RUNTIME = ['env.sh', 'start.sh', 'health_guard.sh', 'run_app.sh', 'restart_app.sh',
           'kb.sh', 'deploy/accept.sh', 'deploy/install.sh', 'channels/channel.sh']


def read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return f.read()


def code_lines(text):
    """去掉注释行（# 开头）与行尾注释里的说明文字，只留真正会执行的代码。"""
    out = []
    for line in text.splitlines():
        s = line.split('#', 1)[0] if not line.lstrip().startswith('#') else ''
        out.append(s)
    return '\n'.join(out)


def main():
    print('== 1. env.sh 是唯一配置源 ==')
    env = read('env.sh')
    check('env.sh 读入 .env', '. "$KB_ROOT/.env"' in env or "$KB_ROOT/.env" in env)
    check('env.sh 用 set -a 导出（子进程 python 才看得到）',
          re.search(r'set -a\s*\n.*?\.\s+"?\$KB_ROOT/\.env"?', env, re.S) is not None)
    for key in ('RAG_PORT', 'RAG_API_PORT', 'RAG_HOST', 'KB_WEB_URL', 'KB_API_URL'):
        check(f'env.sh 导出 {key}', re.search(rf'export {key}=', env) is not None)
    check('KB_DATA_DIR 跟随 RAG_DATA_DIR（别处不改数据目录也生效）',
          '${RAG_DATA_DIR:-$KB_ROOT/data}' in env)

    print('== 2. 运行时脚本都 source env.sh ==')
    for rel in RUNTIME:
        if rel == 'env.sh':
            continue
        text = read(rel)
        if rel == 'deploy/install.sh':
            # 安装时 .env 还不存在，它自己生成 .env 并读入；之后才轮到 env.sh 接手
            check('deploy/install.sh 读入自己写的 .env',
                  re.search(r'set -a\s*\n.*?\.\s+\.?/?\.env', text, re.S) is not None,
                  'install.sh 生成的端口必须导给 start/run_app，否则装完就在默认端口上')
            check('deploy/install.sh 生成 .env', 'cat > .env' in text)
            continue
        check(f'{rel} 加载 env.sh', 'env.sh' in text, '没有 source，端口/路径会退回硬编码默认值')

    print('== 3. 不许再写死探活/调用地址 ==')
    for rel in RUNTIME:
        if rel == 'env.sh':
            continue
        code = code_lines(read(rel))
        hits = re.findall(r'127\.0\.0\.1:876[5-7]', code)
        check(f'{rel} 无写死端口', not hits, f'还有 {hits[:3]}')

    print('== 3b. python 侧同样不许写死（第 21 轮补：换端口只修了 shell 那一半）==')
    PY_RUNTIME = ['doctor.py', 'stability.py', 'kb_search.py', 'kb_collect.py', 'monitor_state.py',
                  'mcp_kb_server.py', 'tools/incident.py', 'channels/watchdog.py',
                  'scripts/chat_probe.py']
    check('有 kb_env.py（python 侧的配置口径）', os.path.isfile(os.path.join(ROOT, 'kb_env.py')))
    for rel in PY_RUNTIME:
        if not os.path.exists(os.path.join(ROOT, rel)):
            continue
        text = read(rel)
        code = '\n'.join(l.split('#')[0] for l in text.splitlines())
        hits = re.findall(r'127\.0\.0\.1:876[5-7]', code)
        check(f'{rel} 无写死端口', not hits, f'还有 {hits[:3]}')
        check(f'{rel} 用 kb_env 取地址', 'kb_env' in text)
        check(f'{rel} 语法可解析',
              subprocess.run([sys.executable, '-c', 'import py_compile,sys;'
                              'py_compile.compile(sys.argv[1], doraise=True)',
                              os.path.join(ROOT, rel)], capture_output=True).returncode == 0)
    r = subprocess.run([sys.executable, '-c',
                        'import kb_env;print(kb_env.web_base(), kb_env.api_base())'],
                       cwd=ROOT, capture_output=True, text=True, timeout=30,
                       env={**os.environ, 'RAG_PORT': '19999', 'RAG_API_PORT': '19998'})
    check('kb_env 跟随导出的端口', r.stdout.strip() == 'http://127.0.0.1:19999 http://127.0.0.1:19998',
          r.stdout + r.stderr)
    tmp_p = tempfile.mkdtemp(prefix='kb-envtest-')
    try:
        shutil.copy(os.path.join(ROOT, 'kb_env.py'), os.path.join(tmp_p, 'kb_env.py'))
        with open(os.path.join(tmp_p, '.env'), 'w', encoding='utf-8') as f:
            f.write('RAG_PORT=18888\nRAG_API_PORT=18889\nRAG_DATA_DIR=/tmp/kbd\n')
        env2 = {k: v for k, v in os.environ.items()
                if k not in ('RAG_PORT', 'RAG_API_PORT', 'RAG_DATA_DIR', 'KB_ENV_FILE')}
        r = subprocess.run([sys.executable, '-c',
                            'import kb_env;print(kb_env.web_base(), kb_env.api_base(), kb_env.data_dir())'],
                           cwd=tmp_p, capture_output=True, text=True, timeout=30, env=env2)
        check('kb_env 自己会读 .env（cron 里没 source env.sh 也对）',
              r.stdout.strip() == 'http://127.0.0.1:18888 http://127.0.0.1:18889 /tmp/kbd',
              r.stdout + r.stderr)
    finally:
        shutil.rmtree(tmp_p, ignore_errors=True)

    print('== 4. 端口真的会传给 app.py / api_server.py ==')
    run_app = read('run_app.sh')
    check('run_app.sh export RAG_PORT（config.py 只读环境变量）',
          re.search(r'^export RAG_PORT=', run_app, re.M) is not None)
    start = read('start.sh')
    check('start.sh 用 KB_API_URL 探 API', '${KB_API_URL}/health' in start)
    check('start.sh 用 KB_WEB_URL 探主站', '"${KB_WEB_URL}"' in start)
    guard = read('health_guard.sh')
    check('health_guard.sh 的 API 探活走 RAG_API_PORT', 'KB_API_URL' in guard)
    check('health_guard.sh 探活地址跟随 KB_WEB_URL', 'KB_WEB_URL' in guard)
    check('health_guard.sh 不再写死 /vol2 作为磁盘挂载点',
          'df /vol2' not in code_lines(guard))
    kbsh = read('kb.sh')
    check('kb.sh 的检索地址走 $API', '$API/api/search' in kbsh and '127.0.0.1:8766' not in code_lines(kbsh))

    print('== 5. 只杀本目录的进程（同机两份安装互不误杀）==')
    check('env.sh 定义了 kb_kill_local', 'kb_kill_local()' in env)
    for rel, name in (('start.sh', 'api_server.py'), ('health_guard.sh', 'api_server.py'),
                      ('run_app.sh', 'app.py')):
        code = code_lines(read(rel))
        check(f'{rel} 不再按命令行 pkill {name}', f'pkill -f "venv/bin/python {name}"' not in code)
        check(f'{rel} 调 kb_kill_local {name}', f'kb_kill_local {name}' in code)

    print('== 6. 实测：.env 里的端口能被 env.sh 读出来 ==')
    tmp = tempfile.mkdtemp(prefix='kb-port-test-')
    try:
        shutil.copy(os.path.join(ROOT, 'env.sh'), os.path.join(tmp, 'env.sh'))
        with open(os.path.join(tmp, '.env'), 'w', encoding='utf-8') as f:
            f.write('RAG_HOST=0.0.0.0\n'
                    'RAG_PORT=18765\n'
                    'RAG_API_PORT=18766\n'
                    f'RAG_DATA_DIR={tmp}/data\n'
                    'RAG_AUTH_PASS=abc123\n')
        out = subprocess.run(
            ['bash', '-c', '. ./env.sh && '
                           'echo "$RAG_PORT|$RAG_API_PORT|$KB_DATA_DIR|$KB_WEB_URL|$KB_API_URL"'],
            cwd=tmp, capture_output=True, text=True, timeout=30)
        parts = (out.stdout.strip().split('|') + [''] * 5)[:5]
        check('.env 的 RAG_PORT 生效', parts[0] == '18765', out.stdout + out.stderr)
        check('.env 的 RAG_API_PORT 生效', parts[1] == '18766', out.stdout + out.stderr)
        check('数据目录跟随 .env', parts[2].endswith('/data') and tmp in parts[2], parts[2])
        check('探活 URL 用新端口', parts[3] == 'http://127.0.0.1:18765/health', parts[3])
        check('API URL 用新端口', parts[4] == 'http://127.0.0.1:18766', parts[4])

        # cron 那行是 /bin/sh 执行的（本机 /bin/sh → dash），env.sh 必须在那也只是
        # 「变量赋值」的 shell 里读得对，否则台账会采到别的数据目录去（ADR-60）。
        sh = shutil.which('sh')
        if sh:
            out_sh = subprocess.run([sh, '-c', '. ./env.sh && echo "$KB_DATA_DIR"'],
                                    cwd=tmp, capture_output=True, text=True, timeout=30)
            check('POSIX sh 下 env.sh 也认得自己的目录',
                  out_sh.stdout.strip() == f'{tmp}/data', out_sh.stdout + out_sh.stderr)
        cron = read('deploy/cron.sh')
        check('台账的 cron 行先读 env.sh（否则自定义数据目录采不到）',
              '. ./env.sh' in cron and 'stability.py --sample' in cron)

        print('== 7. 实测：kb_kill_local 不误杀别人那份 ==')
        def spawn_other(cwd):
            # argv 里带「venv/bin/python app.py」，模拟同机另一份安装的进程
            return subprocess.Popen(
                ['bash', '-c', 'exec -a "venv/bin/python app.py" sleep 60'],
                cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        other_dir = tempfile.mkdtemp(prefix='kb-other-install-')
        other = spawn_other(other_dir)
        mine = spawn_other(tmp)
        try:
            time.sleep(0.5)
            killed = subprocess.run(
                ['bash', '-c', '. ./env.sh && kb_kill_local app.py'],
                cwd=tmp, capture_output=True, text=True, timeout=30)
            time.sleep(1.0)
            check('另一份安装的进程活着', other.poll() is None,
                  f'kb_kill_local 输出 {killed.stdout.strip()!r}')
            check('本目录的进程被杀掉', mine.poll() is not None)
        finally:
            for p in (other, mine):
                if p.poll() is None:
                    p.kill()
            shutil.rmtree(other_dir, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print('== 8. 慢机器上 API 冷启动不能被当成「挂了」反复重启 ==')
    # 原来的守护：探一次失败 → kill → 起 → 睡 12 秒 → 再探一次。比本机慢的
    # NAS 上 12 秒不够加载完，于是每轮都杀掉正在加载的 API 再起一个。
    tmp2 = tempfile.mkdtemp(prefix='kb-api-guard-')
    sleeper = None
    try:
        for f in ('health_guard.sh', 'env.sh', 'guard_lock_info.py'):
            shutil.copy(os.path.join(ROOT, f), os.path.join(tmp2, f))
        os.makedirs(os.path.join(tmp2, 'logs'), exist_ok=True)
        sleeper = subprocess.Popen(['sleep', '30'])
        with open(os.path.join(tmp2, 'api.pid'), 'w') as fh:
            fh.write(str(sleeper.pid))
        marker = os.path.join(tmp2, 'restarted')
        logf = os.path.join(tmp2, 'guard.log')
        env = dict(os.environ)
        env.update({
            'KB_API_URL': 'http://127.0.0.1:9',      # 一定探不通
            'RAG_API_PIDFILE': os.path.join(tmp2, 'api.pid'),
            'RAG_GUARD_API_CMD': f'touch {marker}',
            'RAG_GUARD_ONLY_API': '1',
            'RAG_GUARD_LOG': logf,
            'RAG_GUARD_LOCK': os.path.join(tmp2, 'guard.lock'),
            'KB_DATA_DIR': os.path.join(tmp2, 'data'),
        })
        r = subprocess.run(['bash', os.path.join(tmp2, 'health_guard.sh')],
                           cwd=tmp2, env=env, capture_output=True, text=True, timeout=120)
        text = open(logf).read() if os.path.exists(logf) else ''
        check('API 刚起（<180s）时只告警、不重启',
              ('还在启动' in text) and not os.path.exists(marker),
              f'rc={r.returncode} log={text[-200:]}')
        check('重启后不再赌 12 秒，而是轮询到 90 秒',
              'seq 1 45' in read('health_guard.sh'))
        check('api_server.py 会写下自己的 pid', 'api.pid' in read('api_server.py'))
    finally:
        if sleeper and sleeper.poll() is None:
            sleeper.kill()
        shutil.rmtree(tmp2, ignore_errors=True)

    print()
    print(f'通过 {OK} / 失败 {FAIL}')
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
