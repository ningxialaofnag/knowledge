#!/usr/bin/env python3
"""NAS 目录同步：把「NAS 上的指定目录」增量同步进知识库（可同时挂多个）。

用户 2026-12-13：
  「文件上传这个地方，应该怎么设置可以上传目录？或者是指定目录，或者是可以同时
    指多个目录上传……这个指定目录主要是指定 NAS 里面的目录，而不是指定电脑里边的目录，
    电脑里面的叫文件夹上传。」

所以这里只管「NAS 目录 → 知识库」；「电脑里的文件夹」走浏览器上传（/api/fs/upload），
两件事分开，界面上也分开写清楚。

设计要点
--------
- 一条目录 = 一条同步源：名字（默认取目录名）、递归与否、检查频率、开关，各自独立。
- 增量：每个源一份清单（data/dirsync/manifests/<id>.json）记 相对路径 → 大小/改时/哈希。
  先比 大小+改时，变了才算 md5；内容没变只刷新时间戳，不再复制。
  源里删掉的文件只记账（removed），**不**自动从知识库删——下架与否由用户决定。
- 落地：新文件复制到 收件箱/<名字>/<相对路径>，交给既有入库流水线搬进文档库并解析
  （去重、下架名单、配额、内存闸门全部沿用原来的，不另造一套入库）。
- 并发：同一时刻只允许一个进程扫（flock），cron 与网页点了「立即同步」不会互相踩。
- 安全：只允许浏览/挂载允许根目录（默认 /vol2，可用 RAG_DIRSYNC_ROOTS 覆盖），
  且不允许把知识库自己的目录当同步源（否则收件箱搬进搬出自己）。

CLI（cron 用；页面调的是 app.py 里的 /api/dirsync/*）
    python dirsync.py --if-due     到点的源才扫（按各自的检查频率），扫完把收件箱入库
    python dirsync.py --scan-all   立即扫全部启用的源
    python dirsync.py --list       打印配置与最近结果（JSON）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import rag_utils as ru

BASE = os.path.dirname(os.path.abspath(__file__))
DS_DIR = os.path.join(config.DATA_DIR, 'dirsync')
STATE = os.path.join(DS_DIR, 'state.json')
MAN_DIR = os.path.join(DS_DIR, 'manifests')
LOCKF = os.path.join(config.LOG_DIR, '.dirsync.lock')

# 「NAS 上的目录」默认只认数据盘；别的盘/目录用环境变量加白
DEFAULT_ROOTS = (os.environ.get('RAG_DIRSYNC_ROOTS') or '/vol2').split(':')
ROOTS = [os.path.realpath(p) for p in DEFAULT_ROOTS if p.strip()]

# 这些目录不往里走：系统回收站/缩略图/版本库/依赖包
SKIP_DIRS = {'@eaDir', '#recycle', '$RECYCLE.BIN', 'System Volume Information',
             '.Trash-1000', '.git', '.svn', '__pycache__', 'node_modules',
             'venv', '.venv', '.stfolder', '.stversions'}

# 只同步「能解析入库」的文档类型；图片/压缩包/音视频留在原处，不当资料收
DOC_EXTS = ('.docx', '.doc', '.pdf', '.pptx', '.xlsx', '.wps',
            '.md', '.markdown', '.txt', '.csv', '.html', '.htm')

MAX_FILE_MB = int(os.environ.get('RAG_DIRSYNC_MAX_MB', str(getattr(config, 'MAX_FILE_MB', 1024))))
DEFAULT_LIMIT = int(os.environ.get('RAG_DIRSYNC_LIMIT', '60'))

_state_lock = threading.Lock()
_run_lock = threading.Lock()
_run_state = {'running': False, 'started_at': None, 'finished_at': None,
              'current': '', 'result': None, 'error': None}


# ── 小工具 ────────────────────────────────────────────────────────────
def _now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def _sha(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _under(path, root):
    try:
        return os.path.commonpath([os.path.realpath(path), os.path.realpath(root)]) == os.path.realpath(root)
    except ValueError:
        return False


def _ensure_dir(p):
    os.makedirs(p, exist_ok=True)
    return p


def in_allowed_root(path):
    real = os.path.realpath(path)
    return any(_under(real, r) for r in ROOTS)


def is_inside_kb(path):
    """知识库自己的目录（收件箱/文档库/数据）不能当同步源，会自己搬自己。"""
    return _under(path, BASE)


# ── 状态读写 ──────────────────────────────────────────────────────────
def load_state():
    try:
        with open(STATE, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    srcs = d.get('sources')
    d['sources'] = [s for s in srcs if isinstance(s, dict) and s.get('path')] if isinstance(srcs, list) else []
    return d


def save_state(d):
    _ensure_dir(DS_DIR)
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE)


def _manifest_path(sid):
    return os.path.join(MAN_DIR, sid + '.json')


def load_manifest(sid):
    try:
        with open(_manifest_path(sid), encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_manifest(sid, d):
    _ensure_dir(MAN_DIR)
    p = _manifest_path(sid)
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


def _drop_manifest(sid):
    try:
        os.unlink(_manifest_path(sid))
    except OSError:
        pass


# ── 目录浏览（给页面选 NAS 目录用）─────────────────────────────────────
def browse(path=''):
    """列一层目录。path 为空 → 返回允许的根目录；否则列出它的子目录。

    只列目录不列文件：这一步是「选同步哪个目录」，文件由扫描去数。
    每个子目录带一个「直接包含多少个文档」的计数，避免用户点进空壳再退出来。
    """
    if not path or not str(path).strip():
        return {'path': '', 'parent': '', 'roots': ROOTS, 'dirs': []}
    real = os.path.realpath(str(path))
    if not in_allowed_root(real):
        raise ValueError('只能浏览 %s 下的目录' % '、'.join(ROOTS))
    if not os.path.isdir(real):
        raise ValueError('目录不存在：%s' % real)
    dirs = []
    try:
        entries = sorted(os.scandir(real), key=lambda e: e.name)
    except OSError as e:
        raise ValueError('读不了这个目录：%s' % e) from e
    for e in entries:
        try:
            if not e.is_dir(follow_symlinks=False) or e.name.startswith('.') or e.name in SKIP_DIRS:
                continue
            n = 0
            try:
                with os.scandir(e.path) as it:
                    for x in it:
                        if x.is_file(follow_symlinks=False) and x.name.lower().endswith(DOC_EXTS):
                            n += 1
            except OSError:
                pass
            dirs.append({'name': e.name, 'path': e.path, 'files': n})
        except OSError:
            continue
    parent = os.path.dirname(real)
    if not in_allowed_root(parent) or parent == real:
        parent = ''
    return {'path': real, 'parent': parent, 'roots': ROOTS, 'dirs': dirs}


# ── 增删改 ────────────────────────────────────────────────────────────
def _uid(path):
    return 'ds' + hashlib.md5(os.path.realpath(path).encode('utf-8')).hexdigest()[:8]


def _label(s, path):
    # 标签会变成收件箱里的一层目录名：斜杠/反斜杠先换成下划线，
    # 否则「a/b」会多出一层子目录，和用户填的「名字」对不上。
    import upload_handler as uh
    raw = str(s).strip().replace('/', '_').replace('\\', '_') if s and str(s).strip() else ''
    lab = uh.safe_seg(raw) if raw else os.path.basename(os.path.realpath(path)) or '目录'
    return lab


def _norm_recheck(v):
    try:
        n = int(v)
    except (TypeError, ValueError):
        n = 60
    return max(0, min(n, 10080))


def add_source(path, label='', recursive=True, recheck_min=60,
               auto_ingest=True, keep_original=True, enabled=True):
    path = os.path.realpath(str(path or '').strip())
    if not path:
        raise ValueError('请填目录')
    if not os.path.isdir(path):
        raise ValueError('目录不存在：%s' % path)
    if not in_allowed_root(path):
        raise ValueError('只能挂 %s 下的目录（NAS 数据盘）' % '、'.join(ROOTS))
    if is_inside_kb(path):
        raise ValueError('这是知识库自己的目录（收件箱/文档库），不能当同步源')
    with _state_lock:
        st = load_state()
        sid = _uid(path)
        for s in st['sources']:
            if s.get('id') == sid or os.path.realpath(s.get('path', '')) == path:
                raise ValueError('这个目录已经加过了：%s' % s.get('label', ''))
            if _under(path, os.path.realpath(s.get('path', ''))) or _under(os.path.realpath(s.get('path', '')), path):
                raise ValueError('和已有目录「%s」重叠（一个在另一个里面），只留一个就够'
                                 % s.get('label', ''))
        src = {
            'id': sid, 'path': path, 'label': _label(label, path),
            'recursive': bool(recursive), 'recheck_min': _norm_recheck(recheck_min),
            'auto_ingest': bool(auto_ingest), 'keep_original': bool(keep_original),
            'enabled': bool(enabled), 'created_at': _now(),
            'last_scan': None, 'last_result': None,
        }
        st['sources'].append(src)
        st['updated'] = _now()
        save_state(st)
    return src


def update_source(sid, **patch):
    with _state_lock:
        st = load_state()
        for s in st['sources']:
            if s.get('id') != sid:
                continue
            if 'label' in patch and str(patch['label']).strip():
                s['label'] = _label(patch['label'], s['path'])
            if 'recursive' in patch:
                s['recursive'] = bool(patch['recursive'])
            if 'recheck_min' in patch:
                s['recheck_min'] = _norm_recheck(patch['recheck_min'])
            if 'auto_ingest' in patch:
                s['auto_ingest'] = bool(patch['auto_ingest'])
            if 'keep_original' in patch:
                s['keep_original'] = bool(patch['keep_original'])
            if 'enabled' in patch:
                s['enabled'] = bool(patch['enabled'])
            st['updated'] = _now()
            save_state(st)
            return s
    raise ValueError('没有这个目录：%s' % sid)


def remove_source(sid):
    with _state_lock:
        st = load_state()
        keep = [s for s in st['sources'] if s.get('id') != sid]
        if len(keep) == len(st['sources']):
            raise ValueError('没有这个目录：%s' % sid)
        st['sources'] = keep
        st['updated'] = _now()
        save_state(st)
    _drop_manifest(sid)


# ── 扫描（核心）────────────────────────────────────────────────────────
def _iter_docs(root, recursive=True):
    """列出 root 下的文档文件：(相对路径, 绝对路径, 大小, 改时)。"""
    out = []
    for dp, dns, fns in os.walk(root, followlinks=False):
        dns[:] = [d for d in dns if d not in SKIP_DIRS and not d.startswith('.')]
        if not recursive:
            dns[:] = []
        for fn in fns:
            if fn.startswith('.') or fn.startswith('~$'):
                continue
            if not fn.lower().endswith(DOC_EXTS):
                continue
            p = os.path.join(dp, fn)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            rel = os.path.relpath(p, root).replace(os.sep, '/')
            out.append((rel, p, int(st.st_size), int(st.st_mtime)))
    out.sort(key=lambda x: x[0])
    return out


def _inbox_root():
    import upload_handler as uh
    return uh._inbox()


def scan_source(src, limit=DEFAULT_LIMIT):
    """扫一个源：只把新增/变化的文件复制进收件箱。返回统计。"""
    import upload_handler as uh
    res = {'id': src['id'], 'label': src['label'], 'path': src['path'],
           'scanned': 0, 'new': 0, 'updated': 0, 'unchanged': 0, 'skipped': 0,
           'removed': 0, 'copied': 0, 'limited': False, 'remaining': 0,
           'errors': [], 'at': _now()}
    root = src['path']
    if not os.path.isdir(root):
        res['errors'].append('目录不在了：%s' % root)
        return res
    man = load_manifest(src['id'])
    files = man.get('files') if isinstance(man.get('files'), dict) else {}
    seen = set()
    todo = []
    entries = _iter_docs(root, src.get('recursive', True))
    res['scanned'] = len(entries)
    for rel, p, size, mtime in entries:
        seen.add(rel)
        if size > MAX_FILE_MB * 1024 * 1024:
            res['skipped'] += 1
            continue
        old = files.get(rel)
        if old and old.get('size') == size and int(old.get('mtime') or 0) == mtime:
            res['unchanged'] += 1
            continue
        try:
            h = _sha(p)
        except OSError as e:
            res['errors'].append('%s：读不了（%s）' % (rel, e))
            continue
        if old and old.get('sha') == h:
            # 内容没变（只是改时/大小记录旧了）：更新清单，不搬文件
            old.update({'size': size, 'mtime': mtime, 'checked_at': _now()})
            res['unchanged'] += 1
            continue
        todo.append((rel, p, size, mtime, h))
    # 源里删掉的：只记账，不动知识库
    gone = [r for r in files if r not in seen]
    if gone:
        removed = man.get('removed') if isinstance(man.get('removed'), dict) else {}
        for r in gone:
            removed[r] = _now()
            files.pop(r, None)
        man['removed'] = removed
        res['removed'] = len(gone)

    inbox = _inbox_root()
    label = src['label']
    dest_root = ru.ensure_under(os.path.join(inbox, label), inbox)
    cap = max(1, int(limit))
    old_rels = set(files)
    if len(todo) > cap:
        res['limited'] = True
        res['remaining'] = len(todo) - cap
        todo = todo[:cap]
    for rel, p, size, mtime, h in todo:
        try:
            d = os.path.dirname(rel)
            ddir = ru.ensure_under(os.path.join(dest_root, d), inbox) if d else dest_root
            _ensure_dir(ddir)
            dst = ru.ensure_under(os.path.join(ddir, os.path.basename(rel)), inbox)
            shutil.copy2(p, dst)
        except (OSError, ValueError) as e:
            res['errors'].append('%s：复制失败（%s）' % (rel, e))
            continue
        files[rel] = {'size': size, 'mtime': mtime, 'sha': h, 'synced_at': _now()}
        res['copied'] += 1
        if rel in old_rels:
            res['updated'] += 1
        else:
            res['new'] += 1
    man['path'] = root
    man['files'] = files
    man['updated_at'] = _now()
    save_manifest(src['id'], man)
    return res


def scan_many(ids=None, limit=DEFAULT_LIMIT, only_due=False):
    """扫多个源（ids=None → 全部启用的源）。only_due 时按各自检查频率判断。"""
    st = load_state()
    targets = []
    now = time.time()
    for s in st['sources']:
        if ids and s['id'] not in ids:
            continue
        if not ids and not s.get('enabled', True):
            continue
        if only_due:
            iv = int(s.get('recheck_min') or 0)
            if iv <= 0:
                continue
            try:
                last = time.mktime(time.strptime(str(s.get('last_scan') or ''), '%Y-%m-%d %H:%M:%S'))
            except (ValueError, OverflowError):
                last = 0
            if last and now - last < iv * 60:
                continue
        targets.append(s)
    results = []
    for s in targets:
        try:
            r = scan_source(s, limit=limit)
        except Exception as e:  # noqa: BLE001 单个源炸了不能拖垮其它源
            ru.log.exception('目录同步失败 %s', s.get('path'))
            r = {'id': s['id'], 'label': s['label'], 'path': s['path'],
                 'errors': ['%s' % e], 'scanned': 0, 'copied': 0, 'at': _now()}
        r['ok'] = not r.get('errors')
        results.append(r)
        with _state_lock:
            st2 = load_state()
            for x in st2['sources']:
                if x.get('id') == s['id']:
                    x['last_scan'] = r['at']
                    x['last_result'] = r
            st2['updated'] = _now()
            save_state(st2)
    return results


def _process_inbox(rounds=6):
    """把刚复制进收件箱的文件交给既有流水线（限制轮数，别把一轮 cron 拖太久）。"""
    import upload_handler as uh
    try:
        os.nice(10)
    except OSError:
        pass
    moved = 0
    for _ in range(rounds):
        try:
            r = uh.process_inbox()
        except Exception:
            ru.log.exception('目录同步后入库失败')
            break
        if r.get('deferred') or not r.get('moved'):
            break
        moved += int(r.get('moved') or 0)
    if moved:
        try:
            uh.kick_compile('dirsync -> workdocs x%d' % moved)
        except Exception:
            pass
    return moved


# ── 对外：状态 / 异步扫 ────────────────────────────────────────────────
def status():
    st = load_state()
    out = []
    for s in st['sources']:
        last = s.get('last_scan')
        iv = int(s.get('recheck_min') or 0)
        out.append({
            'id': s['id'], 'path': s['path'], 'label': s['label'],
            'enabled': s.get('enabled', True), 'recursive': s.get('recursive', True),
            'recheck_min': iv, 'auto_ingest': s.get('auto_ingest', True),
            'keep_original': s.get('keep_original', True),
            'created_at': s.get('created_at'),
            'last_scan': last, 'last_result': s.get('last_result'),
            'due': (iv > 0 and (not last or _age_min(last) >= iv)) or not last,
        })
    with _run_lock:
        running = dict(_run_state)
    return {'ok': True, 'sources': out, 'running': running.get('running'),
            'current': running.get('current'), 'result': running.get('result'),
            'error': running.get('error'), 'roots': ROOTS,
            'hint': 'NAS 上的目录；电脑里的文件夹请在「文件上传」里选文件夹'}


def _age_min(ts):
    try:
        last = time.mktime(time.strptime(str(ts), '%Y-%m-%d %H:%M:%S'))
    except (ValueError, OverflowError):
        return 10 ** 9
    return (time.time() - last) / 60.0


def start_scan(ids=None, limit=DEFAULT_LIMIT, sync=False):
    """网页点了「立即同步」：后台线程扫，请求立刻返回。"""
    global _run_state
    if sync:
        return scan_many(ids=ids, limit=limit)
    with _run_lock:
        if _run_state['running']:
            return {'ok': True, 'already': True}
        _run_state = {'running': True, 'started_at': _now(), 'finished_at': None,
                      'current': '', 'result': None, 'error': None}

    def _worker():
        global _run_state
        err = None
        res = []
        try:
            res = scan_many(ids=ids, limit=limit)
        except Exception as e:  # noqa: BLE001
            err = str(e)
            ru.log.exception('目录同步失败')
        finally:
            with _run_lock:
                _run_state['running'] = False
                _run_state['finished_at'] = _now()
                _run_state['result'] = res
                _run_state['error'] = err
            copied = sum(int(r.get('copied') or 0) for r in res)
            if copied:
                import upload_handler as uh
                try:
                    uh.trigger_ingest(background=True)
                except Exception:
                    pass

    threading.Thread(target=_worker, name='dirsync-scan', daemon=True).start()
    return {'ok': True, 'started': True}


# ── CLI ───────────────────────────────────────────────────────────────
def main(argv=None):
    ap = argparse.ArgumentParser(description='NAS 目录同步（知识中枢）')
    ap.add_argument('--if-due', action='store_true', help='只扫到点的源，扫完把收件箱入库')
    ap.add_argument('--scan-all', action='store_true', help='立即扫全部启用的源并入库')
    ap.add_argument('--list', action='store_true', help='打印配置与最近结果')
    ap.add_argument('--limit', type=int, default=DEFAULT_LIMIT, help='每个源本轮最多复制多少个文件')
    args = ap.parse_args(argv)

    _ensure_dir(MAN_DIR)
    if args.list:
        print(json.dumps(status(), ensure_ascii=False, indent=1))
        return 0
    if not (args.if_due or args.scan_all):
        ap.print_help()
        return 2
    # 维护窗口：与其它守护同一口径
    if os.path.exists(os.path.join(config.DATA_DIR, '.maintenance')):
        ru.log.info('目录同步跳过：维护窗口')
        return 0
    try:
        import fcntl
        _ensure_dir(os.path.dirname(LOCKF))
        lockf = open(LOCKF, 'a+')
        try:
            fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lockf.close()
            ru.log.info('目录同步跳过：上一轮还在跑')
            return 0
    except OSError:
        lockf = None
    try:
        res = scan_many(limit=args.limit, only_due=bool(args.if_due))
        copied = sum(int(r.get('copied') or 0) for r in res)
        moved = _process_inbox() if copied else 0
        if res:
            ru.log.info('目录同步：%d 个源 · 新增 %d · 更新 %d · 复制 %d · 入库 %d',
                        len(res), sum(r.get('new') or 0 for r in res),
                        sum(r.get('updated') or 0 for r in res), copied, moved)
        print(json.dumps({'sources': res, 'copied': copied, 'ingested': moved},
                         ensure_ascii=False, indent=1))
    finally:
        if lockf is not None:
            try:
                import fcntl
                fcntl.flock(lockf, fcntl.LOCK_UN)
            except OSError:
                pass
            lockf.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
