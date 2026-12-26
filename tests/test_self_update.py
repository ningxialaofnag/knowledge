#!/usr/bin/env python3
"""tests/test_self_update.py — 自动升级执行器（部署在独立进程里的那一段）回归。

用临时 git 仓库模拟“正在运行的安装”，用本地 HTTP 服务模拟 /api/version，
验证：fast-forward、重启验证、失败自动回滚。不会碰生产服务。
跑法：./venv/bin/python tests/test_self_update.py
"""
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import update_engine as ue  # noqa: E402


def run(args, cwd=None, check=True, timeout=60):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                       env={**os.environ, 'GIT_TERMINAL_PROMPT': '0',
                            'GIT_AUTHOR_NAME': 'kb-test', 'GIT_AUTHOR_EMAIL': 't@t',
                            'GIT_COMMITTER_NAME': 'kb-test', 'GIT_COMMITTER_EMAIL': 't@t'})
    if check and r.returncode != 0:
        raise AssertionError('%s failed: %s' % (args, r.stderr or r.stdout))
    return r


def read_text(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


FAKE_SERVER = r'''
import json, re, subprocess, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
repo, port = sys.argv[1], int(sys.argv[2])
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path not in ("/api/version", "/api/version/"):
            self.send_response(404); self.end_headers(); return
        txt = open(repo + "/config.py", encoding="utf-8").read()
        m = re.search(r"VERSION\s*=\s*_env\('KB_VERSION',\s*'([0-9.]+)'\)", txt)
        commit = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
        body = json.dumps({"ok": True, "version": m.group(1) if m else "", "commit": commit}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
'''


class SelfUpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='kb-selfupd-')
        self.remote = os.path.join(self.tmp, 'remote.git')
        self.seed = os.path.join(self.tmp, 'seed')
        self.work = os.path.join(self.tmp, 'work')
        self.data = os.path.join(self.tmp, 'data')
        self.marker = os.path.join(self.tmp, 'restart.marker')
        os.makedirs(self.seed)
        os.makedirs(self.data)
        run(['git', 'init', '-q', '--initial-branch=main'], self.seed)
        run(['git', 'init', '-q', '--bare', self.remote], self.tmp)
        run(['git', 'remote', 'add', 'origin', self.remote], self.seed)
        self._write_tree(seed := self.seed, '0.0.81')
        run(['git', 'add', '-A'], seed)
        run(['git', 'commit', '-qm', 'v0.0.81'], seed)
        run(['git', 'tag', 'v0.0.81'], seed)
        run(['git', 'push', '-q', '-u', 'origin', 'main'], seed)
        run(['git', 'push', '-q', 'origin', 'v0.0.81'], seed)
        run(['git', 'clone', '-q', '-b', 'main', self.remote, self.work], self.tmp)
        self.old_commit = run(['git', 'rev-parse', 'HEAD'], self.work).stdout.strip()

        # 模拟 Gitee 上有 0.0.82 / 0.0.83（坏）/ 0.0.84 三个版本
        self._write_tree(self.seed, '0.0.82', extra='ok')
        run(['git', 'add', '-A'], self.seed)
        run(['git', 'commit', '-qm', 'v0.0.82'], self.seed)
        run(['git', 'tag', 'v0.0.82'], self.seed)
        self.good_commit = run(['git', 'rev-parse', 'HEAD'], self.seed).stdout.strip()
        run(['git', 'push', '-q', 'origin', 'main'], self.seed)
        run(['git', 'push', '-q', 'origin', 'v0.0.82'], self.seed)
        self._write_tree(self.seed, '0.0.83', extra='bad')
        run(['git', 'add', '-A'], self.seed)
        run(['git', 'commit', '-qm', 'v0.0.83 broken'], self.seed)
        run(['git', 'tag', 'v0.0.83'], self.seed)
        self.bad_commit = run(['git', 'rev-parse', 'HEAD'], self.seed).stdout.strip()
        run(['git', 'push', '-q', 'origin', 'main'], self.seed)
        run(['git', 'push', '-q', 'origin', 'v0.0.83'], self.seed)
        # 0.0.84 是修好 bad.py 的下一版，用来测“新版启动失败后回滚”
        self._write_tree(self.seed, '0.0.84', extra='ok')
        bad_py = os.path.join(self.seed, 'bad.py')
        if os.path.exists(bad_py):
            os.remove(bad_py)
        run(['git', 'add', '-A'], self.seed)
        run(['git', 'commit', '-qm', 'v0.0.84'], self.seed)
        run(['git', 'tag', 'v0.0.84'], self.seed)
        self.good84_commit = run(['git', 'rev-parse', 'HEAD'], self.seed).stdout.strip()
        run(['git', 'push', '-q', 'origin', 'main'], self.seed)
        run(['git', 'push', '-q', 'origin', 'v0.0.84'], self.seed)

        # 本地 HTTP 服务模拟运行中的 app：/api/version 跟当前仓库 HEAD 走
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        self.port = s.getsockname()[1]
        s.close()
        server_py = os.path.join(self.tmp, 'fake_server.py')
        with open(server_py, 'w', encoding='utf-8') as f:
            f.write(FAKE_SERVER)
        self.server = subprocess.Popen([sys.executable, server_py, self.work, str(self.port)],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                urllib.request.urlopen('http://127.0.0.1:%d/api/version' % self.port, timeout=1).read()
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.1)
        else:
            self.fail('fake health server did not start')

    def tearDown(self):
        try:
            self.server.terminate()
            self.server.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_tree(self, repo, version, extra=''):
        with open(os.path.join(repo, 'config.py'), 'w', encoding='utf-8') as f:
            f.write("import os\n\n"
                    "def _env(name, default):\n"
                    "    return os.environ.get(name, default)\n\n"
                    "VERSION = _env('KB_VERSION', '%s')\n" % version)
        with open(os.path.join(repo, 'CHANGELOG.md'), 'w', encoding='utf-8') as f:
            f.write('# Changelog\n\n## [%s] - 2026-12-16\n\n- test\n' % version)
        os.makedirs(os.path.join(repo, 'deploy'), exist_ok=True)
        with open(os.path.join(repo, 'deploy', 'requirements-server.txt'), 'w') as f:
            f.write('pyflakes\n')
        os.makedirs(os.path.join(repo, 'tools'), exist_ok=True)
        shutil.copy(os.path.join(BASE, 'tools', 'pycheck.py'),
                    os.path.join(repo, 'tools', 'pycheck.py'))
        with open(os.path.join(repo, 'app.py'), 'w', encoding='utf-8') as f:
            f.write("# minimal app for import preflight tests\n")
        with open(os.path.join(repo, '.gitignore'), 'w') as f:
            f.write('__pycache__/\nlogs/\ndata/\n*.pyc\n')
        if extra == 'ok':
            with open(os.path.join(repo, 'ok.py'), 'w', encoding='utf-8') as f:
                f.write('VALUE = 82\n')
        elif extra == 'bad':
            with open(os.path.join(repo, 'bad.py'), 'w', encoding='utf-8') as f:
                f.write('def broken(:\n')

    def _add_version(self, version, agent_req, extra='ok'):
        """在 seed 仓库追加一个带 requirements-agent.txt 的新版本并推到远端。"""
        self._write_tree(self.seed, version, extra=extra)
        with open(os.path.join(self.seed, 'deploy', 'requirements-agent.txt'), 'w',
                  encoding='utf-8') as f:
            f.write(agent_req)
        run(['git', 'add', '-A'], self.seed)
        run(['git', 'commit', '-qm', 'v%s' % version], self.seed)
        run(['git', 'tag', 'v%s' % version], self.seed)
        run(['git', 'push', '-q', 'origin', 'main'], self.seed)
        run(['git', 'push', '-q', 'origin', 'v%s' % version], self.seed)
        return run(['git', 'rev-parse', 'HEAD'], self.seed).stdout.strip()

    def _fake_agent_python(self):
        """假的 agent-venv python：只记录被怎么调用，不真的 pip install。"""
        d = os.path.join(self.tmp, 'fake-agent-venv', 'bin')
        os.makedirs(d, exist_ok=True)
        py = os.path.join(d, 'python')
        self.agent_log = os.path.join(self.tmp, 'fake-agent-pip.log')
        with open(py, 'w', encoding='utf-8') as f:
            f.write('#!/bin/sh\n')
            f.write('echo "$@" >> "%s"\n' % self.agent_log)
            f.write('exit 0\n')
        os.chmod(py, 0o755)
        return py

    def _agent_pip_calls(self):
        if not os.path.exists(self.agent_log):
            return []
        return [x for x in read_text(self.agent_log).splitlines() if x.strip()]

    def test_git_upgrade_installs_changed_agent_requirements(self):
        # S-588：git 源码模式同样要在 requirements-agent.txt 变化时装进 agent-venv；
        # 清单未变则不再重复安装。
        c85 = self._add_version('0.0.85', 'new-agent-pkg==2.0\n')
        c86 = self._add_version('0.0.86', 'new-agent-pkg==2.0\n')
        self._fake_agent_python()
        os.environ['KB_AGENT_PY'] = os.path.join(self.tmp, 'fake-agent-venv', 'bin', 'python')
        try:
            p, job = self._job('0.0.85', 'v0.0.85', c85, '0.0.81', self.old_commit)
            r = self._worker(p)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            calls = self._agent_pip_calls()
            self.assertEqual(len(calls), 1, calls)
            self.assertIn('-r deploy/requirements-agent.txt', calls[0])
            self.assertEqual(run(['git', 'rev-parse', 'HEAD'], self.work).stdout.strip(), c85)

            p2, job2 = self._job('0.0.86', 'v0.0.86', c86, '0.0.85', c85)
            r2 = self._worker(p2)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertEqual(len(self._agent_pip_calls()), 1, '依赖清单没变不该重装')
        finally:
            os.environ.pop('KB_AGENT_PY', None)

    def test_git_rollback_restores_agent_requirements(self):
        # S-588：新智能体依赖已更新、随后新版启动失败 → 代码回滚后也要按旧清单装回
        c87 = self._add_version('0.0.87', 'new-agent-pkg==2.0\n')
        fail_new = [
            'bash', '-c',
            'cd "$1" || exit 1\n'
            'if grep -q "\'0.0.87\'" config.py; then exit 1; fi\n'
            'echo restarted >> "$2"\n',
            'x', self.work, self.marker,
        ]
        self._fake_agent_python()
        os.environ['KB_AGENT_PY'] = os.path.join(self.tmp, 'fake-agent-venv', 'bin', 'python')
        try:
            p, job = self._job('0.0.87', 'v0.0.87', c87, '0.0.81', self.old_commit,
                               restart_cmd=fail_new)
            r = self._worker(p)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertEqual(run(['git', 'rev-parse', 'HEAD'], self.work).stdout.strip(),
                             self.old_commit)
            op = self._read_op()
            self.assertEqual(op['state'], 'failed')
            self.assertTrue(op.get('rollback_ok'), op.get('error'))
            calls = self._agent_pip_calls()
            self.assertGreaterEqual(len(calls), 2, calls)
            self.assertIn('-r deploy/requirements-agent.txt', calls[-1])
        finally:
            os.environ.pop('KB_AGENT_PY', None)

    def _job(self, target_version, tag, target_commit, from_version, from_commit,
             restart_cmd=None):
        job = {
            'id': 'test-' + target_version,
            'base': self.work,
            'data_dir': self.data,
            'remote': 'origin',
            'tag': tag,
            'target_commit': target_commit,
            'target_version': target_version,
            'from_version': from_version,
            'from_commit': from_commit,
            'verify_url': 'http://127.0.0.1:%d/api/version' % self.port,
            'restart_cmd': restart_cmd if restart_cmd is not None else
                           ['bash', '-c', 'echo restarted >> %s' % shlex.quote(self.marker)],
            'reason': 'test',
        }
        path = os.path.join(self.tmp, 'job-%s.json' % target_version)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(job, f, ensure_ascii=False)
        return path, job

    def _worker(self, jobpath):
        return run([sys.executable, os.path.join(BASE, 'deploy', 'self_update.py'),
                    '--job', jobpath], cwd=BASE, check=False, timeout=300)

    def _read_op(self):
        return ue.read_operation(self.data)

    def test_fast_forward_then_preflight_rejects_bad_version(self):
        p, job = self._job('0.0.82', 'v0.0.82', self.good_commit, '0.0.81', self.old_commit)
        r = self._worker(p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(run(['git', 'rev-parse', 'HEAD'], self.work).stdout.strip(), self.good_commit)
        op = self._read_op()
        self.assertEqual(op['state'], 'done')
        self.assertEqual(op['result_version'], '0.0.82')
        self.assertIn('restarted', read_text(self.marker))
        self.assertEqual(ue.read_status(self.data)['state'], 'up_to_date')

        # 下一版故意带语法错误：预检 pycheck 失败，必须不切代码、不重启
        p2, job2 = self._job('0.0.83', 'v0.0.83', self.bad_commit, '0.0.82', self.good_commit)
        r2 = self._worker(p2)
        self.assertEqual(r2.returncode, 1, r2.stdout + r2.stderr)
        self.assertEqual(run(['git', 'rev-parse', 'HEAD'], self.work).stdout.strip(), self.good_commit)
        op2 = self._read_op()
        self.assertEqual(op2['state'], 'failed')
        self.assertEqual(read_text(os.path.join(self.work, 'config.py')).count("'0.0.82'"), 1)
        self.assertEqual(read_text(self.marker).count('restarted'), 1)
        self.assertFalse(os.path.exists(os.path.join(self.work, 'bad.py')))

    def test_rollback_when_new_start_fails(self):
        # 模拟“新版本 0.0.84 启动失败、旧版 0.0.81 能启动”：只让 0.0.84 的重启命令失败一次。
        fail_new = [
            'bash', '-c',
            'cd "$1" || exit 1\n'
            'if grep -q "\'0.0.84\'" config.py; then exit 1; fi\n'
            'echo restarted >> "$2"\n',
            'x', self.work, self.marker,
        ]
        p, job = self._job('0.0.84', 'v0.0.84', self.good84_commit,
                           '0.0.81', self.old_commit, restart_cmd=fail_new)
        r = self._worker(p)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(run(['git', 'rev-parse', 'HEAD'], self.work).stdout.strip(), self.old_commit)
        op = self._read_op()
        self.assertEqual(op['state'], 'failed')
        self.assertTrue(op.get('rollback_ok'))
        self.assertEqual(read_text(os.path.join(self.work, 'config.py')).count("'0.0.81'"), 1)
        self.assertTrue(os.path.exists(self.marker))

    def test_uses_prefetched_tag_when_gitee_is_unreachable(self):
        # 模拟检查阶段已取回目标标签，随后点“升级”时 Gitee 暂时连不上：
        # 拉取失败应退回本地 refs/kb-update/tag，升级仍然完成（不碰旧服务）。
        run(['git', 'fetch', '--no-tags', 'origin',
             '+refs/tags/v0.0.82:refs/kb-update/tag'], self.work)
        dead = self.remote + '.unreachable'
        os.rename(self.remote, dead)
        try:
            p, job = self._job('0.0.82', 'v0.0.82', self.good_commit,
                               '0.0.81', self.old_commit)
            r = self._worker(p)
        finally:
            os.rename(dead, self.remote)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(run(['git', 'rev-parse', 'HEAD'], self.work).stdout.strip(), self.good_commit)
        op = self._read_op()
        self.assertEqual(op['state'], 'done')
        self.assertIn('Gitee 暂时不可达', r.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=2)
