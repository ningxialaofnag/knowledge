# 由 scripts/extract_kb_core.py 从 rag-stack/fileops.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""fileops.py — 文档库的文件级操作：目录树 / 上传 / 新建目录 / 重命名 / 移动 / 删除。

设计口径（2026-12-06）：
- 一切路径都是相对 ``config.KB_WORKDOCS_DIR`` 的 POSIX 路径；所有写操作都过
  ``ensure_under``，绝对路径、``..``、软链越界一律 ValueError。
- 文档管理的对象是**文件**，不是文件内容：这里只做「搬、改名、加、删」，
  不改正文。
- 改名/移动之后**不重新解析**：向量库的 ``source`` 列和知识页里的 ``source``
  同步改掉即可，否则 8.5k 份文档重解析要几小时。只有新增文件才走入库流水线。
- 目录文件数是「递归」的，用一次 os.walk 建表并缓存 30s，供左侧目录树显示。
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from kb_core import config  # noqa: E402
from kb_core import rag_utils as ru  # noqa: E402

ROOT = config.KB_WORKDOCS_DIR

ALLOWED_EXTS = set(getattr(config, 'CANDIDATE_EXTS', ())) or {
    '.docx', '.doc', '.pdf', '.pptx', '.ppt', '.xlsx', '.xls', '.wps',
    '.md', '.markdown', '.txt', '.csv', '.html', '.htm',
}

# 历史上传覆盖留下的可见旧版本（原名.old.YYYYMMDDHHMMSS[.pid]）。A-28 之后
# 新版本进隐藏历史目录；这里同时把旧格式从文档列表里隐藏，避免继续污染列表。
_OLD_ARCHIVE_RE = re.compile(r'\.old\.\d{14}(?:\.\d+)?$')

_cache = {'ts': 0.0, 'dirs': None}
TREE_TTL = 30.0


# ── 路径安全 ────────────────────────────────────────────────────────────
def norm(rel) -> str:
    """规范化成相对 POSIX 路径；穿越/绝对路径直接拒。"""
    raw = str(rel or '').strip().replace('\\', '/')
    if raw.startswith('/'):
        raise ValueError('路径不合法：不允许绝对路径')
    s = raw
    while s.startswith('./'):
        s = s[2:]
    s = s.strip('/')
    if s in ('', '.'):
        return ''
    parts = [p for p in s.split('/') if p not in ('', '.')]
    if any(p == '..' for p in parts):
        raise ValueError('路径不合法：不允许 ..')
    return '/'.join(parts)


def abs_of(rel) -> str:
    rel = norm(rel)
    return ru.ensure_under(os.path.join(ROOT, rel) if rel else ROOT, ROOT)


def rel_of(abs_path) -> str:
    return os.path.relpath(abs_path, ROOT).replace(os.sep, '/')


# ── 目录扫描 / 计数 ─────────────────────────────────────────────────────
def scan_tree(force: bool = False) -> dict:
    """一次 os.walk 建出「每个目录递归文件数/字节数」，缓存 30s。"""
    now = time.time()
    if not force and _cache['dirs'] is not None and now - _cache['ts'] < TREE_TTL:
        return _cache['dirs']
    out = {}
    for dp, dns, fns in os.walk(ROOT):
        dns[:] = [d for d in dns if not d.startswith(('.', '_'))]
        rel = rel_of(dp) if dp != ROOT else ''
        out[rel] = {'files': 0, 'size': 0}
    for dp, dns, fns in os.walk(ROOT):
        dns[:] = [d for d in dns if not d.startswith(('.', '_'))]
        rel = rel_of(dp) if dp != ROOT else ''
        for fn in fns:
            if fn.startswith(('~$', '.')):
                continue
            try:
                size = os.path.getsize(os.path.join(dp, fn))
            except OSError:
                size = 0
            cur = rel
            while True:
                node = out.setdefault(cur, {'files': 0, 'size': 0})
                node['files'] += 1
                node['size'] += size
                if not cur:
                    break
                cur = cur.rsplit('/', 1)[0] if '/' in cur else ''
    _cache.update({'ts': now, 'dirs': out})
    return out


def invalidate():
    _cache.update({'ts': 0.0, 'dirs': None})
    _smap.update({'ts': 0.0, 'data': None})
    try:
        from kb_core.knowledge import docindex
        # 写操作刚改完磁盘，紧接着就要列目录：这里同步重建快照（8.4k 文件约 0.3s），
        # 否则用户会先看到旧目录、45 秒后才变。
        docindex.invalidate(block=True)
    except Exception:
        pass


