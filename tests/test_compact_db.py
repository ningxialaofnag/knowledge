#!/usr/bin/env python3
"""向量库碎片合并（tools/compact_db.py）的单元测试。

背景（台账 Q-56）：LanceDB 每写一份文件就新建 fragment 与 version。8000+ 份资料
入库后 `_versions` 攒到 17890 个、`data/` 下有 8926 个碎片文件，每次检索都打
「Table has 118 small fragments ... Run optimize()」告警。合并一次就好，但没人来做。

这里用真实 LanceDB（临时目录）验：碎片与版本确实会降、行数一行不少、dry-run 不动库、
行数对不上时必须抛错（宁可失败也不拿坏库去检索）。

跑法：./venv/bin/python tests/test_compact_db.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import compact_db as C

FAIL = []
DIM = 4


def check(name, ok, detail=''):
    if ok:
        print('  ✓ ' + name)
    else:
        print('  ✗ ' + name + ('  ' + str(detail) if detail else ''))
        FAIL.append(name)


def _table(db, name='documents'):
    return db.open_table(name)


def make_db(tmp):
    """建一个和线上同构的小库：分 5 次写入 → 5 个 fragment / 5 个版本。"""
    import lancedb
    import pyarrow as pa
    db = lancedb.connect(tmp)
    data = [{'text': f'第{i}份文件内容', 'vector': [float(i), 0.0, 0.0, 0.0]}
            for i in range(6)]
    schema = pa.schema([pa.field('text', pa.string()),
                        pa.field('vector', pa.list_(pa.float32(), DIM))])
    db.create_table('documents', data=[data[0]], schema=schema)
    t = _table(db)
    for row in data[1:]:
        t.add([row])
    return db, t


def main():
    tmp = tempfile.mkdtemp(prefix='compact_test_')
    ds = os.path.join(tmp, 'documents.lance')
    # 合并会写「上次合并时间」到 data/.compact_last —— 测试绝不能碰线上那份，
    # 否则一次单测就能把定时任务的闸门改掉（这里改成临时文件）。
    mark = os.path.join(tmp, '.compact_last')
    C._mark_path = lambda: mark
    try:
        # --- 1. 空目录/不存在的库不崩 -------------------------------------
        print('\n== measure ==')
        info = C.measure(os.path.join(tmp, 'not-exist', 'documents.lance'))
        check('不存在的库返回 0', info['files'] == 0 and info['versions'] == 0, info)
        check('文案里带数字', '碎片文件 0 个' in info['text'], info['text'])

        # --- 2. 阈值判断 ---------------------------------------------------
        none = {}
        # 口径以 tools/compact_db.py 的 MAX_FILES / MAX_VERSIONS / MAX_NEW_WRITES 为准
        # （12-07 起固定为 80 / 1000 / 120，用例里的数字一直没跟着改，于是三条常年红）
        check('没合并过：碎片文件 %d 不触发' % C.MAX_FILES,
              not C.needs_compact({'files': C.MAX_FILES, 'versions': 1, 'bytes': 0}, mark=none))
        check('没合并过：碎片文件 %d 触发' % (C.MAX_FILES + 1),
              C.needs_compact({'files': C.MAX_FILES + 1, 'versions': 1, 'bytes': 0}, mark=none))
        check('没合并过：版本 %d 不触发' % C.MAX_VERSIONS,
              not C.needs_compact({'files': 1, 'versions': C.MAX_VERSIONS, 'bytes': 0}, mark=none))
        check('没合并过：版本 %d 触发' % (C.MAX_VERSIONS + 1),
              C.needs_compact({'files': 1, 'versions': C.MAX_VERSIONS + 1, 'bytes': 0}, mark=none))
        # 合并过之后看增量。注意绝对闸门（MAX_VERSIONS=1000）比增量闸门紧，
        # 所以要用 1000 以下的版本号才测得到「只看增量」这条分支。
        prev = {'after': {'versions': 700}}
        check('上次 700、这次 819（增量 119）不触发',
              not C.needs_compact({'files': 1, 'versions': 819, 'bytes': 0}, mark=prev))
        check('上次 700、这次 820（增量 120）触发',
              C.needs_compact({'files': 1, 'versions': 820, 'bytes': 0}, mark=prev))
        # 绝对闸门永远生效：有上次记录也一样（12-07 修的就是「只看增量、275 个碎片不响」）
        check('上次 700、这次 2799：绝对版本数先超闸门',
              C.needs_compact({'files': 1, 'versions': 2799, 'bytes': 0}, mark=prev))

        # --- 3. 真库：写入多次就有多个版本 ---------------------------------
        print('\n== 真实 LanceDB ==')
        db, t = make_db(tmp)
        rows0 = t.count_rows()
        before = C.measure(ds)
        check('6 行都在', rows0 == 6, rows0)
        check('多次写入产生多版本', before['versions'] >= 5, before['versions'])
        check('small 库不该被判为需要合并',
              not C.needs_compact({'files': 2, 'versions': before['versions'], 'bytes': 1},
                                  mark={}))

        # --- 4. dry-run 不动库 ---------------------------------------------
        r = C.compact(db_dir=ds, table=t, dry_run=True)
        check('dry-run 标 skipped', r['skipped'] is True)
        check('dry-run 前后一致', r['before'] == r['after'])
        check('dry-run 没删版本',
              C.measure(ds)['versions'] == before['versions'])

        # --- 5. 真合并：版本下降、行数不变 ---------------------------------
        r = C.compact(db_dir=ds, table=t, cleanup_days=0)
        after = C.measure(ds)
        check('合并后行数不变', r['rows'] == 6, r['rows'])
        check('合并后版本变少', after['versions'] < before['versions'],
              f"{before['versions']} -> {after['versions']}")
        check('合并后碎片文件不多于合并前', after['files'] <= before['files'],
              f"{before['files']} -> {after['files']}")

        # --- 6. 合并后还能正常查 -------------------------------------------
        got = t.search([0.0, 0.0, 0.0, 0.0]).limit(3).to_list()
        check('合并后检索照常', len(got) == 3, len(got))

        # --- 7. 行数对不上必须抛错（不许悄悄交付坏库） ----------------------
        class Bad:
            calls = 0

            def count_rows(self):
                Bad.calls += 1
                return 6 if Bad.calls == 1 else 5

            def optimize(self, **kw):
                return None

        try:
            C.compact(db_dir=ds, table=Bad(), cleanup_days=0)
            check('行数对不上要抛错', False, '没有抛错')
        except RuntimeError as e:
            check('行数对不上要抛错', '行数对不上' in str(e), e)

        # --- 7.5 合并记录与 12 小时闸门 -------------------------------------
        after_mark = C.last_run()
        check('合并后写下上次记录', bool(after_mark.get('_at')) and after_mark.get('rows') == 6,
              after_mark.get('_at'))
        check('刚合并过就在闸门内', C.recently_done() is True)
        check('闸门可调成 0 小时', C.recently_done(hours=0) is False)

        # --- 8. 文案与 CLI -------------------------------------------------
        print('\n== 输出 ==')
        txt = C.describe({'before': {'files': 9, 'versions': 9, 'bytes': 0, 'text': 'x'},
                          'after': {'files': 2, 'versions': 1, 'bytes': 0, 'text': 'y'},
                          'rows': 100, 'seconds': 1.2, 'skipped': False,
                          'reclaimed': True})
        check('文案带前后数字', '碎片文件 9→2' in txt and '版本 9→1' in txt, txt)
        # 2026-12-07 的教训：碎片合并成功、但旧版本还在保留期 → 磁盘一点没降，
        # 日志却只报「已合并」。这种「看着健康」比报错更危险，必须在文案里点破。
        warn = C.describe({'before': {'files': 9, 'versions': 9, 'bytes': 2.3e9, 'text': 'x'},
                           'after': {'files': 8, 'versions': 7, 'bytes': 2.6e9, 'text': 'y'},
                           'rows': 100, 'seconds': 1.2, 'skipped': False,
                           'reclaimed': False, 'cleanup_minutes': 10080})
        check('空间没回来要明说', '空间没回来' in warn and '保留期' in warn, warn)
        check('skip 文案说得清', '不用合并' in C.describe(
            {'before': {'files': 1, 'versions': 1, 'bytes': 0, 'text': '碎片文件 1 个'},
             'skipped': True}))
        out = subprocess.run([sys.executable, 'tools/compact_db.py', '--json'],
                             cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             capture_output=True, text=True, timeout=120)
        try:
            ok_json = 'files' in json.loads(out.stdout)
        except Exception:
            ok_json = False
        check('CLI --json 可解析', ok_json, (out.stdout or out.stderr)[:120])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAIL:
        print(f'FAILED {len(FAIL)}:')
        for f in FAIL:
            print('  -', f)
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
