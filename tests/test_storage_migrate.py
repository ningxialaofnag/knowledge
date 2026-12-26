#!/usr/bin/env python3
"""S-616 复制迁移回归：只复制不删除、逐文件校验、排除更新缓存、冲突不覆盖。"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import storage_migrate  # noqa: E402
import storage_root  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='kb-storage-migrate-test-'))
    saved = {k: os.environ.get(k) for k in ('KB_STORAGE_ROOT_FILE', 'KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT')}
    try:
        old = os.path.join(tmp, 'old-appdata')
        put(os.path.join(old, 'data', 'config', 'system.json'), '{"x":1}')
        put(os.path.join(old, 'data', 'lancedb', 'doc.lance', 'data.bin'), 'index')
        put(os.path.join(old, 'data', 'extlib', 'files', 'std', 'a.txt'), 'external')
        put(os.path.join(old, 'data', 'extlib', 'files', 'std', 'junk.bin'), 'not knowledge')
        put(os.path.join(old, 'data', 'extlib', 'files', 'std', 'manifest.json'), '{"items":{}}')
        put(os.path.join(old, 'data', 'conversations', 'c.json'), '{"s":1}')
        put(os.path.join(old, 'data', 'update', 'big.pkg'), 'do not copy')
        put(os.path.join(old, 'sources', '2026-12', 'month.md'), 'month')
        put(os.path.join(old, 'sources', '对话', '豆包导入', 'd.md'), 'dialog')
        put(os.path.join(old, 'sources', 'workdocs', 'legacy.md'), 'legacy copy')
        put(os.path.join(old, 'wiki', 'w.md'), 'wiki')
        put(os.path.join(old, 'inbox', 'new.md'), 'inbox')
        put(os.path.join(old, 'exports', 'out.md'), 'export')
        put(os.path.join(old, 'logs', 'app.log'), 'log')
        mydocs = os.path.join(old, 'myworkdocs')
        put(os.path.join(mydocs, '我的方案.md'), 'my plan')
        put(os.path.join(mydocs, '旧备份.old.20261226'), 'old backup')
        put(os.path.join(mydocs, '压缩包.zip'), 'zip should not copy')
        put(os.path.join(mydocs, '配置.ini'), 'ini should not copy')
        put(os.path.join(mydocs, '照片.png'), 'image should not copy')
        put(os.path.join(mydocs, '.DS_Store'), 'junk')
        # 符号链接不跟着复制
        try:
            os.symlink('/etc/hosts', os.path.join(mydocs, '外部链接'))
        except OSError:
            pass
        with open(os.path.join(old, '知识库位置.txt'), 'w', encoding='utf-8') as f:
            f.write(mydocs + '\n' + os.path.join(tmp, 'readonly-src') + '\n')
        pointer = os.path.join(tmp, 'appdata', '知识存储位置.txt')
        os.environ['KB_STORAGE_ROOT_FILE'] = pointer
        os.environ.pop('KB_KNOWLEDGE_ROOT', None)
        os.environ.pop('KB_STORAGE_ROOT', None)

        newroot = os.path.join(tmp, '新知识根')
        dry = storage_migrate.migrate(old, newroot, dry_run=True)
        check('dry-run 有完整预览', dry['dry_run'] and dry['total_files'] >= 11)
        check('dry-run 不创建根目录', not os.path.exists(newroot))

        res = storage_migrate.migrate(old, newroot)
        check('迁移完成', res['ok'] and res['source_files'] >= 11)
        check('复制文件到系统数据', os.path.isfile(os.path.join(newroot, '系统数据', 'config', 'system.json')))
        check('索引也复制', os.path.isfile(os.path.join(newroot, '系统数据', 'lancedb', 'doc.lance', 'data.bin')))
        check('外部采集到根/外部采集', os.path.isfile(os.path.join(newroot, '外部采集', 'files', 'std', 'a.txt')))
        check('外部采集台账保留但不认识文件不复制',
              os.path.isfile(os.path.join(newroot, '外部采集', 'files', 'std', 'manifest.json')) and
              not os.path.exists(os.path.join(newroot, '外部采集', 'files', 'std', 'junk.bin')))
        check('对话 JSON 到根/对话记录', os.path.isfile(os.path.join(newroot, '对话记录', 'c.json')))
        check('当前主资料到根/我的文档', open(os.path.join(newroot, '原件库', '我的文档', '我的方案.md'), encoding='utf-8').read() == 'my plan')
        check('不可识别的历史备份不复制、旧位置保留',
              not os.path.exists(os.path.join(newroot, '原件库', '我的文档', '旧备份.old.20261226')) and
              os.path.isfile(os.path.join(mydocs, '旧备份.old.20261226')))
        check('不认识的文件不复制',
              not any(os.path.exists(os.path.join(newroot, '原件库', '我的文档', x))
                      for x in ('压缩包.zip', '配置.ini', '照片.png', '.DS_Store')))
        check('旧 sources/workdocs 单独保留', os.path.isfile(os.path.join(newroot, '原件库', '旧版我的文档', 'legacy.md')))
        check('月度归档带来源结构', os.path.isfile(os.path.join(newroot, '原件库', '2026-12', 'month.md')))
        check('对话来源带来源结构', os.path.isfile(os.path.join(newroot, '原件库', '对话', '豆包导入', 'd.md')))
        check('wiki/inbox/exports/logs 都迁', all(os.path.isfile(os.path.join(newroot, a)) for a in (
            '系统数据/wiki/w.md', '收件箱/new.md', '导出/out.md', '日志/app.log')))
        check('更新缓存不迁', not os.path.exists(os.path.join(newroot, '系统数据', 'update')))
        check('符号链接不复制', not os.path.exists(os.path.join(newroot, '原件库', '我的文档', '外部链接')))
        check('旧数据全部保留', all(os.path.isfile(os.path.join(old, a)) for a in (
            'data/config/system.json', 'myworkdocs/我的方案.md', 'sources/2026-12/month.md')))
        check('只读附加来源保留', 'readonly-src' in open(os.path.join(newroot, '知识库位置.txt'), encoding='utf-8').read())
        check('迁移清单落盘', os.path.isfile(res['manifest_path']) and res['manifest_path'].startswith(newroot))

        # 指针在调用方验证后写；重复迁移幂等（全部 already_present）
        storage_root.set_root(newroot)
        res2 = storage_migrate.migrate(old, newroot)
        check('重复迁移幂等', res2['copied_files'] == 0 and res2['already_present_files'] == res2['source_files'])
        check('旧数据仍在（重复后）', os.path.isfile(os.path.join(old, 'myworkdocs', '我的方案.md')))

        # 目标已有不同内容 → 中止、不覆盖、不切换
        other = os.path.join(tmp, '另一个知识根')
        conflict = os.path.join(other, '原件库', '我的文档', '我的方案.md')
        put(conflict, '别的东西')
        os.environ.pop('KB_STORAGE_ROOT_FILE', None)
        pointer2 = os.path.join(tmp, 'appdata2', '知识存储位置.txt')
        os.environ['KB_STORAGE_ROOT_FILE'] = pointer2
        try:
            storage_migrate.migrate(old, other)
            check('目标冲突时中止', False)
        except RuntimeError as e:
            check('目标冲突时中止', '不同内容' in str(e))
        check('冲突文件未被覆盖', open(conflict, encoding='utf-8').read() == '别的东西')
        check('冲突时不写根指针', not os.path.exists(pointer2))
        check('旧数据在冲突时完好', os.path.isfile(os.path.join(old, 'data/lancedb/doc.lance/data.bin')))
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
