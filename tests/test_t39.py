#!/usr/bin/env python3
"""tests/test_t39.py — T3.9 产品化验收：配额 / 诊断 / fpk 打包与安装

验五件事：
    1. 配额：超限的附件、塞满的收件箱、满额的会话，都要在写入前被拦下，
       且抛的是可转成 429/友好提示的 QuotaExceeded，不是 500。
    2. 诊断：tools/diag.py 能生成一份可读的诊断包（健康/配额/库计数/日志）。
    3. 包结构：fpk 里有 manifest / 生命周期脚本 / app.tgz，且 app.tgz 不含
       运行期数据（data/ logs/ venv/ sources/）——装到别人机器上不能背着自己的库。
    4. 安装生命周期：在空目录里跑 cmd/install_init，生成了配置（0600）、
       models.json、数据目录，且版本号已替换（不能出现 __VERSION__）。
    5. 版本一致性：manifest 版本 == env 里的 KB_VERSION。

跑法：
    ./venv/bin/python tests/test_t39.py

不联网、不需要 root；会在 /tmp 建临时目录，结束后清理。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
PY = os.path.join(ROOT, 'venv/bin/python')
if not os.path.exists(PY):
    PY = sys.executable
DIST = os.path.join(ROOT, 'dist')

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


# ---------------------------------------------------------------- 配额

def test_quota():
    print('[1] 配额')
    tmp = tempfile.mkdtemp(prefix='t39-quota-')
    try:
        env = dict(os.environ)
        env['RAG_INBOX_DIR'] = tmp          # 让 quota 统计这个小目录
        env['RAG_DATA_DIR'] = tmp
        env['RAG_QUOTA_ATTACH_MB'] = '1'
        env['RAG_QUOTA_INBOX_MB'] = '2'
        env['RAG_QUOTA_MAX_SESSIONS'] = '3'
        env['RAG_AGENT_STATE_DB'] = os.path.join(tmp, 'agent.db')
        code = r'''
import json, os, sys
sys.path.insert(0, os.environ["KB_ROOT"])
import quota
out = {}
# 1) 单文件上限（1MB 配额，传 2MB）
try:
    quota.check_attach(2 * 1024 * 1024)
    out["attach"] = "passed"
except quota.QuotaExceeded as e:
    out["attach"] = e.kind
# 2) 收件箱总量：放宽单文件到 10MB，再塞 1MB 存量 + 2MB 新文件（上限 2MB）
os.environ["RAG_QUOTA_ATTACH_MB"] = "10"
try:
    quota.check_upload(1 * 1024 * 1024)
    out["upload_ok"] = True
except quota.QuotaExceeded as e:
    out["upload_ok"] = False
with open(os.path.join(os.environ["RAG_INBOX_DIR"], "big.bin"), "wb") as f:
    f.write(b"x" * (1024 * 1024))
quota._inbox_cache["ts"] = 0     # 清缓存，实测已有 1MB
try:
    quota.check_upload(2 * 1024 * 1024)   # 1+2 > 2MB 上限
    out["inbox"] = "passed"
except quota.QuotaExceeded as e:
    out["inbox"] = e.kind
quota._count_sessions = lambda p: 3
try:
    quota.check_session()
    out["sessions"] = "passed"
except quota.QuotaExceeded as e:
    out["sessions"] = e.kind
out["summary"] = sorted(quota.summary().keys())
print(json.dumps(out))
'''
        env['KB_ROOT'] = ROOT
        r = subprocess.run([PY, '-c', code], env=env, capture_output=True,
                           text=True, timeout=120)
        check('配额脚本运行', r.returncode == 0, r.stderr[-400:])
        if r.returncode != 0:
            return
        d = json.loads(r.stdout.strip().splitlines()[-1])
        check('单文件超限被拦（attach）', d.get('attach') == 'attach', d)
        check('小文件放行', d.get('upload_ok') is True, d)
        check('收件箱超限被拦（inbox）', d.get('inbox') == 'inbox', d)
        check('会话满额被拦（sessions）', d.get('sessions') == 'sessions', d)
        check('summary 含 usage/limits/over',
              d.get('summary') == ['limits', 'over', 'usage'], d)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- 诊断

def test_diag():
    print('[2] 诊断包')
    tmp = tempfile.mkdtemp(prefix='t39-diag-')
    try:
        out = os.path.join(tmp, 'd.zip')
        r = subprocess.run([PY, 'tools/diag.py', '--no-logs', '--out', out],
                           capture_output=True, text=True, timeout=300)
        check('diag 运行', r.returncode == 0, r.stderr[-400:])
        check('zip 已生成', os.path.exists(out) and os.path.getsize(out) > 500)
        if os.path.exists(out):
            import zipfile
            with zipfile.ZipFile(out) as z:
                names = z.namelist()
                body = json.loads(z.read('diag.json').decode())
            check('包内含 diag.json', 'diag.json' in names, names)
            check('含版本/平台', 'platform' in body and 'version' in body)
            check('含配额', 'quota' in body and 'usage' in body.get('quota', {}))
            check('含端口健康检查', 'app' in body.get('services', {}))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- fpk

def _fpk_path() -> str | None:
    if not os.path.isdir(DIST):
        return None
    fps = sorted(f for f in os.listdir(DIST) if f.endswith('.fpk'))
    return os.path.join(DIST, fps[-1]) if fps else None


def test_fpk_structure():
    print('[3] fpk 包结构')
    fpk = _fpk_path()
    if not fpk:
        # 用户口径（2026-12-22）：安装包（FPK）不由本仓库负责，不再把缺 dist/*.fpk 当失败。
        print('  skip 存在 fpk（本机不构建 FPK，安装包由发版环节提供）')
        return
    tmp = tempfile.mkdtemp(prefix='t39-fpk-')
    try:
        with tarfile.open(fpk, 'r:gz') as t:
            t.extractall(tmp)
        names = set(os.listdir(tmp))
        check('含 manifest', 'manifest' in names, names)
        check('含 cmd/', 'cmd' in names)
        check('含 app.tgz', 'app.tgz' in names)
        check('含图标', 'ICON.PNG' in names and 'ICON_256.PNG' in names)
        man = open(os.path.join(tmp, 'manifest'), encoding='utf-8').read()
        ver = re.search(r'^version\s*=\s*(\S+)', man, re.M).group(1)
        check('manifest appname=kb-agent', 'appname' in man and 'kb-agent' in man)
        check('manifest 无占位符', '__VERSION__' not in man and '__PORT__' not in man, man[:200])
        for s in ('install_init', 'main', 'service', 'package',
                  'upgrade_init', 'uninstall_init'):
            p = os.path.join(tmp, 'cmd', s)
            check(f'cmd/{s} 可执行', os.path.isfile(p) and os.access(p, os.X_OK))
        # 载荷不能带运行期数据
        with tarfile.open(os.path.join(tmp, 'app.tgz'), 'r:gz') as t:
            payload = t.getnames()
        check('载荷含 run.sh', any(n.endswith('run.sh') for n in payload))
        check('载荷含 app.py', any(n.endswith('app.py') for n in payload))
        bad = [n for n in payload
               if n.startswith(('./data/', 'data/', './venv/', 'venv/',
                                './logs/', 'logs/', './sources/', 'sources/'))]
        check('载荷不含运行期数据', not bad, bad[:5])
        pk = os.path.join(tmp, 'cmd/package')
        check('安装脚本版本号已替换',
              os.path.exists(pk) and '__VERSION__' not in open(pk, encoding='utf-8').read())
        return tmp, ver
    except Exception as e:
        check('fpk 解析', False, repr(e))
        return None
    finally:
        pass


def test_fpk_install(stage):
    print('[4] 安装生命周期（模拟应用中心）')
    if not stage:
        print('  skip 安装生命周期（无 fpk）')
        return
    tmp, ver = stage
    work = tempfile.mkdtemp(prefix='t39-install-')
    try:
        active = os.path.join(work, 'active')
        os.makedirs(os.path.join(active, 'target'))
        with tarfile.open(os.path.join(tmp, 'app.tgz'), 'r:gz') as t:
            t.extractall(os.path.join(active, 'target'))
        env = dict(os.environ,
                   TRIM_APPDEST=active,
                   TRIM_PKGVAR=os.path.join(active, 'var'),
                   TRIM_PKGETC=os.path.join(active, 'etc'),
                   TRIM_RUN_USERNAME='tester',
                   TRIM_RUN_GROUPNAME='tester',
                   KB_SKIP_PIP='1')
        r = subprocess.run(['bash', 'cmd/install_init'], cwd=tmp, env=env,
                           capture_output=True, text=True, timeout=300)
        check('install_init 返回 0', r.returncode == 0, r.stderr[-400:])
        envf = os.path.join(active, 'etc/kb-agent.env')
        check('生成配置文件', os.path.exists(envf))
        if os.path.exists(envf):
            check('配置 0600', oct(os.stat(envf).st_mode & 0o777) == '0o600')
            body = open(envf, encoding='utf-8').read()
            check('版本号已写入', f'KB_VERSION={ver}' in body, body[:200])
            check('无 __VERSION__ 残留', '__VERSION__' not in body)
            check('数据目录指向 var/', f'RAG_DATA_DIR={active}/var/data' in body)
            check('含配额项', 'RAG_QUOTA_DATA_MB=' in body)
        mj = os.path.join(active, 'var/data/config/models.json')
        check('生成 models.json', os.path.exists(mj))
        if os.path.exists(mj):
            m = json.load(open(mj, encoding='utf-8'))
            check('models.json 有 deepseek 且 key 走环境变量',
                  'deepseek' in m.get('providers', {})
                  and m['providers']['deepseek'].get('apiKeyRef', '').startswith('env:'))
        check('建了收件箱/资料目录',
              os.path.isdir(os.path.join(active, 'var/inbox'))
              and os.path.isdir(os.path.join(active, 'var/sources')))
        # 换成空闲端口，避免撞上本机正在跑的主服务（否则 status 会"借"别人的健康）
        if os.path.exists(envf):
            body = open(envf, encoding='utf-8').read().replace('RAG_PORT=8765', 'RAG_PORT=8899')
            open(envf, 'w', encoding='utf-8').write(body)
        # 未装依赖时 status 应该明确失败而不是崩
        r = subprocess.run(['bash', 'cmd/main', 'status'], cwd=tmp, env=env,
                           capture_output=True, text=True, timeout=120)
        check('未就绪时 status 非 0（不误报健康）', r.returncode != 0,
              f'rc={r.returncode} out={r.stdout[:200]}')
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- 主程序

def main():
    test_quota()
    test_diag()
    stage = test_fpk_structure()
    test_fpk_install(stage)
    print(f'\n通过 {OK}，失败 {FAIL}')
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
