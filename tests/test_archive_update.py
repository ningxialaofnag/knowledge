#!/usr/bin/env python3
"""tests/test_archive_update.py — macOS 安装包版（无 .git）的 Gitee 归档升级。

验证：识别 archive 模式、按标签判断更新（不联网，mock 远端）、下载 zip 归档
→ 预检 → 只换程序文件（data/runtime 不动）→ 重启验证 → 失败自动恢复旧程序。
跑法：./venv/bin/python tests/test_archive_update.py
"""
import json
import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import zipfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import update_engine as ue  # noqa: E402

REPO_KB_SHELL = os.path.join(BASE, 'mac', 'KBShell')


FAKE_SERVER = r'''
import json, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
base, port = sys.argv[1], int(sys.argv[2])
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        try:
            txt = open(base + "/config.py", encoding="utf-8").read()
            m = re.search(r"VERSION\s*=\s*_env\('KB_VERSION',\s*'([0-9.]+)'\)", txt)
            ver = m.group(1) if m else ""
            commit = ""
            try:
                commit = json.load(open(base + "/.kb-release.json", encoding="utf-8")).get("commit", "")
            except Exception:
                commit = ""
        except Exception:
            ver, commit = "", ""
        body = json.dumps({"ok": True, "version": ver, "commit": commit}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
'''


def write_config(root, version):
    with open(os.path.join(root, 'config.py'), 'w', encoding='utf-8') as f:
        f.write("import os\n\n"
                "def _env(name, default):\n"
                "    return os.environ.get(name, default)\n\n"
                "VERSION = _env('KB_VERSION', '%s')\n" % version)


def repo_shell_bytes():
    with open(REPO_KB_SHELL, 'rb') as f:
        return f.read()


def old_shell_bytes():
    """与仓库新壳字节不同、但大小/Mach-O 魔数仍有效的“旧壳”。"""
    data = bytearray(repo_shell_bytes())
    data[-1] ^= 0xff
    return bytes(data)


def write_app_bundle(home, exe_bytes=None, version='0.0.81',
                     bundle_id='trim.knowledgehub.app', executable='知识中枢'):
    """在隔离 HOME 下造一个模拟的 ~/Applications/知识中枢.app。"""
    app = os.path.join(home, 'Applications', '知识中枢.app')
    os.makedirs(os.path.join(app, 'Contents', 'MacOS'), exist_ok=True)
    os.makedirs(os.path.join(app, 'Contents', 'Resources'), exist_ok=True)
    if executable is not None:
        exe = os.path.join(app, 'Contents', 'MacOS', executable)
        with open(exe, 'wb') as f:
            f.write(exe_bytes if exe_bytes is not None else old_shell_bytes())
        os.chmod(exe, 0o755)
    info = {
        'CFBundleIdentifier': bundle_id,
        'CFBundleShortVersionString': version,
        'CFBundleVersion': version,
        'CFBundleIconFile': 'AppIcon',
    }
    if executable is not None:
        info['CFBundleExecutable'] = executable
    with open(os.path.join(app, 'Contents', 'Info.plist'), 'wb') as f:
        plistlib.dump(info, f)
    with open(os.path.join(app, 'Contents', 'Resources', 'AppIcon.icns'), 'wb') as f:
        f.write(b'old-icon')
    return app


def read_plist(app):
    with open(os.path.join(app, 'Contents', 'Info.plist'), 'rb') as f:
        return plistlib.load(f)


def self_update_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'kb_self_update', os.path.join(BASE, 'deploy', 'self_update.py'))
    su = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(su)
    return su


class ArchiveUpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='kb-archive-test-')
        # 测试必须隔离 HOME：不碰真实 ~/Applications 与真实 Support 目录。
        self._old_home = os.environ.get('HOME')
        os.environ['HOME'] = os.path.join(self.tmp, 'home')
        os.makedirs(os.environ['HOME'], exist_ok=True)
        self.base = os.path.join(self.tmp, 'base')
        self.data = os.path.join(self.tmp, 'data')
        os.makedirs(os.path.join(self.base, 'mac'))
        os.makedirs(os.path.join(self.base, 'deploy'))
        os.makedirs(os.path.join(self.base, 'tools'))
        os.makedirs(os.path.join(self.base, 'logs'))
        os.makedirs(os.path.join(self.base, 'runtime'))
        os.makedirs(os.path.join(self.base, 'data'))
        os.makedirs(self.data)
        # 标记为 macOS 安装包目录（没有 .git，但有 mac/kbctl + mac/env.mac.sh）
        for name in ('kbctl', 'env.mac.sh', 'install.sh'):
            with open(os.path.join(self.base, 'mac', name), 'w') as f:
                f.write('#!/bin/bash\n' if name != 'env.mac.sh' else '# env\n')
        write_config(self.base, '0.0.81')
        with open(os.path.join(self.base, 'CHANGELOG.md'), 'w', encoding='utf-8') as f:
            f.write('# Changelog\n\n## [0.0.81] - 2026-12-16\n\n- old\n')
        with open(os.path.join(self.base, 'app.py'), 'w', encoding='utf-8') as f:
            f.write('# minimal app\n')
        with open(os.path.join(self.base, 'deploy', 'requirements-server.txt'), 'w') as f:
            f.write('pyflakes\n')
        shutil.copy(os.path.join(BASE, 'tools', 'pycheck.py'),
                    os.path.join(self.base, 'tools', 'pycheck.py'))
        # 运行数据 / 运行时必须有不可覆盖的哨兵
        with open(os.path.join(self.base, 'data', 'keep.txt'), 'w') as f:
            f.write('user-data')
        with open(os.path.join(self.base, 'runtime', 'keep.txt'), 'w') as f:
            f.write('runtime')

    def tearDown(self):
        for srv in getattr(self, 'servers', []):
            try:
                srv.terminate()
                srv.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
        if self._old_home is None:
            os.environ.pop('HOME', None)
        else:
            os.environ['HOME'] = self._old_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _server(self):
        import socket
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()
        sp = os.path.join(self.tmp, 'fake_server.py')
        if not os.path.exists(sp):
            with open(sp, 'w', encoding='utf-8') as f:
                f.write(FAKE_SERVER)
        p = subprocess.Popen([sys.executable, sp, self.base, str(port)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.servers = getattr(self, 'servers', []) + [p]
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                urllib.request.urlopen('http://127.0.0.1:%d/api/version' % port, timeout=1).read()
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.1)
        else:
            self.fail('fake version server did not start')
        return port

    def _zip(self, version, app_src='# minimal app\n', evil_data=False, agent_req=None,
             shell=None, icon=None):
        root = os.path.join(self.tmp, 'arch-%s' % version, 'knowledge-v%s' % version)
        os.makedirs(os.path.join(root, 'deploy'), exist_ok=True)
        os.makedirs(os.path.join(root, 'tools'), exist_ok=True)
        os.makedirs(os.path.join(root, 'mac'), exist_ok=True)
        write_config(root, version)
        with open(os.path.join(root, 'CHANGELOG.md'), 'w', encoding='utf-8') as f:
            f.write('# Changelog\n\n## [%s] - 2026-12-18\n\n- new %s\n' % (version, version))
        with open(os.path.join(root, 'app.py'), 'w', encoding='utf-8') as f:
            f.write(app_src)
        with open(os.path.join(root, 'new_module.py'), 'w', encoding='utf-8') as f:
            f.write('VALUE = %r\n' % version)
        with open(os.path.join(root, 'deploy', 'requirements-server.txt'), 'w') as f:
            f.write('pyflakes\n')
        if agent_req is not None:
            with open(os.path.join(root, 'deploy', 'requirements-agent.txt'), 'w') as f:
                f.write(agent_req)
        shutil.copy(os.path.join(BASE, 'tools', 'pycheck.py'),
                    os.path.join(root, 'tools', 'pycheck.py'))
        with open(os.path.join(root, 'mac', 'kbctl'), 'w') as f:
            f.write('#!/bin/bash\necho kbctl-%s\n' % version)
        with open(os.path.join(root, 'mac', 'env.mac.sh'), 'w') as f:
            f.write('# env\n')
        with open(os.path.join(root, 'mac', 'install.sh'), 'w') as f:
            f.write('#!/bin/bash\n')
        if shell is not None:
            shell_path = os.path.join(root, 'mac', 'KBShell')
            with open(shell_path, 'wb') as f:
                f.write(shell)
            # 模拟 Gitee zip 不保可执行位：解压后要靠 Mach-O 魔数补回 755
            os.chmod(shell_path, 0o644)
        if icon is not None:
            with open(os.path.join(root, 'mac', 'AppIcon.icns'), 'wb') as f:
                f.write(icon)
        zpath = os.path.join(self.tmp, 'v%s.zip' % version)
        with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as zf:
            for dp, _dns, fns in os.walk(root):
                for fn in fns:
                    fp = os.path.join(dp, fn)
                    rel = os.path.relpath(fp, os.path.dirname(root))
                    zf.write(fp, rel)
            if evil_data:
                zf.writestr('knowledge-v%s/data/evil.txt' % version, 'must not overwrite')
                zf.writestr('knowledge-v%s/runtime/evil.txt' % version, 'must not overwrite')
        return 'file://' + zpath

    def _job(self, port, url, target_version, commit, from_version='0.0.81',
             restart_cmd=None):
        job = {
            'id': 'arch-' + target_version,
            'mode': 'archive',
            'base': self.base,
            'data_dir': self.data,
            'tag': 'v' + target_version,
            'target_commit': commit,
            'target_version': target_version,
            'from_version': from_version,
            'from_commit': '',
            'verify_url': 'http://127.0.0.1:%d/api/version' % port,
            'archive_url': url,
            'reason': 'test',
            'restart_cmd': restart_cmd if restart_cmd is not None
                           else ['bash', '-c', 'echo restarted >> %s' %
                                 os.path.join(self.tmp, 'restart.marker')],
        }
        path = os.path.join(self.tmp, 'job-%s.json' % target_version)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(job, f, ensure_ascii=False)
        return path

    def _worker(self, jobpath):
        return subprocess.run([sys.executable, os.path.join(BASE, 'deploy', 'self_update.py'),
                               '--job', jobpath], cwd=BASE, capture_output=True,
                              text=True, timeout=300)

    def test_installation_info_detects_mac_archive(self):
        info = ue.installation_info(self.base)
        self.assertTrue(info['supported'])
        self.assertEqual(info['mode'], 'archive')

    def test_evaluate_archive_offline(self):
        old = (ue._ls_remote_tags_any, ue._http_get_text)
        try:
            ue._ls_remote_tags_any = lambda remote_url=None: [
                ((0, 0, 81), 'v0.0.81', 'b' * 40),
                ((0, 0, 82), 'v0.0.82', 'a' * 40),
            ]

            def fake_get(url, timeout=30, limit=0):
                if url.endswith('config.py'):
                    return "VERSION = _env('KB_VERSION', '0.0.82')"
                return '## [0.0.82] - x\n\n- 归档升级\n'
            ue._http_get_text = fake_get
            r = ue._evaluate_archive(self.base, '0.0.81')
            self.assertEqual(r['mode'], 'archive')
            self.assertTrue(r['supported'])
            self.assertEqual(r['latest_version'], '0.0.82')
            self.assertTrue(r['update_available'])
            self.assertTrue(r['can_apply'])
            self.assertIn('归档升级', r['release_notes'])

            # 同版本、本机已记录同一 commit → 已是最新
            ue._write_release_marker(self.base, '0.0.82', 'v0.0.82', 'a' * 40)
            r2 = ue._evaluate_archive(self.base, '0.0.82')
            self.assertEqual(r2['state'], 'up_to_date')
            self.assertFalse(r2['update_available'])

            # 同版本但标签补发了新 commit → 可更新
            ue._write_release_marker(self.base, '0.0.82', 'v0.0.82', 'c' * 40)
            r3 = ue._evaluate_archive(self.base, '0.0.82')
            self.assertTrue(r3['update_available'])

            # 本地高于远端 → local_ahead，不能再升
            r4 = ue._evaluate_archive(self.base, '0.0.95')
            self.assertEqual(r4['state'], 'local_ahead')
            self.assertFalse(r4['update_available'])
        finally:
            ue._ls_remote_tags_any, ue._http_get_text = old

    def test_apply_archive_replaces_code_keeps_data(self):
        port = self._server()
        url = self._zip('0.0.82', evil_data=True)
        commit = 'a' * 40
        jobpath = self._job(port, url, '0.0.82', commit)
        r = self._worker(jobpath)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("VERSION = _env('KB_VERSION', '0.0.82')",
                      open(os.path.join(self.base, 'config.py'), encoding='utf-8').read())
        marker = json.load(open(os.path.join(self.base, '.kb-release.json'), encoding='utf-8'))
        self.assertEqual(marker['commit'], commit)
        self.assertEqual(marker['tag'], 'v0.0.82')
        self.assertIn('new_module.py', os.listdir(self.base))
        # 数据 / 运行时未被动过，归档里的 data/、runtime/ 不会铺进来
        self.assertEqual(open(os.path.join(self.base, 'data', 'keep.txt')).read(), 'user-data')
        self.assertEqual(open(os.path.join(self.base, 'runtime', 'keep.txt')).read(), 'runtime')
        self.assertFalse(os.path.exists(os.path.join(self.base, 'data', 'evil.txt')))
        self.assertFalse(os.path.exists(os.path.join(self.base, 'runtime', 'evil.txt')))
        op = ue.read_operation(self.data)
        self.assertEqual(op['state'], 'done')
        self.assertTrue(op.get('result_version') == '0.0.82')

    def test_archive_upgrade_ignores_dangling_symlink_in_program_tree(self):
        # S-578：安装目录里可能有悬空链接（如 docs/shots -> ../shots）；备份清单
        # 不能把它当普通文件 copy，否则升级在替换程序文件前就 FileNotFoundError。
        os.makedirs(os.path.join(self.base, 'docs'), exist_ok=True)
        link = os.path.join(self.base, 'docs', 'shots')
        os.symlink('../shots', link)
        self.assertTrue(os.path.islink(link))
        self.assertFalse(os.path.exists(link))
        port = self._server()
        url = self._zip('0.0.82')
        commit = 'a' * 40
        jobpath = self._job(port, url, '0.0.82', commit)
        r = self._worker(jobpath)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("VERSION = _env('KB_VERSION', '0.0.82')",
                      open(os.path.join(self.base, 'config.py'), encoding='utf-8').read())
        marker = json.load(open(os.path.join(self.base, '.kb-release.json'), encoding='utf-8'))
        self.assertEqual(marker['commit'], commit)
        # 链接保持原位、不跟随、不复制；data/runtime 哨兵不变
        self.assertTrue(os.path.islink(link))
        self.assertEqual(os.readlink(link), '../shots')
        self.assertEqual(open(os.path.join(self.base, 'data', 'keep.txt')).read(), 'user-data')
        self.assertEqual(open(os.path.join(self.base, 'runtime', 'keep.txt')).read(), 'runtime')

    def _fake_agent_python(self, exit_code=0):
        """假的 agent-venv python：只记录被怎么调用（不真的 pip install）。"""
        d = os.path.join(self.base, 'runtime', 'agent-venv', 'bin')
        os.makedirs(d, exist_ok=True)
        py = os.path.join(d, 'python')
        with open(py, 'w', encoding='utf-8') as f:
            f.write('#!/bin/sh\n')
            f.write('echo "$@" >> "%s"\n' % self._agent_log())
            f.write('exit %d\n' % exit_code)
        os.chmod(py, 0o755)
        return py

    def _agent_log(self):
        return os.path.join(self.tmp, 'agent-pip.log')

    def test_archive_upgrade_installs_changed_agent_requirements(self):
        # S-588：requirements-agent.txt 变了必须装进新智能体自己的 venv（S-194 选项 (a)
        # 发布后，自升级才会把 PyObjC 装进 runtime/agent-venv）。
        with open(os.path.join(self.base, 'deploy', 'requirements-agent.txt'), 'w') as f:
            f.write('old-agent-pkg==1.0\n')
        self._fake_agent_python()
        port = self._server()
        url = self._zip('0.0.82', agent_req='new-agent-pkg==2.0\n')
        jobpath = self._job(port, url, '0.0.82', 'a' * 40)
        r = self._worker(jobpath)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        log = open(self._agent_log(), encoding='utf-8').read()
        self.assertIn('pip install', log)
        self.assertIn('-r deploy/requirements-agent.txt', log)
        self.assertIn('新智能体依赖安装完成', r.stdout)

    def test_archive_upgrade_skips_unchanged_agent_requirements(self):
        with open(os.path.join(self.base, 'deploy', 'requirements-agent.txt'), 'w') as f:
            f.write('same-agent-pkg==1.0\n')
        self._fake_agent_python()
        port = self._server()
        url = self._zip('0.0.82', agent_req='same-agent-pkg==1.0\n')
        jobpath = self._job(port, url, '0.0.82', 'a' * 40)
        r = self._worker(jobpath)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self._agent_log()))

    def test_archive_upgrade_agent_deps_failure_rolls_back(self):
        with open(os.path.join(self.base, 'deploy', 'requirements-agent.txt'), 'w') as f:
            f.write('old-agent-pkg==1.0\n')
        self._fake_agent_python(exit_code=1)
        port = self._server()
        url = self._zip('0.0.82', agent_req='new-agent-pkg==2.0\n')
        jobpath = self._job(port, url, '0.0.82', 'a' * 40)
        r = self._worker(jobpath)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("KB_VERSION', '0.0.81'",
                      open(os.path.join(self.base, 'config.py'), encoding='utf-8').read())
        self.assertFalse(os.path.exists(os.path.join(self.base, 'new_module.py')))
        op = ue.read_operation(self.data)
        self.assertEqual(op['state'], 'failed')
        self.assertTrue(op.get('rollback_ok'), op.get('error'))

    def test_archive_upgrade_passes_pycheck_with_runtime_site_packages(self):
        # S-582：安装版的运行时依赖在 <base>/runtime/.../site-packages 下；归档
        # 替换后的 pycheck 不能把第三方 Python 2 兼容文件当成项目语法错误。
        rt = os.path.join(self.base, 'runtime', 'agent-venv', 'lib', 'python3.12', 'site-packages', 'aenum')
        os.makedirs(rt, exist_ok=True)
        bad = os.path.join(rt, '_py2.py')
        with open(bad, 'w', encoding='utf-8') as f:
            f.write('print "python2 only"\n')
        port = self._server()
        url = self._zip('0.0.82')
        jobpath = self._job(port, url, '0.0.82', 'a' * 40)
        r = self._worker(jobpath)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("VERSION = _env('KB_VERSION', '0.0.82')",
                      open(os.path.join(self.base, 'config.py'), encoding='utf-8').read())
        self.assertEqual(open(bad, encoding='utf-8').read(), 'print "python2 only"\n')
        self.assertEqual(open(os.path.join(self.base, 'data', 'keep.txt')).read(), 'user-data')

    def test_bad_archive_preflight_leaves_code_untouched(self):
        port = self._server()
        url = self._zip('0.0.82', app_src='def broken(:\n')
        jobpath = self._job(port, url, '0.0.82', 'a' * 40)
        r = self._worker(jobpath)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("KB_VERSION', '0.0.81'",
                      open(os.path.join(self.base, 'config.py'), encoding='utf-8').read())
        self.assertFalse(os.path.exists(os.path.join(self.base, '.kb-release.json')))
        self.assertEqual(ue.read_operation(self.data)['state'], 'failed')
        self.assertTrue(ue.read_operation(self.data).get('rollback_ok'))

    def test_restart_failure_rolls_back_program_files(self):
        port = self._server()
        url = self._zip('0.0.82')
        # 前两次（新版启动尝试）失败，回滚那次成功
        cnt = os.path.join(self.tmp, 'restart-count')
        bad_restart = ['bash', '-c',
                       'n=$(cat %s 2>/dev/null || echo 0); n=$((n+1)); echo $n > %s; '
                       'if [ "$n" -le 2 ]; then exit 7; fi; exit 0' % (cnt, cnt)]
        jobpath = self._job(port, url, '0.0.82', 'a' * 40, restart_cmd=bad_restart)
        r = self._worker(jobpath)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("KB_VERSION', '0.0.81'",
                      open(os.path.join(self.base, 'config.py'), encoding='utf-8').read())
        self.assertFalse(os.path.exists(os.path.join(self.base, 'new_module.py')))
        self.assertFalse(os.path.exists(os.path.join(self.base, '.kb-release.json')))
        self.assertEqual(open(os.path.join(self.base, 'data', 'keep.txt')).read(), 'user-data')
        op = ue.read_operation(self.data)
        self.assertEqual(op['state'], 'failed')
        self.assertTrue(op.get('rollback_ok'), op.get('error'))

    def test_archive_upgrade_with_shell_replaces_launcher_exe(self):
        # S-627：归档带 mac/KBShell 时，自升级替换 ~/Applications 知识中枢.app 的可执行文件。
        old_exe = old_shell_bytes()
        new_shell = repo_shell_bytes()
        app = write_app_bundle(os.environ['HOME'], exe_bytes=old_exe, version='0.0.81')
        port = self._server()
        url = self._zip('0.0.82', shell=new_shell)
        jobpath = self._job(port, url, '0.0.82', 'a' * 40)
        r = self._worker(jobpath)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        exe = os.path.join(app, 'Contents', 'MacOS', '知识中枢')
        with open(exe, 'rb') as f:
            self.assertEqual(f.read(), new_shell)
        self.assertEqual(stat.S_IMODE(os.stat(exe).st_mode), 0o755)
        info = read_plist(app)
        self.assertEqual(info['CFBundleShortVersionString'], '0.0.82')
        self.assertEqual(info['CFBundleVersion'], '0.0.82')
        backup = os.path.join(self.data, 'update', 'backups', 'arch-0.0.82',
                              'launcher', '知识中枢')
        self.assertTrue(os.path.isfile(backup))
        with open(backup, 'rb') as f:
            self.assertEqual(f.read(), old_exe)
        self.assertEqual(stat.S_IMODE(os.stat(backup).st_mode), 0o755)
        base_shell = os.path.join(self.base, 'mac', 'KBShell')
        with open(base_shell, 'rb') as f:
            self.assertEqual(f.read(), new_shell)
        self.assertTrue(os.access(base_shell, os.X_OK))

    def test_archive_upgrade_failure_restores_launcher_exe(self):
        # S-627：新版启动失败回滚后，base 代码与 app 旧 exe/旧 plist 都恢复。
        old_exe = old_shell_bytes()
        new_shell = repo_shell_bytes()
        with open(os.path.join(self.base, 'mac', 'KBShell'), 'wb') as f:
            f.write(old_exe)
        os.chmod(os.path.join(self.base, 'mac', 'KBShell'), 0o755)
        app = write_app_bundle(os.environ['HOME'], exe_bytes=old_exe, version='0.0.81')
        port = self._server()
        url = self._zip('0.0.82', shell=new_shell)
        cnt = os.path.join(self.tmp, 'launcher-restart-count')
        bad_restart = ['bash', '-c',
                       'n=$(cat %s 2>/dev/null || echo 0); n=$((n+1)); echo $n > %s; '
                       'if [ "$n" -le 2 ]; then exit 7; fi; exit 0' % (cnt, cnt)]
        jobpath = self._job(port, url, '0.0.82', 'a' * 40, restart_cmd=bad_restart)
        r = self._worker(jobpath)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("KB_VERSION', '0.0.81'",
                      open(os.path.join(self.base, 'config.py'), encoding='utf-8').read())
        self.assertFalse(os.path.exists(os.path.join(self.base, 'new_module.py')))
        with open(os.path.join(self.base, 'mac', 'KBShell'), 'rb') as f:
            self.assertEqual(f.read(), old_exe)
        exe = os.path.join(app, 'Contents', 'MacOS', '知识中枢')
        with open(exe, 'rb') as f:
            self.assertEqual(f.read(), old_exe)
        self.assertEqual(stat.S_IMODE(os.stat(exe).st_mode), 0o755)
        info = read_plist(app)
        self.assertEqual(info['CFBundleShortVersionString'], '0.0.81')
        self.assertEqual(info['CFBundleVersion'], '0.0.81')
        op = ue.read_operation(self.data)
        self.assertEqual(op['state'], 'failed')
        self.assertTrue(op.get('rollback_ok'), op.get('error'))

    def test_bad_archived_shell_fails_preflight_before_switch(self):
        # S-627：归档带坏的 mac/KBShell，在切换线上代码前预检失败，旧 base/app 原样。
        old_exe = old_shell_bytes()
        with open(os.path.join(self.base, 'mac', 'KBShell'), 'wb') as f:
            f.write(old_exe)
        os.chmod(os.path.join(self.base, 'mac', 'KBShell'), 0o755)
        app = write_app_bundle(os.environ['HOME'], exe_bytes=old_exe, version='0.0.81')
        port = self._server()
        url = self._zip('0.0.82', shell=b'X' * 8192)
        jobpath = self._job(port, url, '0.0.82', 'a' * 40)
        r = self._worker(jobpath)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('KBShell', r.stdout + r.stderr)
        self.assertIn("KB_VERSION', '0.0.81'",
                      open(os.path.join(self.base, 'config.py'), encoding='utf-8').read())
        self.assertFalse(os.path.exists(os.path.join(self.base, 'new_module.py')))
        with open(os.path.join(self.base, 'mac', 'KBShell'), 'rb') as f:
            self.assertEqual(f.read(), old_exe)
        exe = os.path.join(app, 'Contents', 'MacOS', '知识中枢')
        with open(exe, 'rb') as f:
            self.assertEqual(f.read(), old_exe)
        self.assertEqual(read_plist(app)['CFBundleShortVersionString'], '0.0.81')
        self.assertFalse(os.path.exists(
            os.path.join(self.data, 'update', 'backups', 'arch-0.0.82')))
        op = ue.read_operation(self.data)
        self.assertEqual(op['state'], 'failed')
        self.assertTrue(op.get('rollback_ok'), op.get('error'))

    def test_archive_without_shell_only_refreshes_plist_and_icon(self):
        # 旧版本归档没有 mac/KBShell：保持原行为，只刷 plist/图标，不动 app 可执行文件。
        old_exe = old_shell_bytes()
        app = write_app_bundle(os.environ['HOME'], exe_bytes=old_exe, version='0.0.81')
        exe = os.path.join(app, 'Contents', 'MacOS', '知识中枢')
        before = os.stat(exe)
        port = self._server()
        url = self._zip('0.0.82', icon=b'new-icon')
        jobpath = self._job(port, url, '0.0.82', 'a' * 40)
        r = self._worker(jobpath)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        after = os.stat(exe)
        self.assertEqual((before.st_ino, before.st_mtime_ns),
                         (after.st_ino, after.st_mtime_ns))
        with open(exe, 'rb') as f:
            self.assertEqual(f.read(), old_exe)
        info = read_plist(app)
        self.assertEqual(info['CFBundleShortVersionString'], '0.0.82')
        with open(os.path.join(app, 'Contents', 'Resources', 'AppIcon.icns'), 'rb') as f:
            self.assertEqual(f.read(), b'new-icon')
        self.assertFalse(os.path.exists(
            os.path.join(self.data, 'update', 'backups', 'arch-0.0.82', 'launcher')))


    def test_archive_upgrade_logs_follow_knowledge_root(self):
        # S-616/S-627：已配置知识根时，更新日志不能又在程序目录里建 logs/update.log。
        root = os.path.join(self.tmp, '知识根')
        logdir = os.path.join(root, '日志')
        os.makedirs(logdir)
        with open(os.path.join(self.base, '知识存储位置.txt'), 'w', encoding='utf-8') as f:
            f.write(root + '\n')
        port = self._server()
        url = self._zip('0.0.82')
        jobpath = self._job(port, url, '0.0.82', 'a' * 40)
        r = self._worker(jobpath)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(logdir, 'update.log')))
        self.assertIn('升级完成：0.0.82',
                      open(os.path.join(logdir, 'update.log'), encoding='utf-8').read())
        self.assertFalse(os.path.exists(os.path.join(self.base, 'logs', 'update.log')))

    def _seed_old_backups(self):
        backups = os.path.join(self.data, 'update', 'backups')
        os.makedirs(backups, exist_ok=True)
        for name in ('20261220-010101-aaaaaa', '20261221-020202-bbbbbb',
                     '20261222-030303-cccccc', '20261223-040404-dddddd'):
            d = os.path.join(backups, name)
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, 'marker.txt'), 'w', encoding='utf-8') as f:
                f.write(name)
        for name in ('install-20261218-140346', 'not-an-op'):
            os.makedirs(os.path.join(backups, name), exist_ok=True)
        return backups

    def test_successful_archive_upgrade_prunes_old_operation_backups(self):
        # S-583：升级成功后只保留最近 2 份操作备份（含本次）；更早的删掉；
        # 安装期备份、非操作号目录和本次正在用的备份不能动。
        backups = self._seed_old_backups()
        port = self._server()
        url = self._zip('0.0.82')
        jobpath = self._job(port, url, '0.0.82', 'a' * 40)
        r = self._worker(jobpath)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        left = set(os.listdir(backups))
        self.assertIn('20261222-030303-cccccc', left)
        self.assertIn('20261223-040404-dddddd', left)
        self.assertNotIn('20261220-010101-aaaaaa', left)
        self.assertNotIn('20261221-020202-bbbbbb', left)
        self.assertIn('install-20261218-140346', left)
        self.assertIn('not-an-op', left)
        self.assertIn('arch-0.0.82', left)
        # 留下的操作备份内容完好
        self.assertEqual(
            open(os.path.join(backups, '20261223-040404-dddddd', 'marker.txt'),
                 encoding='utf-8').read(), '20261223-040404-dddddd')

    def test_failed_archive_upgrade_keeps_all_backups(self):
        # 失败/回滚路径不清理：旧备份与本次回滚用备份都保留。
        backups = self._seed_old_backups()
        port = self._server()
        url = self._zip('0.0.82')
        cnt = os.path.join(self.tmp, 'prune-restart-count')
        bad_restart = ['bash', '-c',
                       'n=$(cat %s 2>/dev/null || echo 0); n=$((n+1)); echo $n > %s; '
                       'if [ "$n" -le 2 ]; then exit 7; fi; exit 0' % (cnt, cnt)]
        jobpath = self._job(port, url, '0.0.82', 'a' * 40, restart_cmd=bad_restart)
        r = self._worker(jobpath)
        self.assertNotEqual(r.returncode, 0)
        left = set(os.listdir(backups))
        for name in ('20261220-010101-aaaaaa', '20261221-020202-bbbbbb',
                     '20261222-030303-cccccc', '20261223-040404-dddddd',
                     'install-20261218-140346', 'not-an-op', 'arch-0.0.82'):
            self.assertIn(name, left)



