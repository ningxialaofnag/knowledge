"""文章清单：跨目录列出文档库里的文章，供「文章管理」分区使用。

文档管理拆成「目录管理」和「文章管理」后，目录管理只列目录；文章管理不再
受当前目录限制，需要一次拿到文档库里的全部文章（可再按目录、关键字和状态
筛选、分页）。本模块只读，不改文件、不启动任何进程。

数据来源与 ``fileops.list_dir`` 一致：
- 能解析入库的文件来自 ``docindex`` 快照 + 状态映射；
- 图片/压缩包等不在索引里的文件由 ``fileops._disk_only`` 补成「已归档」行，
  仍然可被文章管理看到和删除。
"""
from __future__ import annotations

import os
import time

from kb_core import config
from kb_core.knowledge import docindex, fileops

_CACHE = {'key': None, 'rows': []}


def invalidate() -> None:
    _CACHE.update({'key': None, 'rows': []})


def _updated(ts) -> str:
    try:
        return time.strftime('%Y-%m-%d %H:%M', time.localtime(float(ts or 0)))
    except (TypeError, ValueError, OSError):
        return ''


def _row(path: str, meta: dict, info: dict) -> dict:
    ext = str(meta.get('ext') or '').lstrip('.')
    return {
        'name': meta.get('name') or os.path.basename(path),
        'path': path,
        'ext': ext,
        'type': fileops._type_label('.' + ext) if ext else '',
        'size': int(meta.get('size') or 0),
        'size_text': fileops._ftxt(meta.get('size') or 0),
        'mtime': meta.get('mtime') or 0,
        'updated': _updated(meta.get('mtime')),
        'status': info.get('status') or 'pending',
        'progress': info.get('progress', 0),
        'status_note': info.get('status_note', ''),
        'kpage': info.get('kpage'),
        'domain': info.get('domain', ''),
        'ingested': bool(info),
    }


def _collect() -> list[dict]:
    """读快照 + 状态映射 + 磁盘上非文档类型，合成完整文章清单。"""
    docindex.ensure_snapshot()
    smap = docindex.status_map()
    snap = docindex._snap
    rows: list[dict] = []
    seen: set[str] = set()
    for path, meta in (snap.get('files') or {}).items():
        info = smap.get(path) or {}
        rows.append(_row(path, {'name': os.path.basename(path), **meta}, info))
        seen.add(path)
    base_root = config.KB_WORKDOCS_DIR
    for folder, node in (snap.get('dirs') or {}).items():
        known = set(node.get('files') or ())
        base = os.path.join(base_root, folder) if folder else base_root
        try:
            extras = fileops._disk_only(folder, base, known)
        except Exception:  # noqa: BLE001 - 单个目录读不了不能拖垮整张清单
            extras = []
        for extra in extras:
            path = extra.get('path') or ''
            if not path or path in seen:
                continue
            ext = str(extra.get('ext') or '').lstrip('.')
            rows.append({
                'name': extra.get('name') or os.path.basename(path),
                'path': path,
                'ext': ext,
                'type': fileops._type_label('.' + ext) if ext else '',
                'size': int(extra.get('size') or 0),
                'size_text': extra.get('size_text') or fileops._ftxt(extra.get('size') or 0),
                'mtime': extra.get('mtime') or 0,
                'updated': _updated(extra.get('mtime')),
                'status': 'archived',
                'progress': 0,
                'status_note': extra.get('status_note') or '已归档 · 不入库（非文档类型）',
                'kpage': None,
                'domain': '',
                'ingested': False,
            })
            seen.add(path)
    return rows


def _rows() -> list[dict]:
    docindex.ensure_snapshot()
    docindex.status_map()
    # 写操作会让 docindex 快照/状态失效并重建；key 变化时清单自动重读，
    # 不需要每个写接口都记得调用本模块的 invalidate。
    key = (docindex._snap.get('ts'), docindex._smap.get('ts'))
    if _CACHE['key'] == key and _CACHE['rows']:
        return _CACHE['rows']
    rows = _collect()
    _CACHE.update({'key': key, 'rows': rows})
    return rows


