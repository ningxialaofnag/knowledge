#!/usr/bin/env python3
"""extlib.archive — 外部采集「原样归档 + 增量比对」（2026-12-13 用户要求）。

用户原话：
> 所有这些东西下载同步回来以后，要进行比较和更新，各是各自的文件夹，
> 不要重复，要保持是最新，你要下载没有的；老是重复下载就没意思了。

落盘布局（一个源一个文件夹，路径可直接在 NAS 文件管理器里打开）::

    data/extlib/files/<库>/<源>/
        <标题>__<sha8>.html|pdf|md   原样保存的抓取结果（每个版本一个文件）
        <标题>__<sha8>.txt           抽出来的纯文本（下次读它，不必重新解析 PDF）
        _old/…                       被新版替换下来的旧版（默认留 1 版可追溯）
        manifest.json                URL → 文件/哈希/ETag/时间/状态 的台账
    data/extlib/files/<库>/_index.json   库内内容索引：sha256 → 落盘位置（跨源去重）

靠它做三件事：
1. **不重复下载**：同 URL 记着 ETag / Last-Modified / 抓取时间。没到复查期
   （库设置里的「复查间隔」，默认 7 天）直接读归档，一个请求都不发；到复查期
   发条件请求（If-None-Match / If-Modified-Since），服务器回 304 就一个字节都不下。
2. **不重复占盘**：同一库内 sha256 相同的内容只落一份真实文件，第二个源
   用硬链接指过去（各自的文件夹里都看得见，磁盘上只有一份）。
3. **保持最新**：内容变了就写新版，旧版挪进 `_old/`，manifest 记 prev 链；
   `prune()` 清掉台账里已经没有引用的孤儿文件。

边界：本模块只管「原件 + 台账」，不写 LanceDB、不切块、不编码。入库仍走
extlib.store；两边用 source_url 对齐。
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import sys
import threading
from datetime import datetime, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import rag_utils as ru
import extlib.config as cfg

KEEP_PREV = 1                 # 每个 URL 除最新版外，再留 1 个旧版
DEFAULT_RECHECK_DAYS = 7      # 已采过的条目多久回头看一次（0 = 每次都看）
MAX_NAME = 56                 # 文件名里标题的最大长度（CJK 占 3 字节，别太长）
EXTS = ('html', 'htm', 'pdf', 'md', 'txt', 'xml', 'json')

_RE_BAD = re.compile(r'[\x00-\x1f\\/:*?"<>|]+')


# --------------------------------------------------------------------------
# 路径
# --------------------------------------------------------------------------
def files_root() -> str:
    """归档根目录。调用时读 cfg.EXT_DIR——测试换目录即自动隔离。"""
    return os.path.join(cfg.EXT_DIR, 'files')


def _safe(name: str, fallback: str = 'x') -> str:
    """把标题/源 key 变成安全的单层目录名（保留中文，去掉路径分隔符与控制符）。"""
    s = _RE_BAD.sub('-', str(name or '')).strip().strip('.')
    s = re.sub(r'\s+', ' ', s)
    return (s[:MAX_NAME].strip() or fallback)


def cat_dir(cat: str) -> str:
    return os.path.join(files_root(), _safe(cat, 'cat'))


def source_dir(cat: str, source: str) -> str:
    return os.path.join(cat_dir(cat), _safe(source, 'source'))


def _manifest_path(cat: str, source: str) -> str:
    return os.path.join(source_dir(cat, source), 'manifest.json')


def _index_path(cat: str) -> str:
    return os.path.join(cat_dir(cat), '_index.json')


def _now() -> str:
    return datetime.now().isoformat(timespec='seconds')


def _sha(data: bytes) -> str:
    return hashlib.sha256(data or b'').hexdigest()


def sha_of_text(text: str) -> str:
    return _sha((text or '').encode('utf-8', 'replace'))


def _norm_ext(ext: str, url: str = '') -> str:
    e = str(ext or '').lower().lstrip('.').split(';')[0].strip()
    if e in ('text/html', 'html'):
        return 'html'
    if e == 'application/pdf':
        return 'pdf'
    if e in ('htm',):
        return 'html'
    if e in EXTS:
        return e
    low = str(url or '').lower().split('?')[0]
    for cand in ('pdf', 'md', 'html'):
        if low.endswith('.' + cand):
            return cand
    return 'html'


# --------------------------------------------------------------------------
# 台账读写
# --------------------------------------------------------------------------
def _lock(cat: str) -> "ru.FileLock":
    d = cat_dir(cat)
    os.makedirs(d, exist_ok=True)
    return ru.FileLock(os.path.join(d, '.archive.lock'), timeout=120)


def _load_manifest(cat: str, source: str) -> dict:
    raw = ru.read_json(_manifest_path(cat, source), default=None)
    if not isinstance(raw, dict):
        raw = {}
    items = raw.get('items')
    if not isinstance(items, dict):
        items = {}
    raw['items'] = items
    raw.setdefault('version', 1)
    raw.setdefault('cat', cat)
    raw.setdefault('source', source)
    return raw


def _save_manifest(cat: str, source: str, man: dict) -> None:
    man['updated_at'] = _now()
    d = source_dir(cat, source)
    os.makedirs(d, exist_ok=True)
    ru.write_json(_manifest_path(cat, source), man)


def _load_index(cat: str) -> dict:
    raw = ru.read_json(_index_path(cat), default=None)
    return raw if isinstance(raw, dict) else {}


def _save_index(cat: str, idx: dict) -> None:
    os.makedirs(cat_dir(cat), exist_ok=True)
    ru.write_json(_index_path(cat), idx)


# --------------------------------------------------------------------------
# 查台账
# --------------------------------------------------------------------------
def lookup(cat: str, source: str, url: str) -> dict:
    """按 URL 取归档记录；没有返回 {}（调用方据此判断「这篇没下过」）。"""
    url = str(url or '').strip()
    if not url:
        return {}
    ent = (_load_manifest(cat, source).get('items') or {}).get(url)
    return dict(ent) if isinstance(ent, dict) else {}


def is_fresh(entry: dict, recheck_days: int = DEFAULT_RECHECK_DAYS) -> bool:
    """还在复查期内吗？True = 直接读归档，不发请求。

    recheck_days<=0 视为「每次都要回头看」，永远返回 False。
    """
    try:
        days = float(recheck_days)
    except (TypeError, ValueError):
        days = DEFAULT_RECHECK_DAYS
    if days <= 0:
        return False
    stamp = str(entry.get('checked_at') or entry.get('fetched_at') or '')
    if not stamp:
        return False
    try:
        when = datetime.fromisoformat(stamp)
    except ValueError:
        return False
    return datetime.now() - when < timedelta(days=days)


def validators(entry: dict) -> dict:
    """条件请求头：有 ETag 用 If-None-Match，有 Last-Modified 用 If-Modified-Since。"""
    h: dict[str, str] = {}
    if not isinstance(entry, dict):
        return h
    et = str(entry.get('etag') or '').strip()
    lm = str(entry.get('last_modified') or '').strip()
    if et:
        h['If-None-Match'] = et
    if lm:
        h['If-Modified-Since'] = lm
    return h


def touch(cat: str, source: str, url: str, *, etag: str = '',
          last_modified: str = '') -> dict:
    """服务器回 304：只更新时间戳/校验值，不算新版本、不写文件。"""
    url = str(url or '').strip()
    if not url:
        return {}
    with _lock(cat):
        man = _load_manifest(cat, source)
        ent = (man.get('items') or {}).get(url)
        if not isinstance(ent, dict):
            return {}
        ent['checked_at'] = _now()
        if etag:
            ent['etag'] = etag
        if last_modified:
            ent['last_modified'] = last_modified
        man['items'][url] = ent
        _save_manifest(cat, source, man)
        return dict(ent)


def _rename_to_title(entry: dict, title: str) -> dict:
    """抓的时候还不知道标题（文件名先用 URL），入库后知道了就改成「标题__sha8」。

    只改文件名、不动内容；改完同步 manifest 与 _index，硬链接关系保持不变。
    """
    title = str(title or '').strip()
    if not title or entry.get('title') == title:
        return entry
    for key in ('file', 'txt'):
        src = str(entry.get(key) or '')
        if not src or not os.path.exists(src):
            continue
        ext = 'txt' if key == 'txt' else str(entry.get('ext') or 'html')
        dst = os.path.join(os.path.dirname(src),
                           _file_name(title, str(entry.get('sha256') or ''), ext))
        if os.path.abspath(dst) == os.path.abspath(src):
            continue
        try:
            if not os.path.exists(dst):
                os.replace(src, dst)
                entry[key] = dst
        except OSError as e:
            ru.log.warning('extlib 归档改文件名失败 %s: %s', src, e)
    entry['title'] = title
    return entry


def bind_doc(cat: str, source: str, url: str, doc_id: str, title: str = '') -> None:
    """入库成功后把 doc_id（顺带标题）记回归档台账。

    doc_id 让「文件列表 → 库内条目」互通；标题用来把 URL 式文件名改成可读的
    「法规名__sha8.html」，用户在文件管理器里翻得下去。
    """
    doc_id = str(doc_id or '').strip()
    url = str(url or '').strip()
    if not url:
        return
    try:
        with _lock(cat):
            man = _load_manifest(cat, source)
            ent = (man.get('items') or {}).get(url)
            if not isinstance(ent, dict):
                return
            if doc_id:
                ent['doc_id'] = doc_id
            if title and not ent.get('title'):
                old_path = str(ent.get('file') or '')
                ent = _rename_to_title(ent, title)
                new_path = str(ent.get('file') or '')
                if old_path and new_path and old_path != new_path:
                    idx = _load_index(cat)
                    sha = str(ent.get('sha256') or '')
                    if idx.get(sha, {}).get('path') == old_path:
                        idx[sha]['path'] = new_path
                        _save_index(cat, idx)
            man['items'][url] = ent
            _save_manifest(cat, source, man)
    except Exception as e:                      # 台账只是附加信息，失败不能挡入库
        ru.log.warning('extlib 归档台账回填失败 %s: %s', url[:100], e)


# --------------------------------------------------------------------------
# 写归档
# --------------------------------------------------------------------------
def _file_name(title: str, sha: str, ext: str) -> str:
    base = _safe(title, 'doc') or 'doc'
    return '%s__%s.%s' % (base, sha[:8], ext)


def _write_bytes(path: str, raw: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(raw)
    os.replace(tmp, path)


def _link_or_copy(src: str, dst: str) -> None:
    """同内容已在库里：优先硬链接（各自文件夹可见、磁盘只一份），失败再复制。"""
    try:
        os.link(src, dst)
    except OSError:
        try:
            shutil.copyfile(src, dst)
        except OSError as e:
            ru.log.warning('extlib 归档复用失败 %s: %s', dst, e)


def _move_old(cat: str, source: str, file_path: str) -> str:
    """把被替换下来的旧版挪进 _old/；返回新路径（失败返回原路径）。"""
    try:
        if not file_path or not os.path.exists(file_path):
            return ''
        old_dir = os.path.join(source_dir(cat, source), '_old')
        os.makedirs(old_dir, exist_ok=True)
        dst = os.path.join(old_dir, os.path.basename(file_path))
        if os.path.abspath(dst) != os.path.abspath(file_path):
            os.replace(file_path, dst)
        return dst
    except OSError as e:
        ru.log.warning('extlib 归档旧版失败 %s: %s', file_path, e)
        return ''


def _drop(path: str) -> None:
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError as e:
        ru.log.warning('extlib 删除归档文件失败 %s: %s', path, e)


def record(cat: str, source: str, url: str, *, raw: bytes = b'', text: str = '',
           title: str = '', ext: str = 'html', etag: str = '',
           last_modified: str = '', doc_id: str = '') -> dict:
    """把一次抓取结果记进归档。

    返回 {'ok','action','entry','error'}，action ∈ added/updated/unchanged。
    - added：这个 URL 第一次成功抓到；
    - updated：URL 还是那个，但内容（sha256）变了 → 新版本落盘，旧版进 _old/；
    - unchanged：内容一模一样 → 不写新文件，只刷新时间戳。
    """
    url = str(url or '').strip()
    if not url:
        return {'ok': False, 'action': 'skipped', 'entry': {}, 'error': '空地址'}
    if not raw and not text:
        return {'ok': False, 'action': 'skipped', 'entry': {}, 'error': '没有正文可归档'}

    ext = _norm_ext(ext, url)
    h = _sha(raw) if raw else sha_of_text(text)
    now = _now()

    with _lock(cat):
        man = _load_manifest(cat, source)
        items = man['items']
        entry = dict(items.get(url) or {})

        if entry and entry.get('sha256') == h:
            entry['checked_at'] = now
            entry['title'] = title or entry.get('title') or ''
            if etag:
                entry['etag'] = etag
            if last_modified:
                entry['last_modified'] = last_modified
            if doc_id:
                entry['doc_id'] = doc_id
            items[url] = entry
            _save_manifest(cat, source, man)
            return {'ok': True, 'action': 'unchanged', 'entry': entry, 'error': ''}

        d = source_dir(cat, source)
        os.makedirs(d, exist_ok=True)
        name = _file_name(title or entry.get('title') or url, h, ext)
        file_path = os.path.join(d, name)
        reused = ''

        # 同库同内容只落一份实体：索引里有这个 sha 就硬链接过去
        idx = _load_index(cat)
        hit = idx.get(h) or {}
        hit_path = str(hit.get('path') or '')
        if not os.path.exists(file_path):
            if hit_path and os.path.exists(hit_path) and os.path.abspath(hit_path) != os.path.abspath(file_path):
                _link_or_copy(hit_path, file_path)
                reused = hit_path
            elif raw:
                _write_bytes(file_path, raw)
            else:
                _write_bytes(file_path, (text or '').encode('utf-8', 'replace'))
        # 纯文本旁挂一份：下次读归档不必重新解析 PDF/HTML
        txt_path = ''
        if text:
            txt_path = os.path.join(d, os.path.splitext(name)[0] + '.txt')
            if not os.path.exists(txt_path):
                _write_bytes(txt_path, text.encode('utf-8', 'replace'))
        if not hit_path:
            idx[h] = {'path': file_path, 'source': source, 'at': now}
            _save_index(cat, idx)

        # 版本链：旧版挪进 _old/，只留 KEEP_PREV 个
        prev = list(entry.get('prev') or []) if entry else []
        action = 'updated' if entry else 'added'
        if entry.get('file'):
            moved = _move_old(cat, source, str(entry.get('file') or ''))
            prev.insert(0, {'file': moved, 'sha256': entry.get('sha256') or '',
                            'fetched_at': entry.get('fetched_at') or '',
                            'title': entry.get('title') or ''})
            old_txt = entry.get('txt') or ''
            if old_txt:
                new_txt = _move_old(cat, source, old_txt)
                if prev:
                    prev[0]['txt'] = new_txt
        while len(prev) > KEEP_PREV:
            gone = prev.pop()
            _drop(str(gone.get('file') or ''))
            _drop(str(gone.get('txt') or ''))

        new_entry = {
            'url': url,
            'file': file_path,
            'txt': txt_path or (entry.get('txt') if entry.get('sha256') == h else ''),
            'sha256': h,
            'size': os.path.getsize(file_path) if os.path.exists(file_path) else len(raw or b''),
            'ext': ext,
            'title': title or entry.get('title') or '',
            'etag': etag or '',
            'last_modified': last_modified or '',
            'fetched_at': now,
            'checked_at': now,
            'doc_id': doc_id or entry.get('doc_id') or '',
            'status': 'current',
            'reused_from': reused,
            'prev': prev,
        }
        items[url] = new_entry
        _save_manifest(cat, source, man)
        return {'ok': True, 'action': action, 'entry': new_entry, 'error': ''}


# --------------------------------------------------------------------------
# 读归档
# --------------------------------------------------------------------------
def text_of(entry: dict) -> str:
    """读回归档纯文本；txt 旁挂文件丢了就现场从原件抽一次并补写。"""
    if not isinstance(entry, dict):
        return ''
    txt = str(entry.get('txt') or '')
    if txt and os.path.exists(txt):
        try:
            with open(txt, 'r', encoding='utf-8', errors='replace') as f:
                return f.read()
        except OSError:
            pass
    src = str(entry.get('file') or '')
    if not src or not os.path.exists(src):
        return ''
    ext = str(entry.get('ext') or 'html')
    try:
        import extlib.fetcher as fetcher
        if ext == 'pdf':
            text = fetcher.pdf_to_text(src)
        elif ext in ('html', 'htm'):
            with open(src, 'rb') as f:
                text = fetcher.html_to_text(f.read().decode('utf-8', 'replace'))
        else:
            with open(src, 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()
    except Exception as e:
        ru.log.warning('extlib 读归档失败 %s: %s', src, e)
        return ''
    text = (text or '').strip()
    if text and not (txt and os.path.exists(txt)):
        try:
            _write_bytes(os.path.splitext(src)[0] + '.txt', text.encode('utf-8', 'replace'))
        except Exception:
            pass
    return text


def retitle(cat: str | None = None) -> dict:
    """同一篇被两个源采到时，用已知标题把另一个源里 URL 式文件名改成可读名。

    场景：自定义栏目和部委栏目会抓到同一批文件，先采到的那个源可能还没标题，
    文件名只能是 URL。等任何一个源知道标题后，这里把其余源补齐（不下载）。
    """
    cats = [cat] if cat else list(cfg.CATEGORIES)
    fixed = 0
    for c in cats:
        if c not in cfg.CATEGORIES:
            continue
        cdir = cat_dir(c)
        try:
            names = os.listdir(cdir) if os.path.isdir(cdir) else []
        except OSError:
            continue
        titles: dict[str, str] = {}
        todo: list[tuple[str, str]] = []
        for name in names:
            if name.startswith('_') or not os.path.isdir(os.path.join(cdir, name)):
                continue
            man = _load_manifest(c, name)
            for url, ent in (man.get('items') or {}).items():
                if not isinstance(ent, dict):
                    continue
                t = str(ent.get('title') or '').strip()
                if t:
                    if len(t) > len(titles.get(url, '')):
                        titles[url] = t
                else:
                    todo.append((name, url))
        for source, url in todo:
            t = titles.get(url)
            if not t:
                continue
            before = lookup(c, source, url)
            bind_doc(c, source, url, '', t)
            after = lookup(c, source, url)
            if after.get('file') != before.get('file'):
                fixed += 1
    return {'ok': True, 'fixed': fixed}


# --------------------------------------------------------------------------
# 统计 / 清理
# --------------------------------------------------------------------------
def stats(cat: str | None = None) -> dict:
    """每个源一个文件夹：文件数、体积、去重省下的空间、最近抓取时间。"""
    cats = [cat] if cat else list(cfg.CATEGORIES)
    out: dict[str, list[dict]] = {}
    for c in cats:
        if c not in cfg.CATEGORIES:
            continue
        rows = []
        idx = _load_index(c)
        cdir = cat_dir(c)
        try:
            names = sorted(os.listdir(cdir)) if os.path.isdir(cdir) else []
        except OSError:
            names = []
        for name in names:
            sdir = os.path.join(cdir, name)
            if name.startswith('_') or not os.path.isdir(sdir):
                continue
            man = _load_manifest(c, name)
            items = man.get('items') or {}
            latest = ''
            size = 0
            saved = 0
            for ent in items.values():
                if not isinstance(ent, dict):
                    continue
                latest = max(latest, str(ent.get('fetched_at') or ''))
                size += int(ent.get('size') or 0)
                if ent.get('reused_from'):
                    saved += int(ent.get('size') or 0)
            old_files = 0
            old_dir = os.path.join(sdir, '_old')
            if os.path.isdir(old_dir):
                try:
                    old_files = len(os.listdir(old_dir))
                except OSError:
                    old_files = 0
            rows.append({
                'source': name,
                'path': sdir,
                'docs': len([1 for e in items.values() if isinstance(e, dict)]),
                'versions': sum(len(e.get('prev') or []) for e in items.values()
                                if isinstance(e, dict)),
                'old_files': old_files,
                'bytes': size,
                'saved_bytes': saved,
                'latest': latest,
            })
        out[c] = rows
    total = sum(r['bytes'] for rows in out.values() for r in rows)
    return {'cats': out, 'files_root': files_root(), 'bytes': total,
            'index': {c: len(_load_index(c)) for c in out}}


def prune(cat: str | None = None) -> dict:
    """删掉台账里已经没有引用的孤儿文件（换源、改条件后残留的旧文件）。"""
    cats = [cat] if cat else list(cfg.CATEGORIES)
    dropped = 0
    for c in cats:
        if c not in cfg.CATEGORIES:
            continue
        cdir = cat_dir(c)
        try:
            names = os.listdir(cdir) if os.path.isdir(cdir) else []
        except OSError:
            continue
        for name in names:
            sdir = os.path.join(cdir, name)
            if name.startswith('_') or not os.path.isdir(sdir):
                continue
            man = _load_manifest(c, name)
            alive = set()
            for ent in (man.get('items') or {}).values():
                if not isinstance(ent, dict):
                    continue
                for key in ('file', 'txt'):
                    if ent.get(key):
                        alive.add(os.path.abspath(str(ent[key])))
                for old in (ent.get('prev') or []):
                    if isinstance(old, dict):
                        for key in ('file', 'txt'):
                            if old.get(key):
                                alive.add(os.path.abspath(str(old[key])))
            for folder in (sdir, os.path.join(sdir, '_old')):
                if not os.path.isdir(folder):
                    continue
                try:
                    files = os.listdir(folder)
                except OSError:
                    continue
                for fn in files:
                    p = os.path.abspath(os.path.join(folder, fn))
                    if fn.startswith('.') or fn == 'manifest.json' or p in alive:
                        continue
                    if os.path.isfile(p):
                        _drop(p)
                        dropped += 1
    return {'ok': True, 'dropped': dropped}


# --------------------------------------------------------------------------
# 当前采集上下文（线程内生效，供 fetcher 读归档，不用改一堆函数签名）
# --------------------------------------------------------------------------
class Scope:
    __slots__ = ('cat', 'source', 'recheck_days')

    def __init__(self, cat: str, source: str, recheck_days: int = DEFAULT_RECHECK_DAYS):
        self.cat = str(cat or '')
        self.source = str(source or '')
        self.recheck_days = recheck_days

    def as_dict(self) -> dict:
        return {'cat': self.cat, 'source': self.source,
                'recheck_days': self.recheck_days}


_LOCAL = threading.local()


@contextlib.contextmanager
def scope(cat: str, source: str, recheck_days: int = DEFAULT_RECHECK_DAYS):
    """在 with 块内，fetcher.fetch_document 会自动查/写这个源的归档。"""
    old = getattr(_LOCAL, 'scope', None)
    _LOCAL.scope = Scope(cat, source, recheck_days)
    try:
        yield _LOCAL.scope
    finally:
        _LOCAL.scope = old


def active():
    """当前线程的采集上下文；不在采集里返回 None。"""
    return getattr(_LOCAL, 'scope', None)


def reset() -> None:
    """清掉当前上下文（测试/异常兜底用）。"""
    _LOCAL.scope = None
