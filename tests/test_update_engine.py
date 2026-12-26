#!/usr/bin/env python3
"""tests/test_update_engine.py — Gitee 自动升级：版本识别 / 标签 / ff 判定。

全部用本地 bare git 仓库当“Gitee”，不访问网络；只验证检查逻辑，不触发重启。
跑法：./venv/bin/python tests/test_update_engine.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import update_engine as ue  # noqa: E402


def run(args, cwd, check=True):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                       env={**os.environ, 'GIT_TERMINAL_PROMPT': '0',
                            'GIT_AUTHOR_NAME': 'kb-test', 'GIT_AUTHOR_EMAIL': 't@t',
                            'GIT_COMMITTER_NAME': 'kb-test', 'GIT_COMMITTER_EMAIL': 't@t'})
    if check and r.returncode != 0:
        raise AssertionError('%s failed: %s' % (args, r.stderr or r.stdout))
    return r


def write_version(repo, version, notes=None):
    with open(os.path.join(repo, 'config.py'), 'w', encoding='utf-8') as f:
        f.write("# test config\nVERSION = _env('KB_VERSION', '%s')\n" % version)
    changelog = '# Changelog\n\n'
    for v in sorted(notes or {version: version}, reverse=True):
        changelog += '## [%s] - 2026-12-16\n\n%s\n\n' % (v, notes[v] if notes else version)
    with open(os.path.join(repo, 'CHANGELOG.md'), 'w', encoding='utf-8') as f:
        f.write(changelog)


def commit(repo, version, tag=None, notes=None):
    write_version(repo, version, notes)
    run(['git', 'add', 'config.py', 'CHANGELOG.md'], repo)
    run(['git', 'commit', '-qm', 'version %s' % version], repo)
    if tag:
        run(['git', 'tag', tag], repo)


class UpdateEngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='kb-upd-test-')
        self.remote = os.path.join(self.tmp, 'remote.git')
        self.seed = os.path.join(self.tmp, 'seed')
        os.makedirs(self.seed)
        run(['git', 'init', '-q', '--initial-branch=main'], self.seed)
        run(['git', 'init', '-q', '--bare', self.remote], self.tmp)
        run(['git', 'remote', 'add', 'origin', self.remote], self.seed)
        commit(self.seed, '0.0.81', 'v0.0.81', notes={'0.0.81': '旧版本'})
        run(['git', 'push', '-q', '-u', 'origin', 'main'], self.seed)
        run(['git', 'push', '-q', 'origin', 'v0.0.81'], self.seed)
        self.work = os.path.join(self.tmp, 'work')
        run(['git', 'clone', '-q', '-b', 'main', self.remote, self.work], self.tmp)
        # 远端出现新版
        commit(self.seed, '0.0.82', 'v0.0.82', notes={'0.0.82': '自动升级测试版本'})
        run(['git', 'push', '-q', 'origin', 'main'], self.seed)
        run(['git', 'push', '-q', 'origin', 'v0.0.82'], self.seed)
        self.data = os.path.join(self.tmp, 'data')
        os.makedirs(self.data)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_parse_helpers(self):
        self.assertEqual(ue.parse_version('v0.0.82'), (0, 0, 82))
        self.assertIsNone(ue.parse_version('0.0.x'))
        self.assertEqual(ue.version_tag('0.0.82'), 'v0.0.82')
        self.assertEqual(ue.parse_config_version("VERSION = _env('KB_VERSION', '0.0.81')"), '0.0.81')
        notes = "## [0.0.81] - x\n\n- 旧\n\n## [0.0.82] - y\n\n- 新\n"
        self.assertIn('新', ue.extract_changelog(notes, '0.0.82'))
        self.assertNotIn('旧', ue.extract_changelog(notes, '0.0.82'))

    def test_detects_new_tag_and_fast_forward(self):
        r = ue._evaluate_git(self.work, '0.0.81', preferred_remote='origin')
        self.assertEqual(r['state'], 'update_available')
        self.assertTrue(r['update_available'])
        self.assertTrue(r['can_apply'])
        self.assertEqual(r['latest_tag'], 'v0.0.82')
        self.assertEqual(r['latest_version'], '0.0.82')
        self.assertIn('自动升级测试版本', r['release_notes'])
        self.assertEqual(r['local_commit'], run(['git', 'rev-parse', 'HEAD'], self.work).stdout.strip())
        # 检查不应改工作区
        self.assertEqual(run(['git', 'status', '--porcelain'], self.work).stdout.strip(), '')

    def test_dirty_tree_blocks_apply_but_still_reports_update(self):
        with open(os.path.join(self.work, 'uncommitted.txt'), 'w') as f:
            f.write('x')
        r = ue._evaluate_git(self.work, '0.0.81', preferred_remote='origin')
        self.assertTrue(r['update_available'])
        self.assertFalse(r['can_apply'])
        self.assertTrue(r['dirty'])
        self.assertIn('未提交', r['blocked_reason'])

    def test_diverged_local_commit_blocks_apply(self):
        # 先在 0.0.82 上分叉：本地多出一个 Gitee 没有的提交，再把远端推进到 0.0.83
        other = os.path.join(self.tmp, 'other')
        run(['git', 'clone', '-q', '-b', 'main', self.remote, other], self.tmp)
        with open(os.path.join(other, 'local-only.txt'), 'w') as f:
            f.write('x')
        run(['git', 'add', 'local-only.txt'], other)
        run(['git', 'commit', '-qm', 'local only'], other)
        commit(self.seed, '0.0.83', 'v0.0.83', notes={'0.0.83': '下一版'})
        run(['git', 'push', '-q', 'origin', 'main'], self.seed)
        run(['git', 'push', '-q', 'origin', 'v0.0.83'], self.seed)
        r = ue._evaluate_git(other, '0.0.82', preferred_remote='origin')
        self.assertTrue(r['update_available'])
        self.assertFalse(r['can_apply'])
        self.assertIn('分叉', r['blocked_reason'])

    def test_local_ahead_does_not_update(self):
        r = ue._evaluate_git(self.work, '0.0.83', preferred_remote='origin')
        self.assertEqual(r['state'], 'local_ahead')
        self.assertFalse(r['update_available'])

    def test_non_git_install_is_unsupported(self):
        plain = os.path.join(self.tmp, 'plain')
        os.makedirs(plain)
        with open(os.path.join(plain, 'app.py'), 'w') as f:
            f.write('print(1)\n')
        r = ue._evaluate_git(plain, '0.0.81', preferred_remote='origin')
        self.assertEqual(r['state'], 'unsupported')
        self.assertFalse(r['supported'])
        self.assertIn('不支持自动升级', r['reason'])

    def test_same_version_remote_ahead_is_updatable(self):
        # 远端把 v0.0.82 标签移到下一个提交（版本号不变）——本地同名版本落后应能同步
        run(['git', 'fetch', '-q', '--tags', 'origin'], self.work)
        run(['git', 'merge', '-q', '--ff-only', 'origin/main'], self.work)
        commit(self.seed, '0.0.82', None, notes={'0.0.82': '同版本补充提交'})
        run(['git', 'tag', '-f', 'v0.0.82'], self.seed)
        run(['git', 'push', '-q', '-f', 'origin', 'main', 'refs/tags/v0.0.82'], self.seed)
        r = ue._evaluate_git(self.work, '0.0.82', preferred_remote='origin')
        self.assertEqual(r['state'], 'update_available')
        self.assertTrue(r['update_available'])
        self.assertTrue(r['can_apply'])

    def test_annotated_tag_reports_commit_not_tag_object(self):
        # S-581：注释 tag 的 ref 指向 tag 对象；标签列表必须给出 peeled 提交，
        # 否则安装版拿本地提交 SHA 和 tag 对象比较，同版本会被误判为“补发更新”。
        commit(self.seed, '0.0.83', None, notes={'0.0.83': '注释标签版本'})
        run(['git', 'tag', '-a', 'v0.0.83', '-m', 'annotated v0.0.83'], self.seed)
        run(['git', 'push', '-q', 'origin', 'main'], self.seed)
        run(['git', 'push', '-q', 'origin', 'v0.0.83'], self.seed)
        tag_object = run(['git', 'rev-parse', 'v0.0.83'], self.seed).stdout.strip()
        commit_sha = run(['git', 'rev-parse', 'v0.0.83^{commit}'], self.seed).stdout.strip()
        self.assertNotEqual(tag_object, commit_sha)
        rows = ue._ls_remote_tags_any(self.remote)
        by_tag = {tag: sha for _version, tag, sha in rows}
        self.assertEqual(by_tag['v0.0.83'], commit_sha)

    def test_status_written_and_preserves_available_since(self):
        r = ue.perform_check(self.work, self.data, '0.0.81', 'origin')
        self.assertTrue(r['update_available'])
        self.assertTrue(r['available_since'])
        first = r['available_since']
        r2 = ue.perform_check(self.work, self.data, '0.0.81', 'origin')
        self.assertEqual(r2['available_since'], first)
        st = ue.read_status(self.data)
        self.assertEqual(st['latest_version'], '0.0.82')
        # 默认只提示安装；显式关闭自动安装后写入设置
        self.assertFalse(ue.read_settings(self.data)['auto_apply'])
        s = ue.set_auto_apply(False, self.data)
        self.assertFalse(s['auto_apply'])

    def test_default_check_interval_is_daily(self):
        # 后台默认：启动后首查一次，之后每天一次；页面打开不再额外触发。
        self.assertEqual(ue.CHECK_INTERVAL, 86400)

    def test_update_log_dir_follows_base_pointer_when_root_configured(self):
        # S-616/S-627：有知识根时，升级子进程的 stdout 日志也进 <根>/日志。
        import tempfile
        tmp = tempfile.mkdtemp(prefix='kb-update-logdir-')
        old = {k: os.environ.pop(k, None) for k in
               ('KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT', 'KB_STORAGE_ROOT_FILE')}
        try:
            base = os.path.join(tmp, 'base')
            root = os.path.join(tmp, '知识根')
            os.makedirs(base)
            os.makedirs(root)
            with open(os.path.join(base, '知识存储位置.txt'), 'w', encoding='utf-8') as f:
                f.write(root + '\n')
            self.assertEqual(ue._knowledge_log_dir(base), os.path.join(root, '日志'))
            os.remove(os.path.join(base, '知识存储位置.txt'))
            self.assertEqual(ue._knowledge_log_dir(base), os.path.join(base, 'logs'))
        finally:
            for k, v in old.items():
                if v is not None:
                    os.environ[k] = v
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
