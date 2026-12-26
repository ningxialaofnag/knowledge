#!/usr/bin/env python3
"""tests/test_archive_update.py — macOS 安装包版（无 .git）的 Gitee 归档升级。

验证：识别 archive 模式、按标签判断更新（不联网，mock 远端）、下载 zip 归档
→ 预检 → 只换程序文件（data/runtime 不动）→ 重启验证 → 失败自动恢复旧程序。
跑法：./venv/bin/python tests/test_archive_update.py
"""
import json
import os
import shutil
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


class ArchiveUpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='kb-archive-test-')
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

    def _zip(self, version, app_src='# minimal app\n', evil_data=False, agent_req=None):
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

if __name__ == '__main__':
    unittest.main()