class LauncherRefreshTest(unittest.TestCase):
    def test_refresh_uses_repo_installer_icon(self):
        import importlib.util
        import plistlib
        spec = importlib.util.spec_from_file_location(
            'kb_self_update', os.path.join(BASE, 'deploy', 'self_update.py'))
        su = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(su)
        tmp = tempfile.mkdtemp(prefix='kb-launcher-test-')
        old_home = os.environ.get('HOME')
        try:
            os.environ['HOME'] = tmp
            base = os.path.join(tmp, 'base')
            os.makedirs(os.path.join(base, 'mac', 'installer'))
            with open(os.path.join(base, 'mac', 'installer', 'AppIcon.icns'), 'wb') as f:
                f.write(b'icns-test')
            app = os.path.join(tmp, 'Applications', '知识中枢.app')
            os.makedirs(os.path.join(app, 'Contents', 'Resources'))
            with open(os.path.join(app, 'Contents', 'Info.plist'), 'wb') as f:
                plistlib.dump({'CFBundleIdentifier': 'trim.knowledgehub.app',
                               'CFBundleShortVersionString': '0.0.86'}, f)
            su._refresh_launcher(base, '0.0.97')
            with open(os.path.join(app, 'Contents', 'Info.plist'), 'rb') as f:
                info = plistlib.load(f)
            self.assertEqual(info['CFBundleShortVersionString'], '0.0.97')
            self.assertEqual(info['CFBundleIconFile'], 'AppIcon')
            with open(os.path.join(app, 'Contents', 'Resources', 'AppIcon.icns'), 'rb') as f:
                self.assertEqual(f.read(), b'icns-test')
        finally:
            if old_home is not None:
                os.environ['HOME'] = old_home
            shutil.rmtree(tmp, ignore_errors=True)

    def test_refresh_replaces_shell_plist_icon_and_is_idempotent(self):
        # S-627：用仓库 base/mac/KBShell 更新模拟 app 的 exe+plist+icon，重复调用不再改。
        su = self_update_module()
        tmp = tempfile.mkdtemp(prefix='kb-launcher-shell-test-')
        old_home = os.environ.get('HOME')
        try:
            os.environ['HOME'] = tmp
            base = os.path.join(tmp, 'base')
            os.makedirs(os.path.join(base, 'mac', 'installer'))
            with open(os.path.join(base, 'mac', 'KBShell'), 'wb') as f:
                f.write(repo_shell_bytes())
            os.chmod(os.path.join(base, 'mac', 'KBShell'), 0o755)
            with open(os.path.join(base, 'mac', 'installer', 'AppIcon.icns'), 'wb') as f:
                f.write(b'new-icon')
            old_exe = old_shell_bytes()
            app = write_app_bundle(tmp, exe_bytes=old_exe, version='0.0.96')
            exe = os.path.join(app, 'Contents', 'MacOS', '知识中枢')
            backup_dir = os.path.join(tmp, 'data', 'update', 'backups', 'arch-test')
            su._refresh_launcher(base, '0.0.97', backup_dir=backup_dir)
            with open(exe, 'rb') as f:
                self.assertEqual(f.read(), repo_shell_bytes())
            self.assertEqual(stat.S_IMODE(os.stat(exe).st_mode), 0o755)
            info = read_plist(app)
            self.assertEqual(info['CFBundleShortVersionString'], '0.0.97')
            self.assertEqual(info['CFBundleVersion'], '0.0.97')
            self.assertEqual(info['CFBundleIconFile'], 'AppIcon')
            with open(os.path.join(app, 'Contents', 'Resources', 'AppIcon.icns'), 'rb') as f:
                self.assertEqual(f.read(), b'new-icon')
            backup = os.path.join(backup_dir, 'launcher', '知识中枢')
            with open(backup, 'rb') as f:
                self.assertEqual(f.read(), old_exe)
            self.assertEqual(stat.S_IMODE(os.stat(backup).st_mode), 0o755)
            # 第二次同一壳：不再替换 exe、不再重写备份
            os.utime(backup, (1000000000, 1000000000))
            st1 = os.stat(exe)
            su._refresh_launcher(base, '0.0.97', backup_dir=backup_dir)
            st2 = os.stat(exe)
            self.assertEqual((st1.st_ino, st1.st_mtime_ns),
                             (st2.st_ino, st2.st_mtime_ns))
            self.assertEqual(os.stat(backup).st_mtime, 1000000000)
        finally:
            if old_home is None:
                os.environ.pop('HOME', None)
            else:
                os.environ['HOME'] = old_home
            shutil.rmtree(tmp, ignore_errors=True)

    def test_refresh_rejects_invalid_shell_without_touching_exe(self):
        su = self_update_module()
        tmp = tempfile.mkdtemp(prefix='kb-launcher-bad-shell-test-')
        old_home = os.environ.get('HOME')
        try:
            os.environ['HOME'] = tmp
            base = os.path.join(tmp, 'base')
            os.makedirs(os.path.join(base, 'mac'))
            with open(os.path.join(base, 'mac', 'KBShell'), 'wb') as f:
                f.write(b'not-a-macho' * 600)
            os.chmod(os.path.join(base, 'mac', 'KBShell'), 0o755)
            old_exe = old_shell_bytes()
            app = write_app_bundle(tmp, exe_bytes=old_exe, version='0.0.96')
            exe = os.path.join(app, 'Contents', 'MacOS', '知识中枢')
            backup_dir = os.path.join(tmp, 'data', 'update', 'backups', 'arch-test')
            with self.assertRaises(ue.UpdateError):
                su._refresh_launcher(base, '0.0.97', backup_dir=backup_dir)
            with open(exe, 'rb') as f:
                self.assertEqual(f.read(), old_exe)
            self.assertEqual(stat.S_IMODE(os.stat(exe).st_mode), 0o755)
            self.assertEqual(read_plist(app)['CFBundleShortVersionString'], '0.0.96')
            self.assertFalse(os.path.exists(os.path.join(backup_dir, 'launcher')))
        finally:
            if old_home is None:
                os.environ.pop('HOME', None)
            else:
                os.environ['HOME'] = old_home
            shutil.rmtree(tmp, ignore_errors=True)

    def test_refresh_resigns_bundle_when_code_signature_dir_exists(self):
        if sys.platform != 'darwin' or not os.path.isfile('/usr/bin/codesign'):
            self.skipTest('codesign not available')
        su = self_update_module()
        tmp = tempfile.mkdtemp(prefix='kb-launcher-sign-test-')
        old_home = os.environ.get('HOME')
        try:
            os.environ['HOME'] = tmp
            base = os.path.join(tmp, 'base')
            os.makedirs(os.path.join(base, 'mac'))
            with open(os.path.join(base, 'mac', 'KBShell'), 'wb') as f:
                f.write(repo_shell_bytes())
            os.chmod(os.path.join(base, 'mac', 'KBShell'), 0o755)
            old_exe = old_shell_bytes()
            app = write_app_bundle(tmp, exe_bytes=old_exe, version='0.0.96')
            p = subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-',
                                '--timestamp=none', app], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue(os.path.isdir(
                os.path.join(app, 'Contents', '_CodeSignature')))
            with open(os.path.join(app, 'Contents', 'MacOS', '知识中枢'), 'rb') as f:
                signed_old_exe = f.read()
            self.assertNotEqual(signed_old_exe, old_exe)
            backup_dir = os.path.join(tmp, 'data', 'update', 'backups', 'arch-test')
            res = su._refresh_launcher(base, '0.0.97', backup_dir=backup_dir)
            self.assertTrue(res.get('replaced'), res)
            self.assertTrue(res.get('signed'), res)
            exe = os.path.join(app, 'Contents', 'MacOS', '知识中枢')
            with open(exe, 'rb') as f:
                exe_bytes = f.read()
            # bundle 重新签名会重写可执行文件里的签名段（字节/大小会变），
            # 但旧壳已替换、备份保留，且签名校验必须通过。
            self.assertNotEqual(exe_bytes, old_exe)
            self.assertGreater(len(exe_bytes), 4096)
            with open(os.path.join(backup_dir, 'launcher', '知识中枢'), 'rb') as f:
                self.assertEqual(f.read(), signed_old_exe)
            v = subprocess.run(['/usr/bin/codesign', '--verify', '--strict', app],
                               capture_output=True, text=True)
            self.assertEqual(v.returncode, 0, v.stderr)
            dv = subprocess.run(['/usr/bin/codesign', '-dv', app],
                                capture_output=True, text=True)
            self.assertIn('Identifier=trim.knowledgehub.app', dv.stderr)
        finally:
            if old_home is None:
                os.environ.pop('HOME', None)
            else:
                os.environ['HOME'] = old_home
            shutil.rmtree(tmp, ignore_errors=True)


