#!/usr/bin/env python3
"""知识中枢 · 自动升级执行器（独立进程）。

由 update_engine 通过 systemd-run（systemd 安装）或 setsid（非 systemd 安装）
拉起，**不在 kb-app 的进程组里**，因此重启主服务不会把它一起杀掉。

流程：确认工作区干净 → 拉标签（网络失败时用检查阶段已取回的同提交）→
临时目录预检（pycheck + import app）→ fast-forward → 依赖有变化才装 →
pycheck → 重启 kb-api/kb-app/kb-gw → 验证 /api/version 的版本和提交号；
启动失败再试一次，仍失败自动回滚。失败/重启会保留现场日志。
只动代码；data/ sources/ logs/ 等运行数据不碰。

升级成功后新代码已经落盘，执行器写最终状态时用的是旧进程里加载的模块，
不影响新服务运行。
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import update_engine as ue  # noqa: E402
import launcher_sync  # noqa: E402
from rag_utils import pid_alive  # noqa: E402


# 归档 zip 解压/复制后要补回可执行位的 Mach-O 魔数（KBShell 是二进制、没有 shebang）。
_MACHO_HEADS = (
    b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xfe\xed\xfa\xcf', b'\xfe\xed\xfa\xce',
    b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca', b'\xca\xfe\xba\xbf', b'\xbf\xba\xfe\xca',
)


def _needs_exec_bit(path):
    try:
        with open(path, 'rb') as f:
            head = f.read(4)
    except OSError:
        return False
    return head[:2] == b'#!' or head in _MACHO_HEADS


def _log(base, msg):
    line = '%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg)
    print(line, flush=True)
    try:
        path = os.path.join(_knowledge_log_dir(base), 'update.log')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except OSError:
        pass


def _tail(base, n=24):
    path = os.path.join(_knowledge_log_dir(base), 'update.log')
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return ''.join(f.readlines()[-n:])[-4000:]
    except OSError:
        return ''


def _run(args, base, timeout=120, extra_env=None):
    env = _base_env()
    if extra_env:
        env.update({str(k): str(v) for k, v in extra_env.items()})
    return subprocess.run(args, cwd=base, capture_output=True, text=True, encoding='utf-8', errors='replace',
                          timeout=timeout, env=env)


def _base_env():
    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    env['LC_ALL'] = 'C'
    env['LANG'] = 'C'
    # Windows 上 Python 子进程（kbctl / pycheck / pip）经管道输出时，若没有 UTF-8
    # 模式会按 ANSI 代码页（中文 Windows 为 GBK）写出；父进程按 UTF-8 读会抛
    # UnicodeDecodeError（S-676）。显式打开 UTF-8 并对父侧解码保底。
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def _preflight_env(data_root):
    """预检隔离环境：不继承线上知识根，所有可写路径都指向临时 data_root。"""
    env = _base_env()
    for key in ('KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT', 'KB_STORAGE_ROOT_FILE',
                'KB_DATA_DIR', 'KB_SOURCES_DIR', 'KB_WORKDOCS_DIR', 'KB_WORKDOCS_LIST',
                'KB_CONV_DIR', 'KB_INBOX_DIR', 'KB_LOG_DIR', 'KB_OUTPUT_DIR',
                'KB_OUTPUT_DIR_FILE', 'KB_VAULT_DIR', 'KB_AGENT_HOME',
                'RAG_WORKDOCS_DIR', 'RAG_WORKDOCS_LIST', 'RAG_CONV_DIR', 'RAG_EXT_DIR',
                'RAG_EXT_DIR', 'RAG_OUTPUT_DIR', 'RAG_OUTPUT_DIR_FILE', 'RAG_KB_DROP',
                'RAG_WIKI_DIR', 'RAG_VAULT_DIR', 'RAG_AGENT_HOME', 'KB_AGENT_IM_INBOX'):
        env.pop(key, None)
    env.update({
        'KB_UPDATE_DISABLE': '1',
        'HF_HUB_OFFLINE': '1',
        'OMP_NUM_THREADS': '1',
        'PYTHONUNBUFFERED': '1',
        'RAG_DATA_DIR': os.path.join(data_root, 'data'),
        'RAG_SOURCES_DIR': os.path.join(data_root, 'sources'),
        'RAG_INBOX_DIR': os.path.join(data_root, 'inbox'),
        'RAG_LOG_DIR': os.path.join(data_root, 'logs'),
        'RAG_PORT': '18765',
        'RAG_API_PORT': '18766',
    })
    return env


def _knowledge_log_dir(base):
    """S-616 根模式用 <根>/日志；旧安装仍用程序目录/logs。"""
    root = (os.environ.get('KB_KNOWLEDGE_ROOT') or os.environ.get('KB_STORAGE_ROOT') or '').strip()
    if not root:
        pointer = (os.environ.get('KB_STORAGE_ROOT_FILE') or '').strip()
        if not pointer:
            pointer = os.path.join(base, '知识存储位置.txt')
        try:
            with open(pointer, encoding='utf-8') as f:
                for line in f:
                    raw = line.strip()
                    if raw and not raw.startswith('#'):
                        root = raw
                        break
        except OSError:
            pass
    if root:
        return os.path.join(os.path.expanduser(root), '日志')
    return os.path.join(base, 'logs')


def _git(base, args, timeout=120):
    p = _run(['git'] + list(args), base, timeout=timeout)
    if p.returncode != 0:
        raise ue.UpdateError((p.stderr or p.stdout or '').strip()[-1000:] or
                             ('git 退出码 %s' % p.returncode))
    return (p.stdout or '').strip()


def _sha_text(text):
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()


def _venv_python(venv):
    """虚拟环境里的解释器：Windows 是 Scripts/python.exe，POSIX 是 bin/python。"""
    if os.name == 'nt':
        return os.path.join(venv, 'Scripts', 'python.exe')
    return os.path.join(venv, 'bin', 'python')


def _requirements_rel():
    """自升级要比较/安装的旧站依赖清单；Windows 使用自己的清单。"""
    if os.name == 'nt':
        return 'deploy/requirements-windows.txt'
    return 'deploy/requirements-server.txt'


def _requirements_path(base):
    """代码切换后实际存在的依赖清单；旧版 Windows 若没有专用清单则回退 server。"""
    rel = _requirements_rel()
    # rel 用正斜杠写入仓库/日志；交给 pip 或比较前统一成当前平台的原生路径，
    # 避免 Windows 上出现 ``app\deploy/requirements-windows.txt`` 这种混合写法。
    path = os.path.normpath(os.path.join(base, rel))
    if os.path.isfile(path):
        return path
    return os.path.normpath(os.path.join(base, 'deploy', 'requirements-server.txt'))


# S-588：macOS 安装包版的自升级原来只比对/安装 requirements-server.txt（旧站），
# requirements-agent.txt（新智能体 kb-next 的依赖，例如 S-194 的 PyObjC）变了不安装，
# 升级后代码已更新、agent-venv 仍缺包。归档升级时把新智能体的依赖也一起同步。
_AGENT_PIP_MIRRORS = (
    'https://pypi.tuna.tsinghua.edu.cn/simple',
    'https://mirrors.aliyun.com/pypi/simple',
    'https://pypi.org/simple',
)


def _agent_python(base):
    """找新智能体运行环境的 python（不能直接用 sys.executable，那是旧站的 venv）。"""
    cands = []
    for name in ('KB_AGENT_PY',):
        if os.environ.get(name):
            cands.append(os.environ[name])
    if os.environ.get('KB_AGENT_VENV'):
        cands.append(_venv_python(os.environ['KB_AGENT_VENV']))
    runtime = os.environ.get('KB_RUNTIME_DIR') or os.path.join(base, 'runtime')
    cands.append(_venv_python(os.path.join(runtime, 'agent-venv')))
    cands.append(_venv_python(os.path.join(base, 'runtime', 'agent-venv')))
    cands.append(_venv_python(os.path.join(base, 'kb-next', '.venv')))
    for py in cands:
        if py and os.path.isfile(py) and os.access(py, os.X_OK):
            return py
    return ''


def _install_agent_deps(base):
    """把变化后的 requirements-agent.txt 装进新智能体 venv；失败抛 UpdateError（触发回滚）。"""
    py = _agent_python(base)
    if not py:
        _log(base, '未找到新智能体运行环境（agent-venv），跳过 requirements-agent.txt 安装')
        return False
    last = ''
    for idx in _AGENT_PIP_MIRRORS:
        _log(base, '新智能体依赖安装：%s' % idx)
        p = _run([py, '-m', 'pip', 'install', '-q', '--disable-pip-version-check',
                  '-i', idx, '-r', 'deploy/requirements-agent.txt'], base, timeout=1800)
        if p.returncode == 0:
            _log(base, '新智能体依赖安装完成（%s）' % py)
            return True
        last = (p.stderr or p.stdout or '').strip()
        _log(base, '新智能体依赖安装失败（rc=%s），换下一个源' % p.returncode)
    raise ue.UpdateError('新智能体依赖安装失败：%s' % last[-700:])


def _stage_target(base, target_commit):
    """把目标提交解到临时目录，供预检；不动线上工作区。"""
    stage = tempfile.mkdtemp(prefix='kb-update-stage-')
    try:
        p = subprocess.run(
            ['git', '-C', base, 'archive', '--format=tar', target_commit],
            capture_output=True, timeout=300, env=_base_env())
        if p.returncode != 0:
            raise ue.UpdateError('解出目标版本失败：%s' %
                                 (p.stderr or p.stdout or b'')[-500:].decode('utf-8', 'replace'))
        with tarfile.open(fileobj=io.BytesIO(p.stdout), mode='r:') as tf:
            for m in tf.getmembers():
                parts = m.name.split('/')
                if m.name.startswith('/') or '..' in parts:
                    raise ue.UpdateError('目标版本包含可疑路径：%s' % m.name)
            tf.extractall(stage)
        return stage
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def _preflight_target(base, target_commit, target_version, deps_changed):
    """在改动线上代码前，先在临时解出的目标版本上跑 pycheck（+ import app 冒烟）。"""
    stage = _stage_target(base, target_commit)
    try:
        p = _run([sys.executable, 'tools/pycheck.py'], stage, timeout=300)
        _log(base, '预检 pycheck rc=%s：%s' %
             (p.returncode, ((p.stdout or p.stderr or '').strip()[-300:])))
        if p.returncode != 0:
            raise ue.UpdateError('新版本预检未通过（pycheck）：%s' %
                                 ((p.stdout or p.stderr or '')[-700:]))
        if deps_changed:
            _log(base, '依赖清单有变化，跳过 import 预检（装完依赖再走实际启动）')
            return
        data_root = os.path.join(stage, '.kb-preflight')
        for sub in ('data', 'sources', 'inbox', 'logs'):
            os.makedirs(os.path.join(data_root, sub), exist_ok=True)
        env = _preflight_env(data_root)
        p = subprocess.run([sys.executable, '-c', 'import app'], cwd=stage,
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180, env=env)
        _log(base, '预检 import app rc=%s：%s' %
             (p.returncode, ((p.stdout or '') + (p.stderr or ''))[-300:]))
        if p.returncode != 0:
            raise ue.UpdateError('新版本预检未通过（import app）：%s' %
                                 ((p.stdout or '') + (p.stderr or ''))[-700:])
        _log(base, '新版本预检通过（%s）' % target_version)
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def _fetch_target(base, remote, tag, target_commit):
    """拉标签；网络抖动重试 2 次，仍不行就用检查阶段已经取回的同提交。"""
    last = ''
    for attempt in (1, 2):
        try:
            _git(base, ['fetch', '--no-tags', '--quiet', remote,
                        '+refs/tags/%s:%s' % (tag, ue.UPDATE_REF)], timeout=90)
            return _git(base, ['rev-parse', ue.UPDATE_REF + '^{commit}'], timeout=15), False
        except Exception as e:  # noqa: BLE001
            last = str(e)
            _log(base, '拉取标签 %s 第 %d 次失败：%s' % (tag, attempt, last[:300]))
            if attempt == 1:
                time.sleep(2)
    try:
        local = _git(base, ['rev-parse', ue.UPDATE_REF + '^{commit}'], timeout=15)
        if local == target_commit:
            _log(base, 'Gitee 暂时不可达，使用检查时已取回的提交 %s' % target_commit[:12])
            return local, True
    except Exception:
        pass
    raise ue.UpdateError('拉取 Gitee 标签 %s 失败：%s' % (tag, last[-600:]))


def _read_job(path):
    try:
        with open(path, encoding='utf-8') as f:
            job = json.load(f)
    except (OSError, ValueError) as e:
        raise ue.UpdateError('读取升级任务失败：%s' % e)
    for key in ('id', 'base', 'data_dir', 'tag', 'target_version'):
        if not job.get(key):
            raise ue.UpdateError('升级任务缺少字段：%s' % key)
    # git 源码版必须有起始提交（fast-forward / 回滚都靠它）；安装包版第一次升级时
    # 还没有 .kb-release.json，from_commit 可以为空（回滚只按文件备份恢复）。
    if job.get('mode') != 'archive' and not (job.get('target_commit') and job.get('from_commit')):
        raise ue.UpdateError('升级任务缺少字段：from_commit / target_commit')
    return job


def _op_update(data_dir, op_id, **fields):
    op = ue.read_operation(data_dir)
    if op.get('id') != op_id:
        op = {'id': op_id, 'started_at': ue._now()}
    op.update(fields)
    op['updated_at'] = ue._now()
    ue._write_json(ue._file(data_dir, 'operation.json'), op)
    return op


def _verify(url, target_version, target_commit, timeout=180):
    """轮询 /api/version；服务重启期间连接失败不回退为成功。"""
    deadline = time.time() + timeout
    last = ''
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.time() < deadline:
        try:
            with opener.open(url, timeout=4) as r:
                data = json.loads(r.read().decode('utf-8', 'replace'))
            ver = str(data.get('version') or '')
            commit = str(data.get('commit') or '')
            last = 'version=%s commit=%s' % (ver, commit[:12])
            if ver != target_version:
                time.sleep(2)
                continue
            if commit:
                if commit.startswith(target_commit[:12]) or target_commit.startswith(commit):
                    return True, last
            elif target_version != '':
                # 老接口没有 commit 字段：只比版本号
                return True, last
        except Exception as e:  # noqa: BLE001
            last = str(e)[:160]
        time.sleep(2)
    return False, last


def _is_mac_base(base):
    return (os.path.isfile(os.path.join(base, 'mac', 'kbctl')) and
            os.path.isfile(os.path.join(base, 'mac', 'env.mac.sh')))


def _restart_env(base, job):
    """macOS 安装包版重启要沿用 App 壳挑好的端口（默认 8765/8766）。"""
    # Windows 源码包也带 mac/ 目录（git archive 包含全仓），不能只看 _is_mac_base。
    # 旧版这里会把 RAG_API_PORT=verify_port+1=8771 传给 Windows kbctl，与 agent
    # 端口冲突（S-678）；Windows 的端口由 windows/kbctl.py 自己管，不应套 mac 环境。
    if os.name == 'nt' or not _is_mac_base(base):
        return None
    env = {}
    m = re.search(r'127\.0\.0\.1:(\d+)', job.get('verify_url') or '')
    port = m.group(1) if m else '8765'
    env['RAG_PORT'] = port
    api = ''
    logs = _knowledge_log_dir(base)
    try:
        names = sorted(os.listdir(logs))
    except OSError:
        names = []
    for name in names:
        mm = re.match(r'api-(\d+)\.pid$', name)
        if not mm:
            continue
        try:
            with open(os.path.join(logs, name), encoding='utf-8') as f:
                pid = int(f.read().strip() or 0)
            if not pid_alive(pid):
                continue
            api = mm.group(1)
            break
        except (OSError, ValueError):
            continue
    env['RAG_API_PORT'] = api or str(int(port) + 1)
    return env


def _restart_cmd(base, job):
    custom = job.get('restart_cmd')
    if custom:
        return custom if isinstance(custom, list) else ['bash', '-lc', str(custom)]
    # Windows 没有 bash，也不能靠 Linux/macOS 的脚本；用同仓的 Python 服务控制器。
    # 必须放在 _is_mac_base 之前：源码树在 Windows 上同样带着 mac/kbctl，
    # 只看“文件存在”会误判成 macOS 并去调 bash。
    if os.name == 'nt':
        kbctl = os.path.join(base, 'windows', 'kbctl.py')
        if not os.path.isfile(kbctl):
            raise ue.UpdateError('找不到 Windows 重启入口（windows/kbctl.py）')
        return [sys.executable, kbctl, 'restart']
    # macOS（git 源码或安装包版）：用 mac/kbctl（flock/systemctl 在这上面没有）
    if _is_mac_base(base):
        return ['bash', os.path.join(base, 'mac', 'kbctl'), 'restart']
    # 整机升级要同时换主站、检索 API 和飞牛入口网关；restart_all.sh 会按顺序重启并探活。
    all_script = os.path.join(base, 'deploy', 'restart_all.sh')
    if os.path.isfile(all_script):
        return ['bash', all_script, 'auto-update']
    script = os.path.join(base, 'restart_app.sh')
    if os.path.isfile(script):
        return ['bash', script, 'self-update']
    run_sh = os.path.join(base, 'run.sh')
    if os.path.isfile(run_sh):
        return ['bash', run_sh, 'restart']
    raise ue.UpdateError('找不到重启入口（restart_app.sh / run.sh）')


def _restart_and_verify(base, data_dir, op_id, cmd, verify_url,
                        target_version, target_commit, attempts=2, verify_timeout=180,
                        extra_env=None):
    """重启并验证新版本；失败自动再试一次，两次都失败才抛给回滚。"""
    last = ''
    for n in range(1, attempts + 1):
        _op_update(data_dir, op_id, state='restarting', phase='正在重启服务',
                   message='代码已就位，正在重启知识中枢（第 %d/%d 次，约 10–60 秒）…' %
                           (n, attempts))
        try:
            p = _run(cmd, base, timeout=600, extra_env=extra_env)
            rc = p.returncode
            out = ((p.stdout or '') + (p.stderr or ''))[-800:]
        except Exception as e:  # noqa: BLE001
            rc = -1
            out = str(e)[:800]
        _log(base, '重启第 %d/%d 次 rc=%s：%s' % (n, attempts, rc, out[-500:]))
        if rc == 0:
            _op_update(data_dir, op_id, state='verifying', phase='正在验证新版本',
                       message='服务已重启，等待 /api/version 报出 %s…' % target_version)
            ok, detail = _verify(verify_url, target_version, target_commit,
                                 timeout=verify_timeout)
            _log(base, '健康检查 ok=%s %s' % (ok, detail))
            if ok:
                return
            last = '新版本服务没有起来（%s）' % detail
        else:
            last = '重启服务失败：%s' % out
        if n < attempts:
            _op_update(data_dir, op_id, state='restarting', phase='正在重试重启',
                       message='第 %d 次启动未成功，马上重试…' % n)
            time.sleep(3)
    raise ue.UpdateError(last or '重启服务失败')


def _rollback(base, data_dir, op_id, job, old_commit, target_commit,
              deps_changed, deps_installed, verify_url, verify_timeout=180,
              agent_deps_changed=False, agent_deps_installed=False):
    """回滚代码并重启旧版。返回 (ok, message)。"""
    _op_update(data_dir, op_id, state='rolling_back', phase='正在回滚',
               message='新版启动失败，正在恢复升级前的代码…')
    cur = ''
    try:
        cur = _git(base, ['rev-parse', 'HEAD'])
    except Exception as e:  # noqa: BLE001
        return False, '读取当前提交失败：%s' % e
    if cur == old_commit:
        pass
    elif cur != target_commit:
        return False, '当前提交 %s 既不是新版也不是旧版，拒绝自动回滚' % cur[:12]
    else:
        p = _run(['git', 'reset', '--keep', old_commit], base, timeout=60)
        if p.returncode != 0:
            return False, 'git reset --keep 失败：%s' % (p.stderr or p.stdout)[-500:]
        _log(base, '代码已回滚到 %s' % old_commit[:12])
    if deps_changed and deps_installed:
        try:
            p = _run([sys.executable, '-m', 'pip', 'install', '-q',
                      '-r', _requirements_path(base)], base, timeout=600)
            if p.returncode != 0:
                _log(base, '依赖回退失败（代码已回退）：%s' % (p.stderr or p.stdout)[-300:])
        except Exception as e:  # noqa: BLE001
            _log(base, '依赖回退异常（代码已回退）：%s' % e)
    if agent_deps_changed and agent_deps_installed:
        # S-588：新智能体依赖也回退到旧版本清单（代码已 reset --keep 回旧版）
        try:
            _install_agent_deps(base)
            _log(base, '新智能体依赖已按旧版本清单回退')
        except Exception as e:  # noqa: BLE001
            _log(base, '新智能体依赖回退异常（代码已回退）：%s' % e)
    last = ''
    for n in (1, 2):
        try:
            cmd = _restart_cmd(base, job)
            p = _run(cmd, base, timeout=600, extra_env=_restart_env(base, job))
            rc = p.returncode
            out = ((p.stdout or '') + (p.stderr or ''))[-800:]
        except Exception as e:  # noqa: BLE001
            rc = -1
            out = str(e)[:800]
        _log(base, '回滚重启第 %d 次 rc=%s：%s' % (n, rc, out[-500:]))
        if rc == 0:
            ok, detail = _verify(verify_url, job.get('from_version') or '',
                                 old_commit, timeout=verify_timeout)
            _log(base, '回滚健康检查 ok=%s %s' % (ok, detail))
            if ok:
                return True, '已回滚并重启旧版'
            last = '旧版健康检查未通过：%s' % detail
        else:
            last = '重启旧版失败：%s' % out
        if n == 1:
            time.sleep(3)
    return False, last or '重启旧版失败'


# ---------------------------------------------------------------------------
# macOS 安装包版：按 Gitee 版本标签下载源码归档，只替换程序文件
# ---------------------------------------------------------------------------

ARCHIVE_MANIFEST = '.kb-release-files.json'


def _download_archive(job, base):
    """下载标签源码归档（zip）。用 curl 取：Gitee 的 archive 地址对浏览器 UA 返回
    下载引导 HTML，对 curl 才直接给 zip（2026-12-18 实测）；带回退到 urllib。"""
    url = (job.get('archive_url') or ue.ARCHIVE_URL_TPL).replace('{tag}', job['tag'])
    last = ''
    fd, tmp = tempfile.mkstemp(prefix='kb-update-dl-', suffix='.zip')
    os.close(fd)
    try:
        for attempt in (1, 2):
            try:
                curl = shutil.which('curl') or '/usr/bin/curl'
                p = subprocess.run(
                    [curl, '-fsSL', '--max-time', '300', '-A', 'curl/8.7.1',
                     '-o', tmp, url],
                    capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=330)
                if p.returncode != 0 or not os.path.isfile(tmp):
                    raise ue.UpdateError('curl rc=%s %s' %
                                         (p.returncode, (p.stderr or '')[-200:]))
                size = os.path.getsize(tmp)
                if size <= 0 or size > 400 * 1024 * 1024:
                    raise ue.UpdateError('版本归档大小异常：%s 字节' % size)
                with open(tmp, 'rb') as f:
                    head = f.read(4)
                    if not head.startswith(b'PK'):
                        raise ue.UpdateError('Gitee 返回的不是 zip 归档（%r）' % head)
                    data = f.read()
                _log(base, '已下载 %s（%.1f MB）' % (job['tag'], (size + 4) / 1048576.0))
                return head + data
            except Exception as e:  # noqa: BLE001
                last = str(e)
                _log(base, '下载版本归档第 %d 次失败：%s' % (attempt, last[:300]))
                if attempt == 1:
                    time.sleep(2)
        raise ue.UpdateError('下载 Gitee 版本归档失败：%s' % last[-600:])
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _extract_archive(data, base):
    """解到临时目录；返回 (临时根, 含 config.py 的归档顶层目录)。"""
    stage = tempfile.mkdtemp(prefix='kb-update-archive-')
    try:
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as e:
            raise ue.UpdateError('版本归档不是有效的 zip：%s' % e)
        with zf:
            for info in zf.infolist():
                name = info.filename
                if name.startswith('/') or '..' in name.split('/'):
                    raise ue.UpdateError('版本归档包含可疑路径：%s' % name)
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    # Gitee 归档会带仓库里的符号链接（.cursorrules -> AGENTS.md 等）；
                    # 不按链接解压（防穿越），直接跳过：本机已有同名链接/文件保持原样。
                    _log(base, '跳过归档里的符号链接：%s' % name)
                    continue
                zf.extract(info, stage)
        root = stage
        if not os.path.isfile(os.path.join(root, 'config.py')):
            dirs = [os.path.join(stage, d) for d in os.listdir(stage)
                    if os.path.isdir(os.path.join(stage, d))]
            if len(dirs) == 1:
                root = dirs[0]
        if not os.path.isfile(os.path.join(root, 'config.py')):
            raise ue.UpdateError('版本归档里找不到 config.py')
        # zipfile 解压不保留可执行位；脚本靠 shebang、启动壳靠 Mach-O 魔数识别补回 755
        # （kbctl 必须能直接执行，mac/KBShell 必须过完整性门禁/可运行）
        for dp, _dns, fns in os.walk(root):
            for fn in fns:
                fp = os.path.join(dp, fn)
                try:
                    if _needs_exec_bit(fp):
                        os.chmod(fp, 0o755)
                except OSError:
                    pass
        return stage, root
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def _preflight_archive(base, stage_root, target_version, deps_changed):
    # S-627：归档若带预编译启动壳，必须在切换任何线上文件之前确认它是有效 Mach-O。
    shell = os.path.join(stage_root, 'mac', 'KBShell')
    if os.path.lexists(shell):
        try:
            launcher_sync.validate_shell(shell)
        except launcher_sync.LauncherError as e:
            raise ue.UpdateError('新版本预检未通过（mac/KBShell 无效）：%s' % e)
    p = _run([sys.executable, 'tools/pycheck.py'], stage_root, timeout=300)
    _log(base, '预检 pycheck rc=%s：%s' %
         (p.returncode, ((p.stdout or p.stderr or '').strip()[-300:])))
    if p.returncode != 0:
        raise ue.UpdateError('新版本预检未通过（pycheck）：%s' %
                             ((p.stdout or p.stderr or '')[-700:]))
    if deps_changed:
        _log(base, '依赖清单有变化，跳过 import 预检（装完依赖再走实际启动）')
        return
    data_root = os.path.join(stage_root, '.kb-preflight')
    for sub in ('data', 'sources', 'inbox', 'logs'):
        os.makedirs(os.path.join(data_root, sub), exist_ok=True)
    env = _preflight_env(data_root)
    try:
        p = subprocess.run([sys.executable, '-c', 'import app'], cwd=stage_root,
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240, env=env)
    except Exception as e:  # noqa: BLE001
        raise ue.UpdateError('新版本预检未通过（import app）：%s' % str(e)[:500])
    _log(base, '预检 import app rc=%s：%s' %
         (p.returncode, ((p.stdout or '') + (p.stderr or ''))[-300:]))
    if p.returncode != 0:
        raise ue.UpdateError('新版本预检未通过（import app）：%s' %
                             ((p.stdout or '') + (p.stderr or ''))[-700:])
    _log(base, '新版本预检通过（%s）' % target_version)


def _program_files(base):
    """程序目录里除运行数据/运行时之外的普通文件（相对路径列表）。"""
    out = []
    for name in sorted(os.listdir(base)):
        if name in ue.ARCHIVE_KEEP:
            continue
        p = os.path.join(base, name)
        if os.path.islink(p):
            continue
        if os.path.isdir(p):
            for dp, dns, fns in os.walk(p):
                dns[:] = sorted(d for d in dns
                                if d not in ue.ARCHIVE_KEEP and d != '__pycache__'
                                and not os.path.islink(os.path.join(dp, d)))
                for fn in fns:
                    full = os.path.join(dp, fn)
                    # 悬空/有效符号链接都不是程序文件：copy2 读悬空链接会
                    # FileNotFoundError（S-578），且归档解压本来就会跳过链接。
                    if fn.endswith('.pyc') or os.path.islink(full) or not os.path.isfile(full):
                        continue
                    out.append(os.path.relpath(full, base))
        elif os.path.isfile(p):
            out.append(name)
    return out


def _archive_members(stage_root):
    out = []
    for dp, dns, fns in os.walk(stage_root):
        dns[:] = sorted(d for d in dns
                        if d not in ue.ARCHIVE_KEEP and d != '__pycache__')
        rel_dir = os.path.relpath(dp, stage_root)
        if rel_dir != '.' and rel_dir.split(os.sep)[0] in ue.ARCHIVE_KEEP:
            continue
        for fn in fns:
            if fn.endswith('.pyc'):
                continue
            rel = fn if rel_dir == '.' else os.path.join(rel_dir, fn)
            if rel.split(os.sep)[0] in ue.ARCHIVE_KEEP:
                continue
            out.append(rel)
    return out


def _backup_program(base, backup_dir):
    for rel in _program_files(base):
        src = os.path.join(base, rel)
        dst = os.path.join(backup_dir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)


ARCHIVE_BACKUP_KEEP = 2
# 自升级操作号：update_engine 生成 %Y%m%d-%H%M%S-<6位hex>
_OP_BACKUP_RE = re.compile(r'^\d{8}-\d{6}-[0-9a-f]{6}$')


def _prune_archive_backups(data_dir, protect=(), keep=ARCHIVE_BACKUP_KEEP):
    """升级成功后清理旧的程序备份（S-583）。

    只看 data/update/backups/ 下名称符合操作号格式的目录：按名称倒序（时间序）
    保留最近 keep 个；protect 里的目录（本次操作）永不删除。安装期备份
    （install-*）与其它不认识的目录一律不动。单个删除失败只跳过、不抛错。
    返回实际删掉的目录名列表。
    """
    backups = os.path.join(data_dir, 'update', 'backups')
    try:
        names = os.listdir(backups)
    except OSError:
        return []
    protected = {str(x) for x in protect}
    ops = sorted((n for n in names
                  if _OP_BACKUP_RE.match(n)
                  and os.path.isdir(os.path.join(backups, n))), reverse=True)
    keep_set = set(ops[:max(0, keep)]) | protected
    removed = []
    for name in ops:
        if name in keep_set:
            continue
        try:
            shutil.rmtree(os.path.join(backups, name))
            removed.append(name)
        except OSError:
            pass
    return removed


def _copy_program(base, stage_root, prev_manifest):
    """把归档里的程序文件铺到 base；成功返回写入的相对路径列表。"""
    members = _archive_members(stage_root)
    new_set = set(members)
    for rel in members:
        dst = os.path.join(base, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(stage_root, rel), dst)
        try:
            if _needs_exec_bit(os.path.join(stage_root, rel)):
                os.chmod(dst, 0o755)
        except OSError:
            pass
    # 上一版归档装过的文件、这一版已经删掉的，清理掉（不动运行时目录）
    for rel in prev_manifest or []:
        if rel in new_set or rel.split(os.sep)[0] in ue.ARCHIVE_KEEP:
            continue
        try:
            os.remove(os.path.join(base, rel))
        except OSError:
            pass
    return sorted(new_set)


def _restore_program(base, backup_dir, old_files):
    """回滚：先删掉新版多出来的程序文件，再把备份铺回去。"""
    old_set = set(old_files or [])
    for rel in _program_files(base):
        if rel in old_set:
            continue
        try:
            os.remove(os.path.join(base, rel))
        except OSError:
            pass
    if not backup_dir or not os.path.isdir(backup_dir):
        return
    for dp, _dns, fns in os.walk(backup_dir):
        for fn in fns:
            src = os.path.join(dp, fn)
            rel = os.path.relpath(src, backup_dir)
            dst = os.path.join(base, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)


def _refresh_launcher(base, version, backup_dir=None, restore=False):
    """刷新 ~/Applications/知识中枢.app：委托 launcher_sync（S-627）。

    兼容旧调用形式 _refresh_launcher(base, version)：归档无 mac/KBShell 时仍只刷
    Info.plist 版本号与图标；有 mac/KBShell 时先在改动前校验并备份旧 app 壳。
    """
    try:
        res = launcher_sync.refresh_launcher(
            base, version, backup_dir=backup_dir, restore=restore)
    except launcher_sync.LauncherError as e:
        _log(base, '刷新启动器失败：%s' % e)
        raise ue.UpdateError('刷新启动器失败：%s' % e)
    if res.get('replaced'):
        _log(base, '已更新应用启动壳：%s（备份：%s）' %
             (res.get('executable'), res.get('backup') or '无'))
    elif res.get('restored'):
        _log(base, '已恢复旧版应用启动壳：%s' % res.get('executable'))
    return res


def _archive_rollback(base, data_dir, op_id, job, old_files, backup_dir,
                      verify_url, verify_timeout):
    _op_update(data_dir, op_id, state='rolling_back', phase='正在回滚',
               message='新版没起来，正在恢复升级前的程序文件…')
    _restore_program(base, backup_dir, old_files)
    try:
        _refresh_launcher(base, job.get('from_version') or '',
                          backup_dir=backup_dir, restore=True)
    except Exception as e:  # noqa: BLE001
        _log(base, '恢复旧版启动器失败（继续重启旧版）：%s' % e)
    cmd = _restart_cmd(base, job)
    env = _restart_env(base, job)
    last = ''
    for n in (1, 2):
        try:
            p = _run(cmd, base, timeout=600, extra_env=env)
            rc, out = p.returncode, ((p.stdout or '') + (p.stderr or ''))[-600:]
        except Exception as e:  # noqa: BLE001
            rc, out = -1, str(e)[:600]
        _log(base, '回滚重启第 %d 次 rc=%s：%s' % (n, rc, out[-400:]))
        if rc == 0:
            ok, detail = _verify(verify_url, job.get('from_version') or '',
                                 job.get('from_commit') or '', timeout=verify_timeout)
            _log(base, '回滚健康检查 ok=%s %s' % (ok, detail))
            if ok:
                return True, '已回滚并重启旧版'
            last = '旧版健康检查未通过：%s' % detail
        else:
            last = '重启旧版失败：%s' % out
        if n == 1:
            time.sleep(3)
    return False, last or '重启旧版失败'


def _run_archive(job):
    base = os.path.abspath(job['base'])
    data_dir = os.path.abspath(job['data_dir'])
    op_id = job['id']
    verify_url = job.get('verify_url') or ue._verify_url()
    target_version = job['target_version']
    old_version = job.get('from_version') or ''
    tag = job['tag']
    target_commit = job.get('target_commit') or ''
    verify_timeout = float(job.get('verify_timeout') or 180)
    stage = None
    backup_dir = None
    old_files = []
    copied = False
    try:
        _log(base, '安装包版升级开始：%s → %s (%s)' %
             (old_version or '?', target_version, tag))
        if not (ue._is_mac_package(base) or ue._is_windows_package(base)):
            raise ue.UpdateError('当前目录不是受支持的安装包版（macOS / Windows），不能按归档升级')
        cur = ue.local_version(base)
        if old_version and cur and cur != old_version:
            raise ue.UpdateError('本地版本已变化（%s → %s），请重新检查更新' % (old_version, cur))
        if ue.parse_version(target_version) < ue.parse_version(old_version or '0.0.0'):
            raise ue.UpdateError('拒绝降级：目标版本 %s 小于当前 %s' %
                                 (target_version, old_version))
        _op_update(data_dir, op_id, state='fetching', phase='正在下载 Gitee 版本',
                   message='正在从 Gitee 下载 %s 的源码归档…' % tag, pid=os.getpid())
        data = _download_archive(job, base)
        _op_update(data_dir, op_id, state='checking', phase='正在预检新版本',
                   message='解压 %s 并在临时目录跑 pycheck，不触碰线上代码…' % tag)
        stage, stage_root = _extract_archive(data, base)
        with open(os.path.join(stage_root, 'config.py'), encoding='utf-8') as f:
            v_conf = ue.parse_config_version(f.read())
        if v_conf != target_version:
            raise ue.UpdateError('标签 %s 的 config.py 版本是 %s，预期 %s' %
                                 (tag, v_conf, target_version))
        marker = ue._read_release_marker(base)
        if target_version == old_version and marker.get('commit') == target_commit and target_commit:
            raise ue.UpdateError('当前已是 Gitee 标签 %s 指向的代码' % tag)

        old_req = ''
        new_req = ''
        req_rel = _requirements_rel()
        for path, which in ((os.path.join(base, req_rel), 'old'),
                            (os.path.join(stage_root, req_rel), 'new')):
            try:
                with open(path, encoding='utf-8') as f:
                    if which == 'old':
                        old_req = f.read()
                    else:
                        new_req = f.read()
            except OSError:
                pass
        deps_changed = _sha_text(old_req) != _sha_text(new_req)
        # S-588：新智能体自己的依赖清单也一起比对（旧站清单变了 ≠ 新智能体清单变了）
        old_agent_req = ''
        new_agent_req = ''
        try:
            with open(os.path.join(base, 'deploy', 'requirements-agent.txt'), encoding='utf-8') as f:
                old_agent_req = f.read()
        except OSError:
            pass
        try:
            with open(os.path.join(stage_root, 'deploy', 'requirements-agent.txt'), encoding='utf-8') as f:
                new_agent_req = f.read()
        except OSError:
            pass
        agent_deps_changed = _sha_text(old_agent_req) != _sha_text(new_agent_req)

        _preflight_archive(base, stage_root, target_version, deps_changed)

        # 备份旧程序 + 上一次的安装清单（回滚 / 清理旧文件用）
        _op_update(data_dir, op_id, state='updating', phase='正在切换代码',
                   message='正在用 %s 的程序文件替换本机代码（数据、运行时不动）…' % tag)
        backup_dir = os.path.join(data_dir, 'update', 'backups', op_id)
        os.makedirs(backup_dir, exist_ok=True)
        old_files = _program_files(base)
        _backup_program(base, backup_dir)
        prev_manifest = []
        try:
            with open(os.path.join(base, ARCHIVE_MANIFEST), encoding='utf-8') as f:
                prev_manifest = json.load(f).get('files') or []
        except (OSError, ValueError):
            prev_manifest = []
        copied = True
        new_files = _copy_program(base, stage_root, prev_manifest)
        ue._write_release_marker(base, target_version, tag, target_commit)
        ue._write_json(os.path.join(base, ARCHIVE_MANIFEST), {'files': new_files})
        _log(base, '程序文件已切换（%d 个文件，旧 %d 个）' % (len(new_files), len(old_files)))

        if deps_changed:
            _op_update(data_dir, op_id, state='installing_deps', phase='正在安装依赖',
                       message='依赖清单有变化，正在更新依赖…')
            p = _run([sys.executable, '-m', 'pip', 'install', '-q',
                      '-r', _requirements_path(base)], base, timeout=1800)
            if p.returncode != 0:
                raise ue.UpdateError('依赖安装失败：%s' % (p.stderr or p.stdout)[-700:])
            _log(base, '依赖安装完成')

        if agent_deps_changed:
            _op_update(data_dir, op_id, state='installing_deps', phase='正在安装依赖',
                       message='新智能体（kb-next）依赖清单有变化，正在更新依赖…')
            _install_agent_deps(base)

        _op_update(data_dir, op_id, state='checking', phase='正在做升级前检查',
                   message='运行 pycheck，确认新代码不会一启动就报错…')
        p = _run([sys.executable, 'tools/pycheck.py'], base, timeout=300)
        _log(base, 'pycheck: %s' % ((p.stdout or p.stderr or '').strip()[-400:]))
        if p.returncode != 0:
            raise ue.UpdateError('静态检查未通过，不重启：%s' %
                                 (p.stdout or p.stderr)[-700:])

        _refresh_launcher(base, target_version, backup_dir=backup_dir)
        cmd = _restart_cmd(base, job)
        _log(base, '重启命令：%s' % ' '.join(cmd))
        _restart_and_verify(base, data_dir, op_id, cmd, verify_url,
                            target_version, target_commit,
                            attempts=2, verify_timeout=verify_timeout,
                            extra_env=_restart_env(base, job))

        st = ue.read_status(data_dir)
        st.update({
            'state': 'up_to_date',
            'supported': True,
            'mode': 'archive',
            'reason': '',
            'current_version': target_version,
            'latest_version': target_version,
            'latest_tag': tag,
            'remote_commit': target_commit,
            'local_commit': target_commit,
            'update_available': False,
            'can_apply': False,
            'blocked_reason': '',
            'version_relation': 'same',
            'available_since': 0,
            'checked_at': ue._now(),
            'checked_at_text': ue._text_time(ue._now()),
            'error': '',
        })
        ue._write_json(ue._file(data_dir, 'status.json'), st)
        # S-583：升级已完全成功，清理更早的操作备份（保留最近 KEEP 个 +
        # 本次操作）；失败/回滚路径不走这里，现场备份保持不动。
        removed = _prune_archive_backups(
            data_dir, protect=(os.path.basename(backup_dir),))
        if removed:
            _log(base, '已清理旧程序备份 %d 个：%s' % (len(removed), ', '.join(removed)))
        _op_update(data_dir, op_id, state='done', phase='升级完成',
                   message='已升级到 %s' % target_version,
                   result_version=target_version,
                   finished_at=ue._now(),
                   finished_at_text=ue._text_time(ue._now()),
                   error='', log_tail=_tail(base))
        _log(base, '升级完成：%s' % target_version)
        return 0
    except Exception as e:  # noqa: BLE001
        reason = ue._redact(str(e))
        _log(base, '升级失败：%s' % reason)
        rb_ok, rb_msg = True, '未改动程序文件'
        if copied:
            rb_ok, rb_msg = _archive_rollback(base, data_dir, op_id, job, old_files,
                                              backup_dir, verify_url, verify_timeout)
            _log(base, '回滚：ok=%s %s' % (rb_ok, rb_msg))
        err = reason + ('；' + ('回滚成功' if rb_ok else '回滚失败：' + rb_msg) if copied else '')
        _op_update(data_dir, op_id, state='failed', phase='升级失败',
                   message='升级失败：%s' % reason,
                   error=err, rollback_ok=rb_ok, rollback_message=rb_msg,
                   finished_at=ue._now(), finished_at_text=ue._text_time(ue._now()),
                   log_tail=_tail(base))
        return 1
    finally:
        if stage:
            shutil.rmtree(stage, ignore_errors=True)


def run(job_path):
    job = _read_job(job_path)
    if job.get('mode') == 'archive':
        return _run_archive(job)
    base = os.path.abspath(job['base'])
    data_dir = os.path.abspath(job['data_dir'])
    op_id = job['id']
    verify_url = job.get('verify_url') or ue._verify_url()
    old_commit = job['from_commit']
    target_commit = job['target_commit']
    target_version = job['target_version']
    tag = job['tag']
    verify_timeout = float(job.get('verify_timeout') or 180)
    deps_changed = False
    deps_installed = False
    agent_deps_changed = False
    agent_deps_installed = False
    merged = False
    try:
        _log(base, '更新开始：%s %s → %s (%s)' %
             (job.get('from_version') or '?', old_commit[:12], target_version, tag))
        _op_update(data_dir, op_id, state='fetching', phase='正在拉取 Gitee 版本',
                   message='正在从 Gitee 取回 %s，不改变工作区…' % tag, pid=os.getpid())

        # 1) 工作区必须干净；检查后到真正合并前的变化也在这里拦住。
        dirty = _git(base, ['status', '--porcelain'], timeout=30)
        if dirty:
            raise ue.UpdateError('工作区有未提交修改，自动升级已暂停')
        head = _git(base, ['rev-parse', 'HEAD'], timeout=15)
        if old_commit and head != old_commit:
            raise ue.UpdateError('本地提交已变化（%s → %s），请重新检查更新' %
                                 (old_commit[:12], head[:12]))
        remote = job.get('remote') or 'gitee'

        # 2) 只取指定标签，并确认标签、提交、config.py 版本三者一致
        got, used_cached = _fetch_target(base, remote, tag, target_commit)
        if target_commit and got != target_commit:
            raise ue.UpdateError('Gitee 标签 %s 已移动（%s → %s），请重新检查更新' %
                                 (tag, target_commit[:12], got[:12]))
        conf = _git(base, ['show', '%s:config.py' % got], timeout=30)
        v_conf = ue.parse_config_version(conf)
        if v_conf != target_version:
            raise ue.UpdateError('标签 %s 的 config.py 版本是 %s，预期 %s' %
                                 (tag, v_conf, target_version))
        if ue.parse_version(target_version) < ue.parse_version(job.get('from_version') or '0.0.0'):
            raise ue.UpdateError('拒绝降级：目标版本 %s 小于当前 %s' %
                                 (target_version, job.get('from_version')))
        if got == head:
            raise ue.UpdateError('本地代码已经是目标标签 %s 的提交' % tag)
        p = _run(['git', 'merge-base', '--is-ancestor', head, got], base, timeout=30)
        if p.returncode != 0:
            raise ue.UpdateError('本地有 Gitee 尚未包含的提交（分叉），不能自动升级')

        # 依赖清单先比对，预检据此决定是否做 import 冒烟
        req_rel = _requirements_rel()
        old_req = ''
        try:
            old_req = _git(base, ['show', '%s:%s' % (head, req_rel)], timeout=15)
        except ue.UpdateError:
            pass
        new_req = ''
        try:
            new_req = _git(base, ['show', '%s:%s' % (got, req_rel)], timeout=15)
        except ue.UpdateError:
            pass
        deps_changed = _sha_text(old_req) != _sha_text(new_req)

        # S-588：新智能体的依赖清单（requirements-agent.txt）也一并比对
        old_agent_req = ''
        try:
            old_agent_req = _git(base, ['show', '%s:deploy/requirements-agent.txt' % head], timeout=15)
        except ue.UpdateError:
            pass
        new_agent_req = ''
        try:
            new_agent_req = _git(base, ['show', '%s:deploy/requirements-agent.txt' % got], timeout=15)
        except ue.UpdateError:
            pass
        agent_deps_changed = _sha_text(old_agent_req) != _sha_text(new_agent_req)

        # 2.5) 在临时目录预检目标版本；不动线上代码。失败时线上旧进程照常服务。
        _op_update(data_dir, op_id, state='checking', phase='正在预检新版本',
                   message='在临时目录检查 %s（pycheck%s），不触碰线上代码…' %
                           (tag, '' if deps_changed else ' + import app'))
        _preflight_target(base, target_commit, target_version, deps_changed)
        if used_cached:
            _log(base, '目标版本使用本地已取回对象；预检通过')

        # 3) 记录旧提交，再 fast-forward；备份用 git ref 保留旧提交入口
        _git(base, ['update-ref', 'refs/kb-backup/%s' % op_id, head], timeout=15)
        _op_update(data_dir, op_id, state='updating', phase='正在切换代码',
                   message='fast-forward 到 %s…' % target_commit[:12])
        p = _run(['git', 'merge', '--ff-only', got], base, timeout=120)
        if p.returncode != 0:
            raise ue.UpdateError('fast-forward 失败：%s' %
                                 (p.stderr or p.stdout)[-500:])
        merged = True
        _log(base, '代码已更新到 %s' % target_commit[:12])

        # 4) 依赖有变化才重装
        if deps_changed:
            _op_update(data_dir, op_id, state='installing_deps', phase='正在安装依赖',
                       message='%s 有变化，正在更新依赖…' % req_rel)
            p = _run([sys.executable, '-m', 'pip', 'install', '-q',
                      '-r', _requirements_path(base)], base, timeout=1800)
            if p.returncode != 0:
                raise ue.UpdateError('依赖安装失败：%s' %
                                     (p.stderr or p.stdout)[-700:])
            deps_installed = True
            _log(base, '依赖安装完成')

        if agent_deps_changed:
            _op_update(data_dir, op_id, state='installing_deps', phase='正在安装依赖',
                       message='requirements-agent.txt 有变化，正在更新新智能体依赖…')
            _install_agent_deps(base)
            agent_deps_installed = True
            _log(base, '新智能体依赖安装完成')

        # 5) 切换完成后再查一遍当前工作树的静态语法
        _op_update(data_dir, op_id, state='checking', phase='正在做升级前检查',
                   message='运行 pycheck，确认新代码不会一启动就报错…')
        p = _run([sys.executable, 'tools/pycheck.py'], base, timeout=300)
        _log(base, 'pycheck: %s' % ((p.stdout or p.stderr or '').strip()[-400:]))
        if p.returncode != 0:
            raise ue.UpdateError('静态检查未通过，不重启：%s' %
                                 (p.stdout or p.stderr)[-700:])

        # 6) 重启并验证；某次启动失败会再试一次，两次都失败才回滚
        cmd = _restart_cmd(base, job)
        _log(base, '重启命令：%s' % ' '.join(cmd))
        _restart_and_verify(base, data_dir, op_id, cmd, verify_url,
                            target_version, target_commit,
                            attempts=2, verify_timeout=verify_timeout,
                            extra_env=_restart_env(base, job))

        # 8) 完成：把检查状态也改成最新，避免界面还挂着“可升级”
        st = ue.read_status(data_dir)
        st.update({
            'state': 'up_to_date',
            'current_version': target_version,
            'latest_version': target_version,
            'latest_tag': tag,
            'remote_commit': target_commit,
            'update_available': False,
            'can_apply': False,
            'blocked_reason': '',
            'version_relation': 'same',
            'available_since': 0,
            'checked_at': ue._now(),
            'checked_at_text': ue._text_time(ue._now()),
            'error': '',
        })
        ue._write_json(ue._file(data_dir, 'status.json'), st)
        _op_update(data_dir, op_id, state='done', phase='升级完成',
                   message='已升级到 %s' % target_version,
                   result_version=target_version,
                   finished_at=ue._now(),
                   finished_at_text=ue._text_time(ue._now()),
                   error='', log_tail=_tail(base))
        _log(base, '升级完成：%s' % target_version)
        return 0
    except Exception as e:  # noqa: BLE001
        reason = ue._redact(str(e))
        _log(base, '升级失败：%s' % reason)
        rb_ok, rb_msg = True, ''
        if merged:
            rb_ok, rb_msg = _rollback(base, data_dir, op_id, job,
                                      old_commit, target_commit,
                                      deps_changed, deps_installed, verify_url,
                                      verify_timeout=verify_timeout,
                                      agent_deps_changed=agent_deps_changed,
                                      agent_deps_installed=agent_deps_installed)
            _log(base, '回滚：ok=%s %s' % (rb_ok, rb_msg))
        else:
            # 没合入新代码；但工作区可能在 fetch 前已干净，不需要改写。
            rb_msg = '未改动工作区'
        err = reason
        if merged:
            err += '；' + ('回滚成功' if rb_ok else '回滚失败：' + rb_msg)
        _op_update(data_dir, op_id, state='failed', phase='升级失败',
                   message='升级失败：%s' % reason,
                   error=err, rollback_ok=rb_ok, rollback_message=rb_msg,
                   finished_at=ue._now(),
                   finished_at_text=ue._text_time(ue._now()),
                   log_tail=_tail(base))
        return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--job', required=True)
    a = ap.parse_args()
    try:
        return run(a.job)
    except ue.UpdateError as e:
        print('升级任务无效：%s' % e, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
