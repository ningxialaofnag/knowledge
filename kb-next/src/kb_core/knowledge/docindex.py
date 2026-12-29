# 由 scripts/extract_kb_core.py 从 rag-stack/docindex.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""docindex.py — 文档库的目录快照 + 重复检测（文档管理的取数层）。

为什么要快照（2026-12-06 用户反馈「点一下文档库要等 5 秒」）：
    原来每次列目录都走 stats.inventory()，冷的时候要扫 8.5k 个文件（3-5s）。
    用户翻十层目录就是十次。这里改成后台线程维护一份内存快照（默认 45s 刷新），
    请求只读内存，切目录 O(1)；到 70 万篇也只是后台刷新变慢，不会把请求线程拖死。

为什么快照只存「目录 → 子目录名/文件名」+ 每个文件的 stat：
    目录树是稀疏的，真正贵的是 stat/解析。一次 os.walk 顺手把 size/mtime 拿到，
    之后列表就是拼装。

去重（用户要求「按时间、标题、大小给建议」）：
    1. 先按文件大小分桶 —— 大小不同的绝不可能是同一份内容；
    2. 同桶内按 sha256 确认（哈希按 path+size+mtime 缓存到 data/dupe_index.json，
       第二次查重几乎是读缓存）；
    3. 每组的「保留建议」按 入库完成 && 有知识页 && 修改更新 排序，
       其余逐条给出可读理由（时间更早 / 无知识页 / 体积相同…）。
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import threading
import time
import unicodedata

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from kb_core import config  # noqa: E402
from kb_core import rag_utils as ru  # noqa: E402

ROOT = config.KB_WORKDOCS_DIR

EXTS = set(getattr(config, 'CANDIDATE_EXTS', ())) or {
    '.docx', '.doc', '.pdf', '.pptx', '.ppt', '.xlsx', '.xls', '.wps',
    '.md', '.markdown', '.txt', '.csv', '.html', '.htm',
}

SNAP_TTL = 45.0
_snap = {'ts': 0.0, 'building': False, 'dirs': {}, 'files': {}, 'total': 0, 'size': 0}
_lock = threading.Lock()
_hash_cache = {'ts': 0.0, 'data': {}}
HASH_FILE = os.path.join(config.KB_DATA_ROOT, 'dupe_index.json')


