# 由 scripts/extract_kb_core.py 从 rag-stack/tools/compact_db.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""compact_db.py — 合并向量库碎片、清理旧版本（Q-56）。

为什么要有这个：LanceDB 每写一份文件就新建一个 fragment 和一个 version。
8000+ 份资料陆续入库后，`documents.lance/_versions` 攒了 1.7 万个版本、
上百个碎片，每次检索都会打出
    Table has 118 small fragments (<100k rows each), which can degrade query performance.
——查询计划要挨个扫小碎片。合并一次（145k 行实测 84 秒）就干净，但没人来做这件事。

什么时候做：合并完碎片会随着新入库很快再长出来，所以不追求实时，而是
①每晚跑一次（`--if-needed` 只在超过阈值时动手）；②整批 OCR 收尾后跑一次；
③`./kb.sh compact` 手动跑。

安全边界：`cleanup_older_than` 只删「时间旅行」用的历史版本，本仓库没有任何代码
读旧版本（检索永远读最新），所以过期版本可以直接清。数据行数在合并前后必须一致，
不一致就抛错——不拿「数量对不上」的库去检索。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 阈值怎么定（2026-12-06 实测标定）：
#   · 活跃碎片（LanceDB 自己数）到 100 个出头就开始每次检索打告警（实测 104/118/136）；
#   · 每写一份资料 = 一个新版本 = 一个新碎片，也就是说「自上次合并后写了多少份」
#     就等于「现在有多少活跃碎片」，不用去问 LanceDB 要数字（那要装 pylance）。
# 所以闸门看的是增量：自上次合并后又写了 400 份（≈400 个碎片）就该再合并一次。
# 从没合并过时没有基线，按绝对值判：碎片文件 > 800 或 版本 > 3000。
MAX_FILES = 80
MAX_VERSIONS = 1000
MAX_NEW_WRITES = 120
# 历史版本保留多久再删 —— 这个值是 2026-12-07 修过的一处「看起来在干活、其实白干」。
#
# 原来留 2 天，理由是「万一要时间旅行」。但本仓库没有任何代码读旧版本
# （wiki_engine.search 每次 open_table 读最新版本），旧版本只服务手工排查。
# 留 2 天的后果是：合并确实把碎片合成了大文件，可被换掉的旧碎片还要在盘上躺两天，
# 所以每次合并体积只涨不降，日志却报「已合并」——
#   实测 2026-12-07：documents.lance 2.3GB，活跃数据只有 280MB，其余全是留着没删的旧版本。
#   同一份库：cleanup 2 天 → 碎片 2445、体积 2246→2537MB（涨）；cleanup 1 小时 → 895MB；
#             cleanup 0 → 280MB。
# 现在只留一个「正在跑的查询」安全窗。但 10 分钟这个值本身是有毒的：
# 合并刚产生的新版本在 10 分钟内不能删，而它引用的旧碎片正是要删的那批，
# 结果每次合并都把整个库复制一份（2026-12-07 18:00 实测 303MB→597MB）。
# 改成 0：合并全程握着 WRITE_LOCK，没有并发写；检索是毫秒级一次性读。
# 实测 cleanup=0 一次 2.3 秒，403 碎片→1 个，622MB→286MB。
DEFAULT_CLEANUP_MINUTES = 0
DEFAULT_CLEANUP_DAYS = DEFAULT_CLEANUP_MINUTES / 1440
# 2026-12-07 二次标定：原来 files>800 / versions>3000 / 增量 400 都太松，
# 实测 270 个碎片、597MB 时三个闸门一个都不响，碎片只能一直涨。
# 现在按「碎片 80 个就开始影响查询计划」定，增量 120 就合。
# 两次合并之间至少隔这么久：合并一次实测 78~84 秒（145k 行），期间占 2~3 核，
# 而碎片要长到需要清理得好几百份文件。定时任务每 15 分钟被叫一次，靠这个闸门
# 避免反复动手；3 小时是「大批量入库期一天能合并几次」与「别跟 OCR 抢 CPU」的折中。
MIN_INTERVAL_H = 0.5


