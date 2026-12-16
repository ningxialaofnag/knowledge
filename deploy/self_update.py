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
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import update_engine as ue  # noqa: E402


def _log(base, msg):
    line = '%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg)
    print(line, flush=True)
    try:
        path = os.path.join(base, 'logs', 'update.log')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except OSError:
        pass


def _tail(base, n=24):
    path = os.path.join(base, 'logs', 'update.log')
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return ''.join(f.readlines()[-n:])[-4000:]
    except OSError:
        return ''


def _run(args, base, timeout=120):
    env = _base_env()
    return subprocess.run(args, cwd=base, capture_output=True, text=True,
                          timeout=timeout, env=env)


def _base_env():
    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    env['LC_ALL'] = 'C'
    env['LANG'] = 'C'
    return env


def _git(base, args, timeout=120):
    p = _run(['git'] + list(args), base, timeout=timeout)
    if p.returncode != 0:
        raise ue.UpdateError((p.stderr or p.stdout or '').strip()[-1000:] or
                             ('git 退出码 %s' % p.returncode))
    return (p.stdout or '').strip()


def _sha_text(text):
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()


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
        env = _base_env()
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
        p = subprocess.run([sys.executable, '-c', 'import app'], cwd=stage,
                           capture_output=True, text=True, timeout=180, env=env)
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
    for key in ('id', 'base', 'data_dir', 'tag', 'target_commit',
                'target_version', 'from_commit'):
        if not job.get(key):
            raise ue.UpdateError('升级任务缺少字段：%s' % key)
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


def _restart_cmd(base, job):
    custom = job.get('restart_cmd')
    if custom:
        return custom if isinstance(custom, list) else ['bash', '-lc', str(custom)]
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
                        target_version, target_commit, attempts=2, verify_timeout=180):
    """重启并验证新版本；失败自动再试一次，两次都失败才抛给回滚。"""
    last = ''
    for n in range(1, attempts + 1):
        _op_update(data_dir, op_id, state='restarting', phase='正在重启服务',
                   message='代码已就位，正在重启知识中枢（第 %d/%d 次，约 10–60 秒）…' %
                           (n, attempts))
        try:
            p = _run(cmd, base, timeout=600)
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
              deps_changed, deps_installed, verify_url, verify_timeout=180):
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
                      '-r', 'deploy/requirements-server.txt'], base, timeout=600)
            if p.returncode != 0:
                _log(base, '依赖回退失败（代码已回退）：%s' % (p.stderr or p.stdout)[-300:])
        except Exception as e:  # noqa: BLE001
            _log(base, '依赖回退异常（代码已回退）：%s' % e)
    last = ''
    for n in (1, 2):
        try:
            cmd = _restart_cmd(base, job)
            p = _run(cmd, base, timeout=600)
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


def run(job_path):
    job = _read_job(job_path)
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
        old_req = ''
        try:
            old_req = _git(base, ['show', '%s:deploy/requirements-server.txt' % head], timeout=15)
        except ue.UpdateError:
            pass
        new_req = ''
        try:
            new_req = _git(base, ['show', '%s:deploy/requirements-server.txt' % got], timeout=15)
        except ue.UpdateError:
            pass
        deps_changed = _sha_text(old_req) != _sha_text(new_req)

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
                       message='requirements-server.txt 有变化，正在更新依赖…')
            p = _run([sys.executable, '-m', 'pip', 'install', '-q',
                      '-r', 'deploy/requirements-server.txt'], base, timeout=1800)
            if p.returncode != 0:
                raise ue.UpdateError('依赖安装失败：%s' %
                                     (p.stderr or p.stdout)[-700:])
            deps_installed = True
            _log(base, '依赖安装完成')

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
                            attempts=2, verify_timeout=verify_timeout)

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
                                      verify_timeout=verify_timeout)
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