# 文件状态表单独缓存 120s：stats.inventory() 冷的时候要扫 8.5k 个文件（3-5 秒），
# 每翻一层目录都重算会让「点目录」变成转圈 5 秒。写操作会显式 invalidate()。
_smap = {'ts': 0.0, 'data': None}
SMAP_TTL = 120.0


def status_map(force: bool = False) -> dict:
    """rel -> {status, kpage, ext, type, domain, size, updated, ingested}"""
    now = time.time()
    if not force and _smap['data'] is not None and now - _smap['ts'] < SMAP_TTL:
        return _smap['data']
    try:
        from kb_core import stats
        inv = stats.inventory()
        rows = inv.get('docs') or []
    except Exception:
        rows = []
    data = {r['path']: r for r in rows if isinstance(r, dict) and r.get('path')}
    _smap.update({'ts': now, 'data': data})
    return data


# ── 列目录 ──────────────────────────────────────────────────────────────
def _ftxt(n):
    n = int(n or 0)
    if n >= 1073741824:
        return '%.1f GB' % (n / 1073741824)
    if n >= 1048576:
        return '%.1f MB' % (n / 1048576)
    if n >= 1024:
        return '%d KB' % round(n / 1024)
    return '%d B' % n


def _disk_only(rel, base, known):
    """磁盘上有、快照里没有的文件（图片/压缩包/音视频/旧版格式…）。

    为什么要有：docindex 只索引能解析的扩展名，而上传自 2026-12-11 起任何类型
    都收。收下却列不出来，用户看到的就是「传完以后哪都找不到」——同一个坑
    已经踩过两次（先是整批被拒，后是收了不显示）。这里补成「已归档」行，
    文件、目录、大小、改名/移动/删除都有，只是不进知识库、没有知识页。
    """
    out = []
    try:
        it = os.scandir(base)
    except OSError:
        return out
    with it:
        for e in it:
            try:
                if (e.name in known or e.name.startswith(('~$', '.'))
                        or _OLD_ARCHIVE_RE.search(e.name)):
                    continue
                if not e.is_file(follow_symlinks=False):
                    continue
                st = e.stat()
            except OSError:
                continue
            ext = os.path.splitext(e.name)[1].lower()
            rp = f'{rel}/{e.name}' if rel else e.name
            out.append({'name': e.name, 'path': rp, 'ext': ext.lstrip('.'),
                        'size': st.st_size, 'size_text': _ftxt(st.st_size),
                        'mtime': st.st_mtime, 'status': 'archived', 'progress': 0,
                        'status_note': '已归档 · 不入库（非文档类型）',
                        'kpage': None, 'domain': '', 'ingested': False,
                        'archived': True})
    return out


def list_dir(rel='', q='', status='', limit=200, offset=0) -> dict:
    """列目录：目录只列「当前层的子目录」，文件分页返回（读 docindex 快照，O(1)）。"""
    from kb_core.knowledge import docindex
    rel = norm(rel)
    base = abs_of(rel)
    if not os.path.isdir(base):
        raise ValueError('目录不存在')
    dirs = docindex.dirs_of(rel)
    files = docindex.entries_of(rel)
    files.extend(_disk_only(rel, base, {f['name'] for f in files}))
    q = (q or '').strip().lower()
    if q:
        dirs = [d for d in dirs if q in d['name'].lower() or q in d['path'].lower()]
        files = [f for f in files if q in f['name'].lower() or q in f['path'].lower()]
    if status:
        files = [f for f in files if f['status'] == status]
    files.sort(key=lambda x: x['name'].lower())
    total = len(files)
    limit = max(1, min(int(limit or 200), 1000))
    offset = max(0, int(offset or 0))
    page = files[offset:offset + limit]
    for f in page:
        f.setdefault('type', _type_label('.' + f['ext']))
    node = docindex._snap['dirs'].get(rel) or {}
    parent = rel.rsplit('/', 1)[0] if '/' in rel else ''
    return {
        'path': rel, 'parent': parent, 'dirs': dirs, 'files': page,
        'total_files': len(files), 'dir_files': node.get('rec_files', total),
        'total_size': node.get('rec_size', 0),
        'offset': offset, 'limit': limit, 'has_more': offset + limit < total,
        'trail': _trail(rel),
    }


