# 由 scripts/extract_kb_core.py 从 rag-stack/unlisted.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""unlisted.py — 「下架名单」：用户从知识库里删掉的来源，入库流水线必须跳过。

为什么需要它（2026-12-06）：
    文档管理里「删除」如果只删向量块和知识页，下一轮分片入库（bulk_ingest 每 15
    分钟扫 sources/workdocs，判据就是「这个来源在不在库里」）会立刻把它重新灌回来
    ——用户看到的是「删了又回来」。所以下架必须落一条持久记录，扫描阶段就跳过。

口径：
    source 一律是相对 sources/workdocs 的 POSIX 路径（与 wiki_engine 的 source 一致）。
    inbox 进来的文件会先移动到 workdocs 再入库，所以同一套相对路径也能覆盖。

恢复：
    从名单里移除即可，下一轮入库会自动重新收录（不需要手动触发）。
"""
from __future__ import annotations

import os
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from kb_core import config  # noqa: E402
from kb_core import rag_utils as ru  # noqa: E402
from kb_core.knowledge import docroots  # noqa: E402

UNLISTED_FILE = os.path.join(config.KB_DATA_ROOT, 'unlisted.json')

_cache = {'ts': 0.0, 'data': None, 'mtime': 0.0}
TTL = 5.0


def _norm(path) -> str:
    """统一成 POSIX 相对路径（去掉 ./ 和反斜杠）。"""
    s = str(path or '').strip().replace('\\', '/')
    while s.startswith('./'):
        s = s[2:]
    return s.strip('/')


def load(force: bool = False) -> dict:
    """返回 {source: {'at': 时间, 'by': 操作者, 'size': 字节}}。"""
    now = time.time()
    try:
        mtime = os.path.getmtime(UNLISTED_FILE)
    except OSError:
        mtime = 0.0
    with_cache = _cache['data'] is not None
    if not force and with_cache and _cache['mtime'] == mtime and now - _cache['ts'] < TTL:
        return _cache['data']
    raw = ru.read_json(UNLISTED_FILE, {}) or {}
    if isinstance(raw, dict):
        items = raw.get('sources')
        data = items if isinstance(items, dict) else {}
    else:
        data = {}
    _cache.update({'ts': now, 'data': data, 'mtime': mtime})
    return data


def is_unlisted(source) -> bool:
    s = _norm(source)
    return bool(s) and s in load()


def add(sources, by: str = 'web') -> dict:
    data = dict(load(force=True))
    added = []
    for s in sources or []:
        key = _norm(s)
        if not key or key in data:
            continue
        abs_path = docroots.abs_of(key)
        size = None
        try:
            size = os.path.getsize(abs_path)
        except OSError:
            size = None
        data[key] = {'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'by': by, 'size': size}
        added.append(key)
    if added:
        _write(data)
    return {'added': added, 'total': len(data)}


def remove(sources) -> dict:
    data = dict(load(force=True))
    removed = []
    for s in sources or []:
        key = _norm(s)
        if key in data:
            data.pop(key, None)
            removed.append(key)
    if removed:
        _write(data)
    return {'removed': removed, 'total': len(data)}


def _write(data: dict) -> None:
    payload = {'updated': time.strftime('%Y-%m-%d %H:%M:%S'),
               'sources': dict(sorted(data.items()))}
    ru.write_json(UNLISTED_FILE, payload)
    try:
        _cache.update({'ts': 0.0, 'mtime': 0.0})
    except Exception:
        pass


def listing() -> list:
    d = load(force=True)
    rows = []
    for src, meta in sorted(d.items(), key=lambda kv: str((kv[1] or {}).get('at') or ''), reverse=True):
        meta = meta if isinstance(meta, dict) else {}
        rows.append({
            'source': src,
            'name': os.path.basename(src),
            'at': meta.get('at') or '',
            'size': meta.get('size'),
            'file_exists': os.path.isfile(docroots.abs_of(src)),
        })
    return rows


if __name__ == '__main__':
    import json
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'list'
    if cmd == 'list':
        print(json.dumps(listing(), ensure_ascii=False, indent=1))
    elif cmd == 'add':
        print(json.dumps(add(sys.argv[2:], by='cli'), ensure_ascii=False))
    elif cmd == 'remove':
        print(json.dumps(remove(sys.argv[2:]), ensure_ascii=False))
    else:
        print('用法: unlisted.py [list|add|remove] [source...]')
        sys.exit(2)