def _sort_key(row: dict, sort: str):
    if sort == 'size':
        return (-int(row.get('size') or 0), str(row.get('path') or '').lower())
    if sort == 'status':
        return (str(row.get('status') or ''), str(row.get('name') or '').lower())
    if sort == 'name':
        return (str(row.get('name') or '').lower(), str(row.get('path') or '').lower())
    # 默认按时间倒序：刚上传/刚改名的文章排在最前面
    return (-float(row.get('mtime') or 0), str(row.get('path') or '').lower())


def list_files(dir_path: str = '', q: str = '', status: str = '',
               sort: str = 'time', limit: int = 200, offset: int = 0) -> dict:
    """分页列出全部文章；dir_path 为空表示整个文档库。

    返回 ``counts`` 是目录筛选后、关键字/状态筛选前的状态计数，供页面的
    状态筛选条使用；``all_total`` 是文档库总篇数，``total`` 是本次筛选结果数。
    """
    folder = fileops.norm(dir_path or '')
    rows = list(_rows())
    all_total = len(rows)
    if folder:
        prefix = folder + '/'
        rows = [r for r in rows if str(r.get('path') or '') == folder
                or str(r.get('path') or '').startswith(prefix)]
    counts = {'completed': 0, 'processing': 0, 'pending': 0, 'failed': 0, 'archived': 0}
    for row in rows:
        state = str(row.get('status') or 'pending')
        if state not in counts:
            state = 'pending'
        counts[state] += 1
    needle = str(q or '').strip().lower()
    if needle:
        rows = [r for r in rows if needle in str(r.get('path') or '').lower()
                or needle in str(r.get('name') or '').lower()]
    state_filter = str(status or '').strip()
    if state_filter:
        if state_filter not in counts:
            raise ValueError('不支持的文章状态筛选：%s' % state_filter)
        rows = [r for r in rows if str(r.get('status') or 'pending') == state_filter]
    sort_key = str(sort or 'time').strip()
    if sort_key not in ('time', 'name', 'size', 'status'):
        raise ValueError('不支持的排序方式：%s' % sort_key)
    rows.sort(key=lambda r: _sort_key(r, sort_key))
    total = len(rows)
    try:
        lim = max(1, min(int(limit or 200), 500))
    except (TypeError, ValueError):
        lim = 200
    try:
        off = max(0, int(offset or 0))
    except (TypeError, ValueError):
        off = 0
    page = rows[off:off + lim]
    return {
        'ok': True,
        'files': page,
        'dir': folder,
        'sort': sort_key,
        'total': total,
        'all_total': all_total,
        'offset': off,
        'limit': lim,
        'has_more': off + lim < total,
        'counts': counts,
    }


def remove_empty_dir(rel: str) -> dict:
    """删除一个空目录（连同其中空的子目录）；有文件时拒绝，避免连带删文章。"""
    rel = fileops.norm(rel or '')
    if not rel:
        raise ValueError('不能删除文档库根目录')
    base = os.path.realpath(config.KB_WORKDOCS_DIR)
    target = os.path.realpath(os.path.join(base, *rel.split('/')))
    if target == base or not target.startswith(base + os.sep):
        raise ValueError('目录越界')
    if not os.path.isdir(target):
        raise ValueError('目录不存在')
    files = 0
    for _dp, _dns, fns in os.walk(target):
        files += len(fns)
    if files:
        raise ValueError('这个目录里还有 %d 个文件，请先在「文章管理」里删除或移走' % files)
    try:
        # 只空目录才走到这里；用 os.rmdir 从里向外删，不用 rmtree。
        # 如果检查通过后又有文件落进来，rmdir 会失败，不会连带删掉文章。
        for dp, _dns, _fns in os.walk(target, topdown=False):
            os.rmdir(dp)
    except OSError as exc:
        raise ValueError('删除目录失败：%s' % str(exc)[:80]) from exc
    fileops.invalidate()
    return {'path': rel}
