#!/usr/bin/env python3
"""工作目录与可移动来源目录的离线回归（不碰真实资料）。"""
from __future__ import annotations

import errno
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import config  # noqa: E402
import config_manager as cm  # noqa: E402
import dirsync  # noqa: E402
import docroots  # noqa: E402
import workdir  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def main():
    tmp = tempfile.mkdtemp(prefix='kb-workdir-test-')
    kb = os.path.join(tmp, 'kb')
    data = os.path.join(kb, 'data')
    workdocs = os.path.join(kb, 'sources', 'workdocs')
    inbox = os.path.join(kb, 'inbox')
    logs = os.path.join(kb, 'logs')
    outputs = os.path.join(tmp, 'outputs')
    readonly = os.path.join(tmp, '只读资料')
    for path in (workdocs, data, inbox, logs, outputs, readonly):
        os.makedirs(path, exist_ok=True)
    os.makedirs(os.path.join(data, 'dirsync', 'manifests'), exist_ok=True)
    os.makedirs(os.path.join(workdocs, '合同'), exist_ok=True)
    with open(os.path.join(workdocs, '合同', '甲.md'), 'w', encoding='utf-8') as f:
        f.write('甲')
    with open(os.path.join(workdocs, '乙.txt'), 'w', encoding='utf-8') as f:
        f.write('乙')
    list_file = os.path.join(kb, '知识库位置.txt')
    with open(list_file, 'w', encoding='utf-8') as f:
        f.write('\n'.join([os.path.realpath(workdocs), os.path.realpath(readonly)]) + '\n')
    old_env = os.environ.get('RAG_WORKDOCS_LIST')
    os.environ['RAG_WORKDOCS_LIST'] = list_file
    config.BASE = kb
    config.DATA_DIR = data
    config.SOURCES_DIR = os.path.join(kb, 'sources')
    config.WORKDOCS_DIR = workdocs
    config.INBOX_DIR = inbox
    config.LOG_DIR = logs
    config.OUTPUT_DIR = outputs
    # 与真实安装一致：data/config/system.json 里存着出厂默认的 upload.doc_dir。
    cm.CFG = os.path.join(data, 'config', 'system.json')
    cm.save({'upload': {'inbox_dir': inbox, 'doc_dir': workdocs,
                        'auto_ingest': True, 'keep_original': True}})
    dirsync.STATE = os.path.join(data, 'dirsync', 'state.json')
    dirsync.MAN_DIR = os.path.join(data, 'dirsync', 'manifests')
    dirsync.LOCKF = os.path.join(logs, '.dirsync.lock')
    dirsync._inbox_root = lambda: inbox
    dirsync.ROOTS = [os.path.realpath(tmp)]
    docroots.reset()

    try:
        print('[1] 工作目录：状态与安全切换')
        st = workdir.status()
        check('默认当前=保存位置', st['current'] == os.path.realpath(workdocs) and not st['pending'], str(st))
        target = os.path.join(tmp, '新工作目录')
        os.makedirs(target)
        res = workdir.set_primary(target)
        check('复制了全部 2 个文件', res['copied_files'] == 2 and res['copied_bytes'] == 6, str(res))
        check('新目录里内容一致',
              open(os.path.join(target, '合同', '甲.md'), encoding='utf-8').read() == '甲')
        check('旧目录原样保留',
              open(os.path.join(workdocs, '合同', '甲.md'), encoding='utf-8').read() == '甲')
        lines = open(list_file, encoding='utf-8').read().splitlines()
        check('清单首行换新，只读附加来源保留',
              lines == [os.path.realpath(target), os.path.realpath(readonly)], str(lines))
        # S-599：旧配置里的 upload.doc_dir 不能继续指回旧工作目录。
        check('system.json 的上传文档库目录跟随新工作目录',
              cm.get('upload.doc_dir') == os.path.realpath(target),
              str(cm.get('upload.doc_dir')))
        check('重启前状态标为待生效', workdir.status()['pending'] is True)
        docroots.reset()
        roots = docroots.roots()
        check('重启前 docroots 不把新首行误当只读来源',
              roots[0]['path'] == os.path.realpath(workdocs) and len(roots) == 2,
              str(roots))
        config.WORKDOCS_DIR = target
        docroots.reset()
        roots = docroots.roots()
        check('模拟重启后主目录/只读来源正确',
              roots[0]['path'] == os.path.realpath(target)
              and roots[1]['path'] == os.path.realpath(readonly), str(roots))
        check('重启后 pending 消失', workdir.status()['pending'] is False)
        # 兼容已经踩过坑的状态：旧版只改知识库位置.txt，system.json 还留着旧目录。
        cm.save({'upload': {'inbox_dir': inbox, 'doc_dir': workdocs,
                            'auto_ingest': True, 'keep_original': True}})
        config._WORKDOCS_SAVED = target
        check('重启后 load 也把旧 upload.doc_dir 跟到清单新目录',
              cm.get('upload.doc_dir') == os.path.realpath(target),
              str(cm.get('upload.doc_dir')))

        print('[2] 工作目录：拒绝会弄混资料的选区')
        nonempty = os.path.join(tmp, '非空')
        os.makedirs(nonempty)
        with open(os.path.join(nonempty, 'x.txt'), 'w', encoding='utf-8') as f:
            f.write('x')
        checks = [
            (nonempty, '已经有文件'),
            ('relative-path', '绝对路径'),
            (target, '已经是当前工作目录'),
            (os.path.join(target, '子'), '不能放在当前工作目录里面'),
            (data, '软件自己的'),
            (workspace := os.path.join(tmp, '来源'), ''),
        ]
        os.makedirs(workspace, exist_ok=True)
        with open(os.path.join(workspace, 'a.md'), 'w', encoding='utf-8') as f:
            f.write('a')
        dirsync.add_source(workspace)
        for path, msg in checks:
            try:
                workdir.set_primary(path)
                check('拒绝 %s' % msg, False, '没报错')
            except (ValueError, RuntimeError) as exc:
                check('拒绝 %s' % msg, (msg in str(exc)) if msg else True, str(exc))
        check('拒绝后当前目录未变', workdir.status()['current'] == os.path.realpath(target))
        dirsync.remove_source(dirsync._uid(workspace))

        print('[3] 工作目录：复制失败不动旧设置/不删旧资料')
        dest2 = os.path.join(tmp, '再换一处')
        os.makedirs(dest2)
        old_lines = open(list_file, encoding='utf-8').read()
        real_copy = workdir.shutil.copy2

        def boom(src, dst):
            raise OSError('模拟外接盘复制中断')

        workdir.shutil.copy2 = boom
        try:
            workdir.set_primary(dest2)
            check('复制失败要报错', False)
        except RuntimeError as exc:
            check('复制失败要报错', '当前工作目录未改动' in str(exc), str(exc))
        finally:
            workdir.shutil.copy2 = real_copy
        check('失败后清单未改', open(list_file, encoding='utf-8').read() == old_lines)
        check('失败后旧目录仍在', os.path.isdir(os.path.join(target, '合同')))
        check('失败后目标仍是空目录', os.listdir(dest2) == [])
        check('失败后临时目录已清',
              not [n for n in os.listdir(tmp) if n.startswith('.kb-workdir-')])

        print('[4] 可移动来源：拔掉不删、恢复后续传')
        ext = os.path.join(tmp, 'U盘资料')
        os.makedirs(ext)
        with open(os.path.join(ext, 'a.md'), 'w', encoding='utf-8') as f:
            f.write('U 盘里的甲')
        with open(os.path.join(ext, 'b.txt'), 'w', encoding='utf-8') as f:
            f.write('U 盘里的乙')
        src = dirsync.add_source(ext, label='U盘资料')
        r1 = dirsync.scan_source(src, limit=10)
        check('第一次同步复制 2 个', r1['copied'] == 2 and not r1['offline'], str(r1))
        check('结果带文档数/字节数/耗时',
              r1['total_docs'] == 2 and r1['total_bytes'] > 0 and r1['elapsed_sec'] >= 0,
              str(r1))
        prog = json.load(open(os.path.join(data, 'dirsync', 'progress.json'), encoding='utf-8'))
        check('进度文件写入复制统计', prog['phase'] == 'done' and prog['copy_done'] == 2, str(prog))
        est = dirsync.estimate(ext)
        check('估算接口给出文档数/字节数', est['files'] == 2 and est['bytes'] == len('U 盘里的甲'.encode()) + len('U 盘里的乙'.encode()), str(est))

        gone = ext + '-已拔掉'
        os.rename(ext, gone)
        rep = dirsync.scan_many(ids=[src['id']], limit=10)[0]
        status_one = dirsync.status()['sources'][0]
        man_after = dirsync.load_manifest(src['id'])
        check('拔掉后标记离线而非删光', rep['offline'] is True and status_one['offline'] is True, str(rep))
        check('离线没有清空清单', set((man_after.get('files') or {}).keys()) == {'a.md', 'b.txt'}, str(man_after))
        check('离线不算成功，last_scan 保留让下一轮自动重试', status_one['last_scan'] is None, str(status_one))
        os.rename(gone, ext)
        r2 = dirsync.scan_many(ids=[src['id']], limit=10)[0]
        check('重新接上后自动继续，无需重新添加',
              r2.get('offline') is not True and r2['copied'] == 0 and r2['unchanged'] == 2,
              str(r2))
        check('恢复后 last_scan 有值', dirsync.status()['sources'][0]['last_scan'] is not None)

        # 留下一个空挂载点、清单里还有旧记录：不能等于用户把源删空。
        empty_hold = os.path.join(tmp, '临时收起')
        os.makedirs(empty_hold)
        shutil.move(os.path.join(ext, 'a.md'), os.path.join(empty_hold, 'a.md'))
        shutil.move(os.path.join(ext, 'b.txt'), os.path.join(empty_hold, 'b.txt'))
        r3 = dirsync.scan_source(src, limit=10)
        man_empty = dirsync.load_manifest(src['id'])
        check('空挂载点按离线处理，不改清单、不记 removed',
              r3['offline'] is True and 'a.md' in (man_empty.get('files') or {})
              and not (man_empty.get('removed') or {}), str(r3))
        shutil.move(os.path.join(empty_hold, 'a.md'), os.path.join(ext, 'a.md'))
        shutil.move(os.path.join(empty_hold, 'b.txt'), os.path.join(ext, 'b.txt'))

        # 复制途中拔掉：第一份已复制；第二份复制抛 I/O 错。不能把没复制的当作源里删除。
        with open(os.path.join(ext, 'c.md'), 'w', encoding='utf-8') as f:
            f.write('U 盘里的丙')
        with open(os.path.join(ext, 'd.txt'), 'w', encoding='utf-8') as f:
            f.write('U 盘里的丁')
        real_copy2 = dirsync.shutil.copy2
        calls = {'n': 0}

        def interrupt(src_path, dst_path):
            calls['n'] += 1
            if calls['n'] == 2:
                raise OSError(errno.EIO, '模拟复制中拔出')
            return real_copy2(src_path, dst_path)

        dirsync.shutil.copy2 = interrupt
        try:
            r4 = dirsync.scan_source(src, limit=10)
        finally:
            dirsync.shutil.copy2 = real_copy2
        man_mid = dirsync.load_manifest(src['id'])
        check('复制中断被标为离线/中断', r4['offline'] is True and r4['interrupted'] is True, str(r4))
        check('已复制的保留、未完成的留待下轮',
              r4['copied'] == 1 and (man_mid.get('files') or {}).get('c.md'), str(r4))
        check('未复制完的下一轮还会补', not (man_mid.get('files') or {}).get('d.txt'), str(man_mid))
        check('中断没有把其余来源记 removed', not (man_mid.get('removed') or {}), str(man_mid))

        # S-601：模拟“第二份复制到一半就断开”。旧实现直接写最终文件名，半截文件会
        # 留在收件箱，随后被同一轮的 _process_inbox 当成完整文档搬进工作目录。
        with open(os.path.join(ext, 'e.md'), 'w', encoding='utf-8') as f:
            f.write('U 盘里的戊')
        real_copy2 = dirsync.shutil.copy2
        calls_e = {'n': 0}

        def partial_then_fail(src_path, dst_path):
            calls_e['n'] += 1
            if os.path.basename(src_path) == 'e.md':
                with open(dst_path, 'wb') as f:
                    f.write(b'only-half')
                    f.flush()
                raise OSError(errno.EIO, '模拟复制到一半断开')
            return real_copy2(src_path, dst_path)

        dirsync.shutil.copy2 = partial_then_fail
        try:
            r5 = dirsync.scan_source(src, limit=10)
        finally:
            dirsync.shutil.copy2 = real_copy2
        check('复制到一半断开会被标为离线/中断', r5['offline'] is True and r5['interrupted'] is True, str(r5))
        partial = os.path.join(inbox, src['label'], 'e.md')
        visible = []
        leftovers = []
        for dp, dns, fns in os.walk(inbox):
            for fn in fns:
                rel = os.path.relpath(os.path.join(dp, fn), inbox)
                if fn.startswith('.kbpart-'):
                    leftovers.append(rel)
                if not fn.startswith('.') and not fn.endswith('.tmp'):
                    visible.append(rel)
        check('半截文件没有占用收件箱正式文件名', not os.path.exists(partial), str(visible))
        check('收件箱里没有会被入库扫描拿走的 e.md',
              all(not rel.endswith('e.md') for rel in visible), str(visible))
        check('失败后临时文件已清理', leftovers == [], str(leftovers))

        print('[5] Mac 应用内按频率自动同步（run_due_once）')
        auto_dir = os.path.join(tmp, '自动同步目录')
        os.makedirs(auto_dir)
        with open(os.path.join(auto_dir, 'auto.md'), 'w', encoding='utf-8') as f:
            f.write('自动同步来的文档')
        dirsync.add_source(auto_dir, label='自动同步资料')
        real_process = dirsync._process_inbox
        inbox_calls = {'n': 0}

        def fake_process(rounds=6):
            inbox_calls['n'] += 1
            return 1

        dirsync._process_inbox = fake_process
        try:
            got = dirsync.run_due_once(limit=10)
        finally:
            dirsync._process_inbox = real_process
        labels = [r.get('label') for r in got.get('sources', [])]
        check('run_due_once 只扫到点来源并复制', '自动同步资料' in labels and got.get('copied') == 1, str(got))
        check('复制后交给既有入库流水线', inbox_calls['n'] == 1, str(inbox_calls))
    finally:
        docroots.reset()
        if old_env is None:
            os.environ.pop('RAG_WORKDOCS_LIST', None)
        else:
            os.environ['RAG_WORKDOCS_LIST'] = old_env
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n== 通过 %d 项 / 失败 %d 项 ==' % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