def _mark_path() -> str:
    from kb_core import config
    return os.path.join(config.KB_DATA_ROOT, '.compact_last')


def last_run() -> dict:
    """上次合并的记录（没有就是空 dict）。"""
    try:
        with open(_mark_path(), 'r', encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def recently_done(hours: float = MIN_INTERVAL_H) -> bool:
    """上一次合并是不是还没过 hours 小时。"""
    ts = float((last_run() or {}).get('ts') or 0)
    if not ts:
        return False
    import time
    return (time.time() - ts) < hours * 3600


def _dataset_dir(db_dir: str | None = None) -> str:
    if db_dir:
        return db_dir
    from kb_core import config
    return os.path.join(config.KB_DB_DIR, 'documents.lance')


def measure(db_dir: str | None = None) -> dict:
    """数一下碎片数据文件、历史版本数、占用空间（不打开库，纯文件系统）。

    为什么不问 LanceDB 要「fragment 个数」：那要装 pylance（几十 MB 的原生依赖），
    而这里关心的是「有多少物理文件要扫」，文件数就是最直接的量。
    """
    root = _dataset_dir(db_dir)
    frag_dir = os.path.join(root, 'data')
    ver_dir = os.path.join(root, '_versions')
    files = len(os.listdir(frag_dir)) if os.path.isdir(frag_dir) else 0
    versions = len(os.listdir(ver_dir)) if os.path.isdir(ver_dir) else 0
    size = 0
    for base in (frag_dir, ver_dir):
        if not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            try:
                size += os.path.getsize(os.path.join(base, name))
            except OSError:
                pass
    return {'files': files, 'versions': versions, 'bytes': size,
            'text': f'碎片文件 {files} 个 / 历史版本 {versions} 个 / {size / 1e6:.0f} MB'}


def needs_compact(info: dict | None = None, mark: dict | None = None) -> bool:
    """要不要合并。给了上次记录就看「之后又写了多少」，没记录看绝对值。"""
    info = info or measure()
    mark = last_run() if mark is None else mark
    prev = ((mark or {}).get('after') or {}).get('versions')
    # 2026-12-07 修：以前有上次记录时只比增量，绝对数再高也不响。
    # 实测 mark.after.versions=21、现在 127（增量 106 < 120），而碎片已经 275 个，
    # 于是「273 个碎片」被判成「不用合并」。绝对闸门必须一直生效。
    if info['files'] > MAX_FILES or info['versions'] > MAX_VERSIONS:
        return True
    if prev is None:
        return False
    return (info['versions'] - int(prev)) >= MAX_NEW_WRITES


def compact(cleanup_days: float | None = None, db_dir: str | None = None,
            dry_run: bool = False, table=None, cleanup_minutes: float | None = None) -> dict:
    """合并碎片 + 清理过期版本，返回前后对比。

    不重算向量、不动行数据：只有物理布局变化，所以合并后 row 数必须与合并前一致。
    传 `table` 可以不碰线上库（测试用）。

    不开表时要拿 `wiki_engine.WRITE_LOCK`：入库进程写库前也会拿这把锁，两边
    串起来才不会出现「合并正把碎片换掉、写入还指着旧碎片」。

    `cleanup_minutes` 优先于 `cleanup_days`（后者只为兼容老调用/测试保留）。
    合并和「删旧版本」是两件事：合并把碎片换成大文件，删旧版本才真正把盘让出来。
    只给天数时这里按分钟换算，默认 10 分钟（见 DEFAULT_CLEANUP_MINUTES 的说明）。
    """
    before = measure(db_dir)
    if dry_run:
        return {'before': before, 'after': before, 'rows': None, 'seconds': 0.0,
                'skipped': True}
    if cleanup_minutes is None:
        cleanup_minutes = (DEFAULT_CLEANUP_MINUTES if cleanup_days is None
                           else float(cleanup_days) * 1440)
    import time
    lock = get_db = table_name = None
    t0 = time.time()
    if table is None:
        from kb_core import rag_utils as ru
        from kb_core import wiki_engine as wiki_engine
        lock = ru.FileLock(wiki_engine.WRITE_LOCK, timeout=900)
        lock.acquire()
    try:
        if table is None:
            table = wiki_engine.get_db().open_table(wiki_engine.table_name())
        rows_before = table.count_rows()
        table.optimize(cleanup_older_than=timedelta(minutes=cleanup_minutes))
        rows_after = table.count_rows()
    finally:
        if lock is not None:
            lock.release()
    if rows_after != rows_before:
        raise RuntimeError(
            f'合并后行数对不上：{rows_before} -> {rows_after}，不拿这个库去检索')
    after = measure(db_dir)
    # 合并成功 ≠ 空间回来了。被换掉的旧碎片只有在「引用它的旧版本」删掉之后才落地，
    # 所以这里必须看体积有没有真降；没降就如实标出来，别让日志一句「已合并」把
    # 一个只涨不降的库报成健康（2026-12-07 就是这么瞒了很久的）。
    freed = before['bytes'] - after['bytes']
    reclaimed = after['bytes'] <= before['bytes'] * 0.95
    res = {'before': before, 'after': after, 'rows': rows_after,
           'seconds': round(time.time() - t0, 1), 'skipped': False,
           'freed_mb': round(freed / 1e6), 'reclaimed': reclaimed,
           'cleanup_minutes': cleanup_minutes}
    try:
        import time as _t
        with open(_mark_path(), 'w', encoding='utf-8') as f:
            json.dump({'ts': _t.time(), '_at': _t.strftime('%Y-%m-%d %H:%M:%S'),
                       'before': before, 'after': after, 'rows': rows_after,
                       'freed_mb': res['freed_mb'], 'reclaimed': reclaimed}, f)
    except OSError:
        pass                      # 记录写不下不影响这一次合并
    return res


def describe(res: dict) -> str:
    """一行说完，给 doctor / 定时任务用。"""
    if res.get('skipped'):
        return f"不用合并（{res['before']['text']}）"
    b, a = res['before'], res['after']
    head = (f"已合并：碎片文件 {b['files']}→{a['files']}，"
            f"版本 {b['versions']}→{a['versions']}，"
            f"{res['rows']} 行不变，耗时 {res['seconds']}s")
    if res.get('reclaimed'):
        return head + f"，占用 {b['bytes'] / 1e6:.0f}MB→{a['bytes'] / 1e6:.0f}MB"
    return (head + f"，⚠ 碎片合并了但空间没回来（{b['bytes'] / 1e6:.0f}MB→"
            f"{a['bytes'] / 1e6:.0f}MB）：旧版本仍在保留期"
            f"（cleanup={res.get('cleanup_minutes')} 分钟），要真回收把保留期调短")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if '--json' in argv:
        info = measure()
        info['last_run'] = last_run().get('_at') or ''
        print(json.dumps(info, ensure_ascii=False, indent=1))
        return 0
    if '--if-needed' in argv:
        info = measure()
        if recently_done():
            print(f"不到 {MIN_INTERVAL_H} 小时，跳过（上次 {last_run().get('_at')}）")
            return 0
        if not needs_compact(info):
            print(f"不用合并（{info['text']}）")
            return 0
    minutes = None
    for a in argv:
        if a.startswith('--cleanup-minutes='):
            minutes = float(a.split('=', 1)[1])
        elif a.startswith('--cleanup-days='):
            minutes = float(a.split('=', 1)[1]) * 1440
    try:
        res = compact(cleanup_minutes=minutes, dry_run='--dry-run' in argv)
        print(describe(res))
        # 合了但没回收空间（旧版本还在保留期）不是成功：定时任务不该把它当健康。
        return 0 if res.get('skipped') or res.get('reclaimed', True) else 2
    except Exception as e:                      # noqa: BLE001
        print(f'[WARN] 合并失败：{type(e).__name__}: {e}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