def _trail(rel):
    out = [{'name': '文档库', 'path': ''}]
    if not rel:
        return out
    cur = ''
    for part in rel.split('/'):
        cur = f'{cur}/{part}' if cur else part
        out.append({'name': part, 'path': cur})
    return out


def _size(e):
    try:
        return e.stat(follow_symlinks=False).st_size
    except OSError:
        return 0


def _mtime_text(e):
    try:
        return time.strftime('%Y-%m-%d %H:%M', time.localtime(e.stat().st_mtime))
    except OSError:
        return ''


def _type_label(ext):
    return {'.docx': 'Word', '.doc': 'Word', '.pdf': 'PDF', '.xlsx': 'Excel',
            '.xls': 'Excel', '.pptx': 'PPT', '.ppt': 'PPT', '.md': 'Markdown',
            '.txt': '文本', '.csv': 'CSV'}.get(ext, ext.lstrip('.').upper())


def bytes_text(n):
    n = int(n or 0)
    if n >= 1048576:
        return f'{n / 1048576:.1f} MB'
    if n >= 1024:
        return f'{round(n / 1024)} KB'
    return f'{n} B'


# ── 写操作 ──────────────────────────────────────────────────────────────
def mkdir(rel) -> dict:
    rel = norm(rel)
    if not rel:
        raise ValueError('缺少目录名')
    target = abs_of(rel)
    if os.path.exists(target):
        raise ValueError('同名目录已存在')
    os.makedirs(target)
    invalidate()
    return {'path': rel}


def _check_name(name: str) -> str:
    name = str(name or '').strip()
    if not name or name in ('.', '..'):
        raise ValueError('名称不能为空')
    if any(c in name for c in '/\\:*?"<>|'):
        raise ValueError('名称里不能包含 / \\ : * ? " < > |')
    if len(name) > 120:
        raise ValueError('名称太长')
    return name


def rename(rel, new_name) -> dict:
    rel = norm(rel)
    if not rel:
        raise ValueError('不能重命名根目录')
    new_name = _check_name(new_name)
    src = abs_of(rel)
    if not os.path.exists(src):
        raise ValueError('文件不存在')
    parent = rel.rsplit('/', 1)[0] if '/' in rel else ''
    new_rel = f'{parent}/{new_name}' if parent else new_name
    dst = abs_of(new_rel)
    if os.path.exists(dst):
        raise ValueError('同名文件/目录已存在')
    os.rename(src, dst)
    invalidate()
    return {'old': rel, 'new': new_rel, 'is_dir': os.path.isdir(dst)}


def move(paths, to_rel) -> dict:
    to_rel = norm(to_rel)
    dest_dir = abs_of(to_rel)
    if not os.path.isdir(dest_dir):
        raise ValueError('目标目录不存在')
    done, failed = [], []
    for rel in paths or []:
        try:
            rel = norm(rel)
            if not rel:
                raise ValueError('不能移动根目录')
            src = abs_of(rel)
            if not os.path.exists(src):
                raise ValueError('不存在')
            name = os.path.basename(rel)
            parent = rel.rsplit('/', 1)[0] if '/' in rel else ''
            if parent == to_rel:
                raise ValueError('已在目标目录')
            if to_rel == rel or to_rel.startswith(rel + '/'):
                raise ValueError('不能移动到自身或其子目录')
            new_rel = f'{to_rel}/{name}' if to_rel else name
            dst = abs_of(new_rel)
            if os.path.exists(dst):
                raise ValueError('目标已有同名项')
            shutil.move(src, dst)
            done.append({'old': rel, 'new': new_rel})
        except Exception as e:  # noqa: BLE001
            failed.append({'path': str(rel), 'error': str(e)[:100]})
    invalidate()
    return {'moved': done, 'failed': failed}


def save_uploads(items) -> dict:
    """items: [(相对路径, bytes)]，保留文件夹层级。"""
    saved, rejected = [], []
    max_mb = getattr(config, 'MAX_FILE_MB', 200)
    for rel, data in items or []:
        try:
            rel = norm(rel)
            if not rel:
                raise ValueError('文件名为空')
            ext = os.path.splitext(rel)[1].lower()
            if ext not in ALLOWED_EXTS:
                raise ValueError(f'不支持的类型 {ext}')
            if len(data) > max_mb * 1024 * 1024:
                raise ValueError(f'超过 {max_mb}MB')
            dst = abs_of(rel)
            os.makedirs(os.path.dirname(dst) or ROOT, exist_ok=True)
            if os.path.exists(dst):
                if _same_bytes(dst, data):
                    saved.append({'path': rel, 'size': len(data), 'skipped': '内容未变'})
                    continue
                raise ValueError('同名文件已存在')
            tmp = dst + f'.tmp.{os.getpid()}'
            with open(tmp, 'wb') as f:
                f.write(data)
            os.replace(tmp, dst)
            saved.append({'path': rel, 'size': len(data)})
        except Exception as e:  # noqa: BLE001
            rejected.append({'path': str(rel), 'error': str(e)[:120]})
    invalidate()
    return {'saved': saved, 'rejected': rejected}