# ── 快照 ────────────────────────────────────────────────────────────────
def _build():
    """一次 os.walk 建快照：dirs[path] = {'dirs':[...], 'files':[...]}。"""
    dirs, files = {}, {}
    total = 0
    size = 0
    for dp, dns, fns in os.walk(ROOT):
        rel = os.path.relpath(dp, ROOT).replace(os.sep, '/')
        if rel == '.':
            rel = ''
        dns[:] = [d for d in dns if not d.startswith(('.', '_'))]
        names = []
        for fn in fns:
            if fn.startswith(('~$', '.')):
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext not in EXTS:
                continue
            p = os.path.join(dp, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            rp = f'{rel}/{fn}' if rel else fn
            files[rp] = {'size': st.st_size, 'mtime': st.st_mtime,
                         'ext': ext.lstrip('.')}
            names.append(fn)
            total += 1
            size += st.st_size
        dirs[rel] = {'dirs': sorted(dns), 'files': names}
    # 递归计数（自底向上累加）：给左侧目录列表显示「这个目录一共多少文件」
    rec = {k: {'files': 0, 'size': 0} for k, v in dirs.items()}
    for rp, meta in files.items():
        cur = rp.rsplit('/', 1)[0] if '/' in rp else ''
        size = int(meta.get('size') or 0)
        while True:
            node = rec.setdefault(cur, {'files': 0, 'size': 0})
            node['files'] += 1
            node['size'] += size
            if not cur:
                break
            cur = cur.rsplit('/', 1)[0] if '/' in cur else ''
    for k, v in rec.items():
        dirs[k]['rec_files'] = v['files']
        dirs[k]['rec_size'] = v['size']
    return dirs, files, total, size


def refresh_async():
    """后台重建快照（不阻塞请求）。"""
    if _snap['building']:
        return
    _snap['building'] = True

    def _run():
        try:
            d, f, n, s = _build()
            with _lock:
                _snap.update({'ts': time.time(), 'dirs': d, 'files': f,
                              'total': n, 'size': s})
        except Exception:
            ru.log.exception('文档快照重建失败')
        finally:
            _snap['building'] = False

    threading.Thread(target=_run, daemon=True, name='docindex-snap').start()


def ensure_snapshot(block: bool = False):
    """快照过期就重建。

    - 一次都没有过（进程刚起）→ 同步建一次（os.walk 8.4k 文件约 0.3s，值得等）；
    - 只是过期 → 后台重建，本次请求先用旧快照（绝不为了「新」让用户点一下等几秒）。
    """
    if not _snap['ts']:
        block = True
    fresh = _snap['ts'] and time.time() - _snap['ts'] < SNAP_TTL
    if fresh:
        return
    if block and not _snap['building']:
        d, f, n, s = _build()
        with _lock:
            _snap.update({'ts': time.time(), 'dirs': d, 'files': f, 'total': n, 'size': s})
        return
    refresh_async()


def snapshot_meta() -> dict:
    ensure_snapshot()
    return {'age': round(time.time() - _snap['ts'], 1) if _snap['ts'] else None,
            'files': _snap['total'], 'size': _snap['size'], 'building': _snap['building']}


# ── 列目录（只读快照） ──────────────────────────────────────────────────
def dirs_of(path='') -> list:
    ensure_snapshot()
    node = _snap['dirs'].get(path or '') or {'dirs': [], 'files': []}
    out = []
    for name in node['dirs']:
        sub = f'{path}/{name}' if path else name
        s = _snap['dirs'].get(sub) or {'dirs': [], 'files': []}
        out.append({'name': name, 'path': sub,
                    'dirs': len(s['dirs']), 'files': len(s['files']),
                    'rec_files': s.get('rec_files', len(s['files'])),
                    'rec_size': s.get('rec_size', 0)})
    return out


def tree() -> dict:
    """整棵目录树（一次返回，前端左侧永久保留、只高亮当前目录）。

    用户 2026-12-06：「点目录别把左边菜单换掉，只把当前目录变个颜色就行」。
    逐层请求会把树做残（进了子目录，上层就不见了），所以这里一次给全量：
    紧凑行 [path, 直属文件数, 递归文件数, 递归体积]，2200 个目录约 130KB，
    前端只渲染「展开的」那几层，展开是纯内存操作，点一下 0 请求。
    """
    ensure_snapshot()
    dirs = _snap['dirs']
    rows = []
    for p, node in dirs.items():
        rows.append([p, len(node.get('files') or ()),
                     node.get('rec_files', 0), node.get('rec_size', 0)])
    rows.sort(key=lambda r: r[0])
    return {'dirs': rows, 'total_files': _snap['total'],
            'total_size': _snap['size'], 'age': round(time.time() - _snap['ts'], 1) if _snap['ts'] else None}


def entries_of(path='') -> list:
    """返回该目录下的文件条目（快照 + 状态映射），按名称排序。"""
    ensure_snapshot()
    node = _snap['dirs'].get(path or '') or {'dirs': [], 'files': []}
    smap = status_map()
    out = []
    for name in node['files']:
        rp = f'{path}/{name}' if path else name
        meta = _snap['files'].get(rp) or {}
        info = smap.get(rp) or {}
        out.append({
            'name': name, 'path': rp, 'ext': meta.get('ext', ''),
            'size': meta.get('size', 0),
            'size_text': _bytes(meta.get('size', 0)),
            'mtime': meta.get('mtime', 0),
            'status': info.get('status') or 'pending',
            'progress': info.get('progress', 0),
            'status_note': info.get('status_note', ''),
            'kpage': info.get('kpage'),
            'domain': info.get('domain', ''),
            'ingested': bool(info),
        })
    return out


_smap = {'ts': 0.0, 'data': None, 'key': None, 'building': False}
SMAP_TTL = 600.0


def _smap_key():
    """索引版本 + 编译状态文件 mtime：变了才需要重算状态。"""
    try:
        from kb_core import wiki_engine as wiki
        ver = wiki.get_version()
    except Exception:
        ver = ''
    try:
        ns = os.path.getmtime(os.path.join(config.KB_DATA_ROOT, 'night_state.json'))
    except OSError:
        ns = 0
    return f'{ver}:{int(ns)}'


def status_map(force: bool = False) -> dict:
    """文件索引入库状态：只用三个便宜来源，不扫 workdocs。

    以前的写法是 stats.inventory()，它为了算状态会重新扫 8.4k 个文件
    （冷的时候 3-4 秒）——用户点一下目录就要等这么久。这里改成：
        wiki.all_sources()（向量库来源）+ 知识页清单 + night_state 编译状态，
    配合 120 秒缓存，平时是 0 次扫描。
    """
    now = time.time()
    key = _smap_key()
    if (not force and _smap['data'] is not None
            and _smap['key'] == key and now - _smap['ts'] < SMAP_TTL):
        return _smap['data']
    # 有旧数据就先给旧的，重建丢到后台线程 —— 用户点目录不该为「新」等 3 秒
    if not force and _smap['data'] is not None and not _smap['building']:
        _smap['building'] = True
        threading.Thread(target=_rebuild_smap, args=(key,), daemon=True,
                         name='docindex-smap').start()
        return _smap['data']
    return _rebuild_smap(key)


def _rebuild_smap(key=None) -> dict:
    _smap['building'] = True
    now = time.time()
    key = key or _smap_key()
    ensure_snapshot()
    try:
        from kb_core import wiki_engine as wiki
        ingested = set(wiki.all_sources())
    except Exception:
        ingested = set()
    try:
        from kb_core import stats
        kpages = {}
        for pg in stats.load_kpages():
            src = str(pg.get('source') or '')
            if src and src not in kpages:
                kpages[src] = {'id': pg.get('id'), 'title': pg.get('title'),
                               'category': pg.get('category')}
    except Exception:
        kpages = {}
    try:
        ns = ru.read_json(os.path.join(config.KB_DATA_ROOT, 'night_state.json'), {}) or {}
        compiled = {_rel(x) for x in (ns.get('compiled') or []) if isinstance(x, str)}
        failed = {_rel(x) for x in (ns.get('failed') or []) if isinstance(x, str)}
    except Exception:
        compiled, failed = set(), set()
    data = {}
    for rp in _snap['files']:
        if rp in ingested:
            st, prog, note = 'completed', 100, '已解析入库，可检索'
        elif rp in compiled:
            st, prog, note = 'processing', 70, '已抽取知识，待补向量索引'
        elif rp in failed:
            st, prog, note = 'failed', 25, '解析失败，可重新处理'
        else:
            st, prog, note = 'pending', 0, '等待入库'
        top = rp.split('/')[0] if '/' in rp else ''
        data[rp] = {'path': rp, 'status': st, 'progress': prog,
                    'status_note': note, 'kpage': kpages.get(rp),
                    'domain': top or '根目录'}
    _smap.update({'ts': now, 'data': data, 'key': key, 'building': False})
    return data


def _rel(path):
    try:
        return os.path.relpath(path, ROOT).replace(os.sep, '/')
    except ValueError:
        return path


def _bytes(n):
    n = int(n or 0)
    if n >= 1073741824:
        return f'{n / 1073741824:.1f} GB'
    if n >= 1048576:
        return f'{n / 1048576:.1f} MB'
    if n >= 1024:
        return f'{round(n / 1024)} KB'
    return f'{n} B'


# ── 去重 ────────────────────────────────────────────────────────────────
def _load_hashes() -> dict:
    now = time.time()
    if _hash_cache['data'] and now - _hash_cache['ts'] < 600:
        return _hash_cache['data']
    d = ru.read_json(HASH_FILE, {}) or {}
    _hash_cache.update({'ts': now, 'data': d if isinstance(d, dict) else {}})
    return _hash_cache['data']


def _save_hashes(d: dict):
    ru.write_json(HASH_FILE, d)
    _hash_cache.update({'ts': time.time(), 'data': d})


def _sha256(path, limit=None) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        if limit:
            h.update(f.read(limit))
        else:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                h.update(chunk)
    return h.hexdigest()


# ── 去重 ────────────────────────────────────────────────────────────────
# 用户口径（2026-12-06）：「查重得先问清楚查哪儿——应该查当前目录下的重复；
#   查完了要给智能建议：哪份保留、哪份删，哪份最新、哪份最全。不是最大就要留，
#   要留最后那版。用户也可以自己改。」
# 所以这里两条腿：
#   ① 完全相同（sha256 一致）—— 铁证，直接建议只留一份；
#   ② 疑似同一份文件的多个版本（名字归一后相同：v1/v2、定稿/初稿、副本(1)、尾部日期）
#      —— 版本号 + 修改时间 + 体积 + 入库状态一起算分，给出保留/删除建议与理由。

RE_EXT = re.compile(r'\.[A-Za-z0-9]{1,5}$')
RE_SEP = re.compile(r'[\s\-_—·．.、,，:：;；()\[\]【】「」『』""\'’]+')
# 版本词只在「名字末尾」或「末尾括号里」才算版本标记：
# 否则「正式职工名单」「讨论稿汇编」这类标题会被误认成版本。
_VER_RANK = {
    '最终版': 100, '最终稿': 100, '终稿': 100, '终版': 100, '定稿': 100,
    '定版': 100, '签发版': 100, '报批稿': 100, '批复稿': 100, '盖章版': 100,
    '发布版': 100, '正式版': 95, 'final': 100,
    '修订版': 80, '修改版': 80, '校订版': 80, '补充版': 80, '调整版': 80,
    'revised': 80, 'revision': 80,
    '送审版': 60, '评审版': 60, '审阅版': 60, '讨论稿': 60, '征求意见稿': 60,
    '初稿': 20, '草稿': 20, '初版': 20, 'draft': 20,
    '副本': 5, '拷贝': 5, '复制': 5, '备份': 5, 'copy': 5, 'backup': 5,
}
_MARK_ALT = '|'.join(sorted(map(re.escape, _VER_RANK), key=len, reverse=True))
RE_END_MARK = re.compile(
    r'\s*(?:[\(\[【]\s*(%s)\s*[\)\]】]|[-_—· ]?(%s))\s*$' % (_MARK_ALT, _MARK_ALT), re.I)
RE_COPY_NUM = re.compile(r'\s*[\(\[]\s*(?:副本\s*)?(\d{1,2})\s*[\)\]]\s*$')
RE_VER_TOK = re.compile(
    r'\s*(?:[-_—· ]?(?:v|ver|version)\.?\s*(\d{1,3}(?:\.\d{1,3})?)'
    r'|版本\s*(\d{1,3})|第\s*(\d{1,3})\s*版)\s*$', re.I)
RE_TRAIL_DATE = re.compile(r'\s*[-_—·]?(?:20\d{2})[-_.年]?(\d{1,2})[-_.月]?(\d{1,2})日?\s*$')
_RE_TRIM = ' \t\\-_—·（(【['   # 反斜杠要写成 \\，否则 Python 3.12 报 SyntaxWarning


def _norm_name(fn: str) -> tuple:
    """文件名归一：去掉扩展名、末尾版本词/版本号/副本序号/尾部日期。

    返回 (归一后的名字, 版本分, 命中的版本标记)。版本分越高越像「后面的版本」。
    """
    base = RE_EXT.sub('', fn or '')
    base = unicodedata.normalize('NFKC', base).strip()
    rank, mark = 0, ''
    for _ in range(5):
        m = RE_END_MARK.search(base)
        if m:
            w = (m.group(1) or m.group(2) or '')
            key = w.lower()
            if _VER_RANK.get(key, 0) > rank:
                rank, mark = _VER_RANK[key], w
            base = base[:m.start()].rstrip(_RE_TRIM)
            continue
        m = RE_VER_TOK.search(base)
        if m and len(base[:m.start()].strip()) >= 2:
            v = m.group(1) or m.group(2) or m.group(3) or '0'
            try:
                n = int(str(v).split('.')[0])
            except ValueError:
                n = 0
            if 40 + min(n, 20) > rank:
                rank, mark = 40 + min(n, 20), (m.group(0).strip() or f'v{n}')
            base = base[:m.start()].rstrip(_RE_TRIM)
            continue
        m = RE_COPY_NUM.search(base)
        if m and len(base[:m.start()].strip()) >= 2:
            base = base[:m.start()].rstrip(_RE_TRIM)
            continue
        break
    norm = RE_SEP.sub('', unicodedata.normalize('NFKC', base).lower())
    return norm, rank, mark


def _clean_scope(scope) -> str:
    s = str(scope or '').replace('\\', '/').strip().strip('/')
    parts = [p for p in s.split('/') if p and p not in ('.', '..')]
    return '/'.join(parts)


def _in_scope(rp: str, scope: str, deep: bool) -> bool:
    if not scope:
        return True
    if deep:
        return rp == scope or rp.startswith(scope + '/')
    parent = rp.rsplit('/', 1)[0] if '/' in rp else ''
    return parent == scope


_dupe_cache = {}          # 'scope|deep' -> {'ts': float, 'data': dict}
DUPE_TTL = 90.0


def find_dupes(max_groups=200, refresh=False, scope='', deep=True) -> dict:
    key = f'{_clean_scope(scope)}|{1 if deep else 0}'
    c = _dupe_cache.get(key)
    if not refresh and c and time.time() - c['ts'] < DUPE_TTL:
        d = dict(c['data'])
        d['groups'] = d['groups'][:max_groups]
        d['cached'] = True
        return d
    return _find_dupes(max_groups, refresh, scope, deep)


def _member(rp, files, smap, vrank=0, vmark='') -> dict:
    meta = files.get(rp) or {}
    info = smap.get(rp) or {}
    status = info.get('status') or 'pending'
    size = int(meta.get('size') or 0)
    return {
        'path': rp, 'name': os.path.basename(rp),
        'dir': rp.rsplit('/', 1)[0] if '/' in rp else '',
        'size': size, 'size_text': _bytes(size),
        'mtime': meta.get('mtime', 0),
        'updated': time.strftime('%Y-%m-%d %H:%M', time.localtime(meta.get('mtime') or 0)),
        'status': status, 'status_cn': _status_cn(status),
        'kpage': info.get('kpage') or None, 'ingested': bool(info),
        'vrank': int(vrank or 0), 'vmark': vmark or '',
        'deep': rp.count('/'),
    }


def _find_dupes(max_groups=200, refresh=False, scope='', deep=True) -> dict:
    ensure_snapshot()
    files = _snap['files']
    scope = _clean_scope(scope)
    smap = status_map()
    scoped = {rp: m for rp, m in files.items() if _in_scope(rp, scope, deep)}

    # ① 完全相同：先按大小分桶（大小不同绝不可能是同一份内容），桶内 sha256 确认
    by_size = {}
    for rp, meta in scoped.items():
        by_size.setdefault(int(meta.get('size') or 0), []).append(rp)
    candidates = {s: ps for s, ps in by_size.items() if len(ps) > 1 and s > 0}

    if refresh:
        invalidate(block=True)
        files = _snap['files']
        scoped = {rp: m for rp, m in files.items() if _in_scope(rp, scope, deep)}
    cache = _load_hashes()
    new_cache = dict(cache)
    changed = False
    hashed = 0
    ident = []
    ident_of = {}
    for size, paths in candidates.items():
        buckets = {}
        for rp in paths:
            meta = files[rp]
            hkey = f'{size}:{int(meta.get("mtime") or 0)}'
            rec = cache.get(rp)
            if rec and rec.get('key') == hkey and rec.get('sha'):
                digest = rec['sha']
            else:
                try:
                    digest = _sha256(os.path.join(ROOT, rp))
                    hashed += 1
                except OSError:
                    continue
                new_cache[rp] = {'key': hkey, 'sha': digest, 'size': size}
                changed = True
            buckets.setdefault(digest, []).append(rp)
        for digest, members in buckets.items():
            if len(members) < 2:
                continue
            g = _group(members, digest, files, smap)
            g['kind'] = 'identical'
            g['title'] = f'{len(members)} 份内容完全相同'
            ident.append(g)
            for r in members:
                ident_of[r] = digest
    if changed:
        live = {k: v for k, v in new_cache.items() if k in files}
        _save_hashes(live)

    # ② 疑似同一份的多个版本：名字归一后相同（v1/v2、定稿/初稿、副本(1)、尾部日期）
    vbuckets = {}
    for rp in scoped:
        meta = scoped[rp]
        if int(meta.get('size') or 0) <= 0:
            continue
        norm, rank, mark = _norm_name(os.path.basename(rp))
        if len(norm) < 2:
            continue
        vbuckets.setdefault((meta.get('ext') or '', norm), []).append((rp, rank, mark))

    # 同一份内容在「版本组」里只留一行：按哈希折叠（哈希缓存命中才折叠，
    # 不为了查重去读 160GB），并优先用「完全相同」组里选出的那一份当代表。
    keep_of_digest = {g['sha']: g['keep'] for g in ident}
    ident_removes = set()
    for g in ident:
        ident_removes.update(g['remove'])
    versions = []
    for (ext, norm), items in vbuckets.items():
        if len(items) < 2:
            continue
        if len(norm) < 4 and not all(it[2] for it in items):
            continue
        reps = {}
        for rp, rank, mark in items:
            meta = scoped[rp]
            rec = cache.get(rp)
            ok = bool(rec) and rec.get('key') == f'{int(meta.get("size") or 0)}:{int(meta.get("mtime") or 0)}'
            k = ('sha:' + rec['sha']) if ok else ('p:' + rp)
            reps.setdefault(k, []).append((rp, rank, mark))
        if len(reps) < 2:
            continue
        rows = []
        for k, group in reps.items():
            pick = None
            if k.startswith('sha:'):
                want = keep_of_digest.get(k[4:20])
                for it in group:
                    if it[0] == want:
                        pick = it
                        break
            if pick is None:
                # 同一个路径不要同时出现在「完全相同」组和「版本」组里：
                # 已经在「完全相同」组里被建议删掉的副本，这里直接跳过
                cand = [it for it in group if it[0] not in ident_removes]
                if not cand:
                    continue
                pick = min(cand, key=lambda t: (t[0].count('/'), len(t[0])))
            m = _member(pick[0], files, smap, pick[1], pick[2])
            m['copies'] = len(group)
            m['copies_paths'] = [g[0] for g in group if g[0] != pick[0]][:100]
            rows.append(m)
        if len(rows) < 2:
            continue
        rows.sort(key=_keep_score('version'), reverse=True)
        keep = rows[0]
        remove = rows[1:]
        if not remove:
            continue
        versions.append({
            'kind': 'version',
            'title': (f'{len(rows)} 个版本（疑似同一份文件）' if any(r['vrank'] for r in rows)
                      else f'{len(rows)} 份同名但内容不同（可能重复存放）'),
            'sha': '', 'size': keep['size'], 'size_text': keep['size_text'],
            'members': rows, 'keep': keep['path'],
            'remove': [r['path'] for r in remove],
            'reasons': [{'path': r['path'], 'reason': _cmp_reasons(r, keep, 'version')}
                        for r in remove],
            'keep_reasons': _why_keep(keep, 'version', rows),
            'label': os.path.basename(keep['path']),
            'ext': ext,
            'reclaim': sum(r['size'] for r in remove),
            'safe': any(r['vrank'] for r in rows),
        })

    for g in ident:
        g['keep_reasons'] = _why_keep(g['keep_row'], 'identical', g['members'])
        g['label'] = os.path.basename(g['keep'])
        g['ext'] = os.path.splitext(g['keep'])[1].lstrip('.').lower()

    groups = ident + versions
    for g in groups:
        g.pop('keep_row', None)
    groups.sort(key=lambda g: (g['reclaim'], len(g['members'])), reverse=True)
    data = {
        'groups': groups, 'group_total': len(groups),
        'reclaim': sum(g['reclaim'] for g in groups),
        'remove_total': sum(len(g['remove']) for g in groups),
        'ident_total': len(ident), 'version_total': len(versions),
        'hashed': hashed, 'compared': len(candidates),
        'scope': scope, 'deep': bool(deep),
        'scan': {'files': len(scoped), 'dirs': len(_snap['dirs'])},
    }
    _dupe_cache[f'{scope}|{1 if deep else 0}'] = {'ts': time.time(), 'data': data}
    out = dict(data)
    out['groups'] = groups[:max_groups]
    out['cached'] = False
    return out


def _keep_score(kind):
    """保留建议的打分：越靠前越该留。"""
    if kind == 'version':
        # 版本分 → 修改时间 → 体积（完整版） → 入库/知识页
        return lambda r: (r['vrank'], r['mtime'], r['size'],
                          2 if r['status'] == 'completed' else 0,
                          1 if r['kpage'] else 0)
    # 完全相同：入库完成 → 有知识页 → 更晚修改 → 路径更浅 → 名字更短
    return lambda r: (2 if r['status'] == 'completed' else 0,
                      2 if r['kpage'] else 0,
                      r['mtime'], -r['deep'], -len(r['name']))


def _cmp_reasons(r, k, kind) -> str:
    why = []
    if kind == 'version' and r['vrank'] < k['vrank']:
        why.append(f'版本更早（{r["vmark"] or "未标版本"} < {k["vmark"] or "未标版本"}）')
    if r['mtime'] < k['mtime'] - 60:
        why.append(f'修改更早（{r["updated"]}）')
    if k['size'] > 0 and r['size'] < k['size'] * 0.9:
        why.append(f'体积小 {round((1 - r["size"] / k["size"]) * 100)}%（内容可能不全）')
    if r['status'] != k['status']:
        why.append(f'入库状态更差（{r["status_cn"]}）')
    if k['kpage'] and not r['kpage']:
        why.append('没有知识页')
    if r['deep'] > k['deep']:
        why.append('在更深的目录里')
    if not why:
        if kind == 'identical':
            why.append('内容完全相同')
        elif r['size'] > k['size']:
            why.append('体积更大，但不是最新版本')
        else:
            why.append('同名但内容不同，保留版更新')
    return '；'.join(why)


def _why_keep(k, kind, rows) -> str:
    why = []
    if kind == 'version' and k['vmark']:
        why.append(f'标了「{k["vmark"]}」')
    if len(rows) > 1:
        mt = [r['mtime'] for r in rows]
        if k['mtime'] == max(mt) and k['mtime'] > min(mt) + 60:
            why.append(f'修改最新（{k["updated"]}）')
        sizes = [r['size'] for r in rows]
        if (kind == 'version' and k['size'] == max(sizes)
                and k['size'] > min(sizes)):
            why.append(f'体积最大（{k["size_text"]}）')
    others = [r for r in rows if r['path'] != k['path']]
    if k['status'] == 'completed' and any(r['status'] != 'completed' for r in others):
        why.append('已入库')
    if k['kpage']:
        why.append('有知识页')
    return '；'.join(why) or '内容相同的任意一份'


def _group(members, digest, files, smap) -> dict:
    rows = [_member(rp, files, smap) for rp in members]
    rows.sort(key=_keep_score('identical'), reverse=True)
    keep = rows[0]
    remove = rows[1:]
    return {
        'sha': digest[:16], 'size': keep['size'], 'size_text': keep['size_text'],
        'safe': True, 'kind': 'identical',
        'members': rows, 'keep': keep['path'], 'remove': [r['path'] for r in remove],
        'reasons': [{'path': r['path'], 'reason': _cmp_reasons(r, keep, 'identical')}
                    for r in remove],
        'reclaim': keep['size'] * len(remove),
        'keep_row': keep,
    }


def _status_cn(s):
    return {'completed': '已完成', 'processing': '处理中', 'pending': '待处理',
            'failed': '异常'}.get(s, s)


def invalidate(block: bool = False):
    """写操作之后调用。默认异步重建；block=True 时同步重建（写操作后紧接着要列目录）。"""
    _smap.update({'ts': 0.0, 'data': None})
    _snap.update({'ts': 0.0})
    _dupe_cache.clear()
    if block:
        ensure_snapshot()
    else:
        refresh_async()


if __name__ == '__main__':
    t = time.time()
    ensure_snapshot(block=True)
    print(f'快照: {_snap["total"]} 文件 / {len(_snap["dirs"])} 目录 / {time.time() - t:.2f}s')
    t = time.time()
    r = find_dupes()
    print(f'重复组 {r["group_total"]}，可回收 {_bytes(r["reclaim"])}，'
          f'新算哈希 {r["hashed"]}，耗时 {time.time() - t:.2f}s')
    for g in r['groups'][:3]:
        print(g['size_text'], 'keep=', g['keep'])
        for x in g['reasons'][:3]:
            print('   删', x['path'], '|', x['reason'])