class LauncherSyncReconciliationTest(unittest.TestCase):
    """S-627：旧更新器不会调 _refresh_launcher，新代码靠启动对账把 app 壳对齐。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='kb-launcher-sync-test-')
        self._old_home = os.environ.get('HOME')
        self.home = os.path.join(self.tmp, 'home')
        os.environ['HOME'] = self.home
        os.makedirs(self.home)
        self.base = os.path.join(self.home, 'Library', 'Application Support', '知识中枢')
        os.makedirs(os.path.join(self.base, 'mac'))
        self.shell_src = os.path.join(self.base, 'mac', 'KBShell')
        with open(self.shell_src, 'wb') as f:
            f.write(repo_shell_bytes())
        os.chmod(self.shell_src, 0o755)
        self.data = os.path.join(self.tmp, 'data')
        os.makedirs(self.data)
        self.old_exe = old_shell_bytes()
        self.app = write_app_bundle(self.home, exe_bytes=self.old_exe, version='0.0.81')
        self.exe = os.path.join(self.app, 'Contents', 'MacOS', '知识中枢')

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop('HOME', None)
        else:
            os.environ['HOME'] = self._old_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _launcher_sync_backups(self):
        root = os.path.join(self.data, 'update', 'backups')
        if not os.path.isdir(root):
            return []
        return sorted(n for n in os.listdir(root) if n.startswith('launcher-sync-'))

    def test_sync_installed_support_base_updates_shell_and_keeps_backup(self):
        res = ue.sync_installed_launcher(self.base, self.data, '0.0.82')
        self.assertTrue(res['ok'], res)
        self.assertTrue(res['changed'], res)
        with open(self.exe, 'rb') as f:
            self.assertEqual(f.read(), repo_shell_bytes())
        self.assertEqual(stat.S_IMODE(os.stat(self.exe).st_mode), 0o755)
        self.assertEqual(read_plist(self.app)['CFBundleShortVersionString'], '0.0.82')
        dirs = self._launcher_sync_backups()
        self.assertEqual(len(dirs), 1)
        backup = os.path.join(self.data, 'update', 'backups', dirs[0],
                              'launcher', '知识中枢')
        with open(backup, 'rb') as f:
            self.assertEqual(f.read(), self.old_exe)
        self.assertEqual(stat.S_IMODE(os.stat(backup).st_mode), 0o755)
        # 已经是同一壳：不再改、也不再产生备份目录
        res2 = ue.sync_installed_launcher(self.base, self.data, '0.0.82')
        self.assertFalse(res2['changed'])
        self.assertEqual(res2['skipped'], 'same')
        self.assertEqual(len(self._launcher_sync_backups()), 1)

    def test_sync_skips_non_installed_base_without_force(self):
        other = os.path.join(self.tmp, 'repo-like-base')
        os.makedirs(os.path.join(other, 'mac'))
        shutil.copy2(self.shell_src, os.path.join(other, 'mac', 'KBShell'))
        os.chmod(os.path.join(other, 'mac', 'KBShell'), 0o755)
        res = ue.sync_installed_launcher(other, self.data, '0.0.82')
        self.assertEqual(res['skipped'], 'not-installed-base')
        self.assertFalse(res['changed'])
        with open(self.exe, 'rb') as f:
            self.assertEqual(f.read(), self.old_exe)
        self.assertEqual(self._launcher_sync_backups(), [])
        res2 = ue.sync_installed_launcher(other, self.data, '0.0.82', force=True)
        self.assertTrue(res2['changed'], res2)
        with open(self.exe, 'rb') as f:
            self.assertEqual(f.read(), repo_shell_bytes())

    def test_sync_skips_foreign_app_bundle(self):
        info_path = os.path.join(self.app, 'Contents', 'Info.plist')
        info = read_plist(self.app)
        info['CFBundleIdentifier'] = 'com.example.not-knowledgehub'
        with open(info_path, 'wb') as f:
            plistlib.dump(info, f)
        res = ue.sync_installed_launcher(self.base, self.data, '0.0.82', force=True)
        self.assertEqual(res['skipped'], 'not-our-app')
        self.assertFalse(res['changed'])
        with open(self.exe, 'rb') as f:
            self.assertEqual(f.read(), self.old_exe)
        self.assertEqual(self._launcher_sync_backups(), [])

if __name__ == '__main__':
    unittest.main()