def _same_bytes(path, data) -> bool:
    try:
        if os.path.getsize(path) != len(data):
            return False
        with open(path, 'rb') as f:
            return f.read() == data
    except OSError:
        return False


# ── 改名/移动后同步索引里的 source ──────────────────────────────────────
def _retag(old, new) -> dict:
    """把向量库与知识页里的 source 从 old 改成 new（不重新解析）。"""
    out = {'chunks': 0, 'kpages': 0}
    try:
        from kb_core import wiki_engine as wiki
        with ru.FileLock(wiki.WRITE_LOCK, timeout=180):
            db = wiki.get_db()
            name = wiki.table_name()
            if name in db.table_names():
                tbl = db.open_table(name)
                tbl.update(where=f"source = {ru.sql_quote(old)}",
                           values={'source': new})
        wiki.bump_version()
        wiki._invalidate_stats()
        out['chunks'] = 1
    except Exception as e:  # noqa: BLE001
        ru.log.warning('更新向量库 source 失败 %s -> %s: %s', old, new, e)
    try:
        out['kpages'] = _retag_kpages(old, new)
    except Exception as e:  # noqa: BLE001
        ru.log.warning('更新知识页 source 失败: %s', e)
    _retag_states(old, new)
    return out


def _retag_kpages(old, new) -> int:
    import glob
    import json
    n = 0
    for f in glob.glob(os.path.join(config.KB_KPAGE_DIR, '*.json')):
        try:
            with open(f, encoding='utf-8') as fh:
                d = json.load(fh)
        except Exception:
            continue
        if not isinstance(d, dict) or str(d.get('source') or '') != old:
            continue
        d['source'] = new
        d['source_name'] = os.path.basename(new)
        ru.write_json(f, d)
        n += 1
    return n


def _retag_states(old, new):
    """night_state 里记的是绝对路径，一并改掉，免得状态对不上。"""
    import json
    p = os.path.join(config.KB_DATA_ROOT, 'night_state.json')
    try:
        with open(p, encoding='utf-8') as fh:
            ns = json.load(fh)
    except Exception:
        return
    if not isinstance(ns, dict):
        return
    old_abs = os.path.abspath(abs_of(old))
    new_abs = os.path.abspath(abs_of(new))
    changed = False
    for bucket in ('compiled', 'failed'):
        lst = ns.get(bucket)
        if not isinstance(lst, list):
            continue
        for i, item in enumerate(lst):
            if os.path.abspath(str(item)) == old_abs:
                lst[i] = new_abs
                changed = True
    fa = ns.get('failed_attempts')
    if isinstance(fa, dict) and old_abs in fa:
        fa[new_abs] = fa.pop(old_abs)
        changed = True
    if changed:
        try:
            ru.write_json(p, ns)
        except Exception:
            pass


def retag_tree(old, new) -> dict:
    """目录级改名/移动：把该前缀下所有已入库 source 同步改掉。"""
    try:
        from kb_core import wiki_engine as wiki
        srcs = [s for s in wiki.all_sources() if s == old or s.startswith(old + '/')]
    except Exception:
        srcs = []
    done = 0
    failed = []
    for s in srcs:
        tgt = new + s[len(old):]
        try:
            _retag(s, tgt)
            done += 1
        except Exception as e:  # noqa: BLE001
            failed.append({'source': s, 'error': str(e)[:100]})
    if srcs:
        invalidate()
    return {'retagged': done, 'failed': failed, 'sources': len(srcs)}


if __name__ == '__main__':
    import json
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'ls'
    if cmd == 'ls':
        print(json.dumps(list_dir(sys.argv[2] if len(sys.argv) > 2 else ''),
                         ensure_ascii=False, indent=1)[:4000])
    elif cmd == 'tree':
        t = scan_tree(force=True)
        print(json.dumps({'dirs': len(t), 'files': t.get('', {}).get('files', 0)},
                         ensure_ascii=False))
    else:
        print('用法: fileops.py [ls|tree] [path]')
