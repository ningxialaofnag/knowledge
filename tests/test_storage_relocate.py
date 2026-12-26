#!/usr/bin/env python3
"""S-625 / A-19 知识根整体迁移回归（全离线、临时目录，不碰真实知识数据）。"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import storage_root  # noqa: E402
import storage_relocate  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = 'wb' if isinstance(data, bytes) else 'w'
    kw = {} if isinstance(data, bytes) else {'encoding': 'utf-8'}
    with open(path, mode, **kw) as f:
        f.write(data)


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def raises(fn):
    try:
        fn()
        return False
    except Exception:
        return True


def make_root(base, old):
    put(os.path.join(base, '原件库', '我的文档', '资料.md'), '我的资料\n')
    put(os.path.join(base, '收件箱', 'drop', '待收.txt'), '待收\n')
    put(os.path.join(base, '对话记录', '豆包导入', 'c.md'), '对话\n')
    put(os.path.join(base, '日志', 'app.log'), 'old log\n')
    put(os.path.join(base, '日志', 'app-8770.pid'), '999999\n')
    try:
        os.mkfifo(os.path.join(base, '日志', 'kb.sock'))
    except OSError:
        pass
    put(os.path.join(base, '系统数据', 'config', 'system.json'),
        json.dumps({'workdir': old + '/原件库/我的文档', 'other': 'keep',
                    'prefix_like': old + '备份/x'}, ensure_ascii=False))
    put(os.path.join(base, '系统数据', 'config', 'output_dir.txt'), old + '/导出\n')
    put(os.path.join(base, '系统数据', 'config', 'models.json'), '{"a":1}\n')
    put(os.path.join(base, '系统数据', 'conv_sync.json'),
        json.dumps({'dest': old + '/对话记录/豆包导入'}, ensure_ascii=False))
    put(os.path.join(base, '系统数据', 'product', 'config.yaml'),
        'path: %s/系统数据/product/langbot.db\nroot: %s/系统数据/product/storage\n'
        'other: %s备份无关\n' % (old, old, old))
    put(os.path.join(base, '系统数据', 'product', 'langbot.db'), b'\x00\x01binary-db')
    put(os.path.join(base, '系统数据', 'index.lance', 'data.bin'), bytes(range(256)) * 100)
    put(os.path.join(base, '系统数据', '迁移', 'manifest-old.json'),
        json.dumps({'historical': old + '/原件库/我的文档'}, ensure_ascii=False))
    put(os.path.join(base, '整理库', '待确认', '待定.txt'), '待定\n')
    try:
        os.symlink('我的文档/资料.md', os.path.join(base, '原件库', '相对链接'))
        os.symlink(old + '/原件库', os.path.join(base, '旧根链接'))
    except OSError:
        pass
    put(os.path.join(base, '知识库位置.txt'), old + '/原件库/我的文档\n/外部只读/来源\n')
    r = storage_root.set_root(base)
    # set_root 只在清单为空时才写；这里显式保留上面的“外部只读来源”清单。
    put(os.path.join(base, '知识库位置.txt'), old + '/原件库/我的文档\n/外部只读/来源\n')
    return r


def set_current_root(path):
    """测试里模拟一次全新安装指向另一个根（真实安装不会这样连续换根）。"""
    try:
        os.unlink(storage_root.pointer_file())
    except OSError:
        pass
    return storage_root.set_root(path)


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='kb-storage-relocate-test-'))
    saved = {k: os.environ.get(k) for k in
             ('KB_STORAGE_ROOT_FILE', 'KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT', 'KB_RELOCATE_GRACE')}
    for k in ('KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT'):
        os.environ.pop(k, None)
    os.environ['KB_RELOCATE_GRACE'] = '0'
    try:
        pointer = os.path.join(tmp, 'appdata', '知识存储位置.txt')
        os.environ['KB_STORAGE_ROOT_FILE'] = pointer
        old = os.path.join(tmp, 'old-root')
        make_root(old, old)
        before = {os.path.relpath(p, old): sha(p)
                  for dp, _dn, fns in os.walk(old) for p in
                  [os.path.join(dp, fn) for fn in fns] if os.path.isfile(p) and not os.path.islink(p)}
        source_config = open(os.path.join(old, '系统数据', 'config', 'system.json'), encoding='utf-8').read()

        # 1) 预览：目标不存在时不创建，数字与空间检查可用
        new = os.path.join(tmp, 'new-root')
        pre = storage_relocate.preview(new)
        check('预览不创建目标', not os.path.exists(new))
        check('预览统计文件数', pre['files'] >= 9 and pre['files'] == len([x for x in before if not x.startswith('日志/app-8770') and x != '.knowledgehub-root.json']),
              (pre['files'], len(before)))
        check('预览标出可写路径/改写数', pre['allowed'] and pre['rewrite_files'] >= 5 and pre['free_bytes'] > 0,
              (pre['allowed'], pre['rewrite_files']))
        check('预览列出跳过项', any('pid' in x['path'] for x in pre['skipped']) and any('kb.sock' in x['path'] for x in pre['skipped']), pre['skipped'])

        # 2) 目标安全性
        nonempty = os.path.join(tmp, 'nonempty')
        put(os.path.join(nonempty, 'x.txt'), 'x')
        check('拒绝非空目标', raises(lambda: storage_relocate.preview(nonempty)))
        inside = os.path.join(old, 'sub')
        os.makedirs(inside)
        check('拒绝当前根内部', raises(lambda: storage_relocate.preview(inside)))
        missing_parent = os.path.join(tmp, 'not-mounted', 'new')
        check('缺挂载父目录不创建', raises(lambda: storage_relocate.preview(missing_parent)) and not os.path.exists(os.path.join(tmp, 'not-mounted')))

        # 3) 正式复制：完整、不改旧根、改写配置但不碰历史/正文
        res = storage_relocate.perform_move(old, new, job_id='test000001')
        check('复制成功且文件数一致', res['ok'] and res['files'] == pre['files'], (res['files'], pre['files']))
        check('目标有根标记/固定目录', os.path.isfile(os.path.join(new, storage_root.MARKER_NAME))
              and os.path.isdir(os.path.join(new, '整理库', '待确认')))
        sc = json.load(open(os.path.join(new, '系统数据', 'config', 'system.json'), encoding='utf-8'))
        check('配置里的旧根改到新根', sc['workdir'] == new + '/原件库/我的文档', sc)
        check('仅前缀相似的其他目录不改', sc['prefix_like'] == old + '备份/x', sc)
        yaml = open(os.path.join(new, '系统数据', 'product', 'config.yaml'), encoding='utf-8').read()
        check('product yaml 路径改写', (new + '/系统数据/product/langbot.db') in yaml
              and (new + '/系统数据/product/storage') in yaml and (old + '备份无关') in yaml, yaml)
        lst = open(os.path.join(new, '知识库位置.txt'), encoding='utf-8').read().splitlines()
        check('工作目录清单改到新根/外部来源保留', lst == [new + '/原件库/我的文档', '/外部只读/来源'], lst)
        check('output_dir 改写', open(os.path.join(new, '系统数据', 'config', 'output_dir.txt'), encoding='utf-8').read().strip() == new + '/导出')
        mm = open(os.path.join(new, '系统数据', '迁移', 'manifest-old.json'), encoding='utf-8').read()
        check('历史迁移清单不改写', (old + '/原件库/我的文档') in mm and new not in mm)
        check('二进制与普通文件逐字节一致',
              all(sha(os.path.join(new, rel)) == before[rel] for rel in before
                  if not storage_relocate._needs_rewrite(rel) and rel not in ('知识库位置.txt',)
                  and rel != storage_root.MARKER_NAME
                  and os.path.exists(os.path.join(new, rel)) and rel != '系统数据/config/output_dir.txt'))
        check('旧根配置完全未改', open(os.path.join(old, '系统数据', 'config', 'system.json'), encoding='utf-8').read() == source_config)
        check('旧根文件数未减少', all(os.path.exists(os.path.join(old, rel)) for rel in before))
        try:
            rel_link = os.readlink(os.path.join(new, '原件库', '相对链接'))
            abs_link = os.readlink(os.path.join(new, '旧根链接'))
        except OSError:
            rel_link = abs_link = ''
        check('符号链接保留/旧根绝对链接改写', rel_link == '我的文档/资料.md' and abs_link == new + '/原件库',
              (rel_link, abs_link))
        check('运行态 pid/套接字未复制', not os.path.exists(os.path.join(new, '日志', 'app-8770.pid'))
              and not os.path.lexists(os.path.join(new, '日志', 'kb.sock')))
        check('无临时复制文件残留', not any('.kb-relocating-' in fn for _, _, fns in os.walk(new) for fn in fns))
        mp = res['manifest_path']
        check('迁移清单存在', os.path.isfile(mp) and 'root-move-' in os.path.basename(mp), mp)

        # 4) 指针：校验旧指针一致才切换；旧根仍保留
        try:
            storage_root.switch_root_pointer(new, expected_current=tmp)
            bad_expected = False
        except ValueError:
            bad_expected = True
        check('旧指针不一致时拒绝切换', bad_expected and storage_root.pointer_root() == old)
        storage_root.switch_root_pointer(new, expected_current=old)
        check('校验通过后切换指针', storage_root.pointer_root() == new and storage_root.configured_root() == new)
        check('切换后旧根仍完整', os.path.isfile(os.path.join(old, '原件库', '我的文档', '资料.md')))

        # 5) 任务状态机：成功路径（假 kbctl，按顺序记录 quiesce/start）
        old2 = os.path.join(tmp, 'old2')
        put(os.path.join(old2, '原件库', '我的文档', 'a.md'), 'aaa')
        set_current_root(old2)
        check('准备第二个旧根指针', storage_root.pointer_root() == old2)
        fake = os.path.join(tmp, 'fake-kbctl-ok.sh')
        fake_log = os.path.join(tmp, 'fake-calls.log')
        put(fake, '#!/bin/sh\necho "$1" >> "$KB_FAKE_LOG"\nexit 0\n')
        os.chmod(fake, 0o755)
        new2 = os.path.join(tmp, 'new2')
        job = {'schema': 1, 'kind': storage_relocate.KIND, 'id': 'job-ok', 'phase': 'queued',
               'current_root': old2, 'target_root': new2}
        storage_relocate.write_job(job)
        env_backup = dict(os.environ)
        try:
            os.environ['KB_FAKE_LOG'] = fake_log
            out = storage_relocate.execute_job(job, kbctl=fake, health_check=lambda r: True, grace_sec=0)
        finally:
            os.environ.clear(); os.environ.update(env_backup)
        calls = open(fake_log, encoding='utf-8').read().split() if os.path.exists(fake_log) else []
        check('任务成功并切换新根', out.get('phase') == 'done' and storage_root.pointer_root() == new2,
              (out.get('phase'), storage_root.pointer_root(), out.get('error')))
        check('先停写再复制最后启动', calls == ['quiesce', 'start'], calls)
        saved_job = storage_relocate.read_job()
        check('任务状态持久化到应用级状态', saved_job and saved_job.get('phase') == 'done')
        keep = {k: os.environ.get(k) for k in ('KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT_FILE')}
        try:
            os.environ['KB_KNOWLEDGE_ROOT'] = '/tmp/should-not-leak'
            cleaned = storage_relocate._clean_env()
            check('重启环境去掉旧根并保留指针/端口',
                  'KB_KNOWLEDGE_ROOT' not in cleaned
                  and cleaned.get('KB_STORAGE_ROOT_FILE') == pointer
                  and cleaned.get('KB_RELOCATE_ALLOW_START') == '1')
        finally:
            for k, v in keep.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

        # 6) 新根首次启动失败 → 自动回退旧指针并恢复旧根
        old3 = os.path.join(tmp, 'old3')
        put(os.path.join(old3, '原件库', '我的文档', 'b.md'), 'bbb')
        set_current_root(old3)
        new3 = os.path.join(tmp, 'new3')
        fake2 = os.path.join(tmp, 'fake-kbctl-fail-first.sh')
        countf = os.path.join(tmp, 'start-count')
        log2 = os.path.join(tmp, 'fake-calls2.log')
        put(fake2, '#!/bin/sh\n'
                   'echo "$1" >> "$KB_FAKE_LOG2"\n'
                   'if [ "$1" = "start" ]; then\n'
                   '  n=$(cat "$KB_FAKE_COUNT" 2>/dev/null || echo 0); n=$((n+1)); echo "$n" > "$KB_FAKE_COUNT"\n'
                   '  [ "$n" -eq 1 ] && exit 1\n'
                   'fi\nexit 0\n')
        os.chmod(fake2, 0o755)
        job2 = {'schema': 1, 'kind': storage_relocate.KIND, 'id': 'job-rollback', 'phase': 'queued',
                'current_root': old3, 'target_root': new3}
        storage_relocate.write_job(job2)
        env_backup = dict(os.environ)
        try:
            os.environ['KB_FAKE_LOG2'] = log2
            os.environ['KB_FAKE_COUNT'] = countf
            out2 = storage_relocate.execute_job(job2, kbctl=fake2, health_check=lambda r: True, grace_sec=0)
        finally:
            os.environ.clear(); os.environ.update(env_backup)
        check('新根启动失败自动回退旧根', out2.get('phase') == 'rolled_back' and storage_root.pointer_root() == old3,
              (out2.get('phase'), storage_root.pointer_root(), out2.get('error')))
        calls2 = open(log2, encoding='utf-8').read().split() if os.path.exists(log2) else []
        check('回退前先停新根再启旧根', calls2 == ['quiesce', 'start', 'quiesce', 'start'], calls2)
        check('回退不删旧根/不把新根当当前根', os.path.isfile(os.path.join(old3, '原件库', '我的文档', 'b.md'))
              and storage_root.pointer_root() != new3)

        # 7) 复制阶段失败：指针不变、恢复旧根服务
        old4 = os.path.join(tmp, 'old4')
        put(os.path.join(old4, '原件库', '我的文档', 'locked.md'), 'locked')
        set_current_root(old4)
        locked = os.path.join(old4, '原件库', '我的文档', 'locked.md')
        os.chmod(locked, 0)
        new4 = os.path.join(tmp, 'new4')
        log4 = os.path.join(tmp, 'fake-calls4.log')
        fake4 = os.path.join(tmp, 'fake-kbctl-ok4.sh')
        put(fake4, '#!/bin/sh\necho "$1" >> "$KB_FAKE_LOG4"\nexit 0\n')
        os.chmod(fake4, 0o755)
        job4 = {'schema': 1, 'kind': storage_relocate.KIND, 'id': 'job-copyfail', 'phase': 'queued',
                'current_root': old4, 'target_root': new4}
        storage_relocate.write_job(job4)
        env_backup = dict(os.environ)
        try:
            os.environ['KB_FAKE_LOG4'] = log4
            out4 = storage_relocate.execute_job(job4, kbctl=fake4, health_check=lambda r: True, grace_sec=0)
        finally:
            os.environ.clear(); os.environ.update(env_backup)
            os.chmod(locked, 0o600)
        calls4 = open(log4, encoding='utf-8').read().split() if os.path.exists(log4) else []
        check('复制失败保留旧指针', out4.get('phase') == 'failed' and storage_root.pointer_root() == old4,
              (out4.get('phase'), out4.get('error')))
        check('复制失败会恢复旧根服务', calls4 == ['quiesce', 'start'], calls4)

        # 8) HTTP 接口注册与状态/预览
        try:
            from flask import Flask
            import storage_web
            app = Flask(__name__)
            storage_web.register(app)
            client = app.test_client()
            st = client.get('/api/storage/relocate/status')
            check('HTTP 状态接口可用', st.status_code == 200 and st.get_json().get('ok') is True
                  and 'supported' in st.get_json(), st.status_code)
            pv = client.get('/api/storage/relocate/preview', query_string={'path': os.path.join(tmp, 'new5')})
            if storage_relocate.supported():
                j = pv.get_json()
                check('HTTP 预览接口返回估算', pv.status_code == 200 and j.get('allowed') and j.get('files', 0) >= 1,
                      (pv.status_code, j.get('error')))
            else:
                check('非 mac 环境 HTTP 预览明确拒绝', pv.status_code == 400)
        except Exception as e:  # noqa: BLE001
            check('HTTP 接口测试', False, repr(e))
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)
    print('\nRESULT: %d passed, %d failed' % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
