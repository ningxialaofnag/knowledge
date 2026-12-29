#!/usr/bin/env python3
"""S-617 入库即整理：把原件按“固定大类 / 年份”写出可浏览的整理副本。

分类口径（与用户 2026-12-26 拍板一致）：
- 大类固定，只有这些：方案报告 / 标准规范 / 政策法规 / 学术文献 / 技术资料 /
  会议纪要 / 项目资料 / 对话记录 / 其他；
- 小类只按一个稳定属性：文档年份（YYYY；没有日期属性就“未标日期”）；
- 判断依据 = 文件标题 + 正文开头 + 来源（外部采集库/对话来源）；
- 拿不准或读不出正文 → 待确认/<原因>/，不硬塞进“其他”；
- 原件不动；整理库是副本。同一 SHA-256 只保留一份；重名不同内容加 (2)。
- 台账：<根>/系统数据/整理/manifest.jsonl（只追加，可重建）。

这是 S-617 的第一版写出器：先保证可浏览、可追溯、幂等，不重分类/回滚界面
留到后续计划项。
"""
from __future__ import annotations

import rag_utils as ru
import hashlib
import json
import os
import re
import shutil
import time
import zipfile
from contextlib import contextmanager
from datetime import datetime

from knowledge_types import is_knowledge_file

try:
    import config
except Exception:  # pragma: no cover - 工具单独运行时也给出清楚错误
    config = None

RULE_VERSION = 1
TYPES = (
    '方案报告', '标准规范', '政策法规', '学术文献', '技术资料',
    '会议纪要', '项目资料', '对话记录', '其他',
)
PENDING = '待确认'
MANIFEST_REL = os.path.join('系统数据', '整理', 'manifest.jsonl')
CONFIDENCE_MIN = 0.7

# 顺序只用于平分时的稳定优先（具体得分见 _score）。全部是固定大类，不动态造类。
RULES = (
    ('对话记录', ('对话', '聊天', '会话', 'chat', 'conversation', 'workbuddy',
                '豆包', 'dsh', '微信')),
    ('会议纪要', ('会议纪要', '会议记录', '纪要', 'minutes', 'meeting')),
    ('政策法规', ('政策', '法规', '法律', '条例', '办法', '规定', '通知', '批复',
                '公告', '意见', '决定', '规章')),
    ('标准规范', ('标准', '规范', '规程', '导则', '准则', 'gb', 'dl/t', 'iec',
                'ieee', 'iso')),
    ('学术文献', ('论文', '研究', '综述', '期刊', '学报', '学位', '文献', 'thesis',
                'paper', 'journal')),
    ('方案报告', ('方案', '可研', '可行性', '报告', '规划', '设计', '建议书',
                '调研', 'proposal')),
    ('技术资料', ('手册', '指南', '说明书', '图纸', '技术说明', '操作手册', '维护',
                '白皮书', 'manual', 'guide')),
    ('项目资料', ('合同', '协议', '招标', '投标', '验收', '立项', '结题', '计划',
                '总结', '预算', '清单', '台账', '申请', '审批', '备案', '任务书',
                'contract', 'tender')),
)
_YEAR_DATE = re.compile(r'(?<!\d)((?:19|20)\d{2})(?:年|[._-]\d{1,2}|\d{2}\d{2})')
_YEAR_BARE = re.compile(r'(?<!\d)((?:19|20)\d{2})(?!\d)')
_UNSAFE = re.compile(r'[\x00-\x1f\x7f]')
_manifest_cache = {'path': None, 'stamp': None, 'index': {}}
UNDO_LIMIT = 20


def _root(root=None):
    if root:
        return os.path.realpath(os.path.abspath(os.path.expanduser(str(root))))
    value = getattr(config, 'KNOWLEDGE_ROOT', '') if config else ''
    value = value or os.environ.get('KB_KNOWLEDGE_ROOT', '')
    return os.path.realpath(os.path.abspath(os.path.expanduser(value))) if value else ''


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _sha_text(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def _read_sample(path, limit=6000):
    """轻量读正文开头，不做 OCR/模型调用；失败返回空串（进待确认）。"""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in ('.md', '.markdown', '.txt', '.csv', '.html', '.htm', '.xml', '.json'):
            with open(path, encoding='utf-8', errors='replace') as f:
                return f.read(limit)
        if ext == '.docx':
            with zipfile.ZipFile(path) as z:
                with z.open('word/document.xml') as f:
                    raw = f.read(limit * 8).decode('utf-8', 'replace')
            raw = re.sub(r'<w:tab[^>]*/>', '\t', raw)
            raw = re.sub(r'</w:p>', '\n', raw)
            raw = re.sub(r'<[^>]+>', '', raw)
            return _unescape_xml(raw)[:limit]
        if ext == '.pdf':
            import fitz
            with fitz.open(path) as doc:
                parts = []
                for i in range(min(2, len(doc))):
                    parts.append(doc[i].get_text() or '')
                    if sum(len(x) for x in parts) >= limit:
                        break
                return '\n'.join(parts)[:limit]
    except Exception:  # noqa: BLE001
        return ''
    return ''


def _unescape_xml(s):
    return (s.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
            .replace('&quot;', '"').replace('&apos;', "'"))


def _year_of(title, text):
    for src in (title, text[:3000]):
        m = _YEAR_DATE.search(src or '') or _YEAR_BARE.search(src or '')
        if m:
            return m.group(1)
    return '未标日期'


def _score(title, text, source_hint):
    t = (title or '').lower()
    s = (source_hint or '').lower()
    body = (text or '').lower()[:4000]
    out = []
    for typ, words in RULES:
        score = 0
        matched = []
        src_hit = False
        src = s
        if typ == '标准规范' and ('extlib:std' in src or 'extlib:spec' in src
                                 or '外部采集:std' in src or '外部采集:spec' in src):
            src_hit = True
        elif typ == '学术文献' and ('extlib:lit' in src or '外部采集:lit' in src):
            src_hit = True
        elif typ == '政策法规' and ('extlib:law' in src or '外部采集:law' in src):
            src_hit = True
        elif typ == '对话记录' and ('对话' in src or 'conversation' in src):
            src_hit = True
        if src_hit:
            score += 6
            matched.append('来源:' + typ)
        title_hits = [w for w in words if w and w in t]
        if title_hits:
            score += 3 * min(3, len(title_hits))
            matched.extend('标题:' + w for w in title_hits[:3])
        body_hits = [w for w in words if w and w in body]
        if body_hits:
            score += min(2, len(body_hits))
            matched.extend('正文:' + w for w in body_hits[:2])
        out.append((score, typ, matched))
    out.sort(key=lambda x: (-x[0], [t for t, _ in RULES].index(x[1])))
    return out[0]


def classify(path, source_hint='', text=None, text_available=None):
    """返回 {content_type, year, confidence, reason}。无把握时 content_type=None。"""
    name = os.path.basename(path)
    title = os.path.splitext(name)[0]
    body = _read_sample(path) if text is None else text
    has_text = bool((body or '').strip()) if text_available is None else bool(text_available)
    score, typ, matched = _score(title, body, source_hint)
    if score >= 6:
        conf = 0.96
    elif score >= 3:
        conf = 0.82
    elif score >= 2:
        conf = 0.58
    else:
        conf = 0.2
    reason = ('命中 ' + '、'.join(matched[:3])) if matched else '标题和正文没有命中固定大类'
    if score < 3:
        return {'content_type': None, 'year': _year_of(title, body), 'confidence': conf,
                'reason': '类型不确定', 'score': score}
    if not has_text and score < 6:
        return {'content_type': None, 'year': _year_of(title, body), 'confidence': 0.6,
                'reason': '正文未能解析', 'score': score}
    if conf < CONFIDENCE_MIN:
        return {'content_type': None, 'year': _year_of(title, body), 'confidence': conf,
                'reason': '类型不确定或置信度低', 'score': score}
    return {'content_type': typ, 'year': _year_of(title, body), 'confidence': conf,
            'reason': reason, 'score': score}


def _safe_component(value, limit=120):
    value = _UNSAFE.sub('', str(value or '')).strip().strip('.')
    value = value.replace('/', '-').replace('\\', '-')
    return value[:limit] or 'x'


def _fit_name(name, max_bytes=220):
    stem, ext = os.path.splitext(name)
    ext_b = ext.encode('utf-8')
    while len(stem.encode('utf-8')) + len(ext_b) > max_bytes and stem:
        stem = stem[:-1]
    return (stem or 'x') + ext


def _rel(root, path):
    path = os.path.realpath(path)
    try:
        rel = os.path.relpath(path, root)
    except ValueError:
        return path
    return path if rel.startswith(os.pardir) else rel


def _manifest_path(root):
    return os.path.join(root, MANIFEST_REL)


@contextmanager
def _lock(root):
    """同一知识根内的整理/手动调整串行化；锁文件不参与知识内容。"""
    if not os.path.isdir(root):
        raise RuntimeError('知识存储根目录不可用：%s' % root)
    lock_path = os.path.join(root, '系统数据', '整理', '.lock')
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    with open(lock_path, 'a+', encoding='utf-8') as f:
        ru.lock_fd(f.fileno(), blocking=True)
        try:
            yield
        finally:
            ru.unlock_fd(f.fileno())


def _index(root):
    path = _manifest_path(root)
    try:
        st = os.stat(path)
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = None
    if _manifest_cache['path'] == path and _manifest_cache['stamp'] == stamp:
        return _manifest_cache['index']
    idx = {}
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict) and row.get('doc_id'):
                    idx[row['doc_id']] = row
    except OSError:
        pass
    _manifest_cache.update({'path': path, 'stamp': stamp, 'index': idx})
    return idx


def append_manifest(root, rec):
    path = _manifest_path(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = json.dumps(rec, ensure_ascii=False) + '\n'
    with open(path, 'a', encoding='utf-8') as f:
        ru.lock_fd(f.fileno(), blocking=True)
        try:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        finally:
            ru.unlock_fd(f.fileno())
    # 让下一次读重新加载
    _manifest_cache['stamp'] = None
    return path


def _copy_verified(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + '.kb-organizing-%d' % os.getpid()
    try:
        shutil.copy2(src, tmp)
        if _sha256(src) != _sha256(tmp):
            raise RuntimeError('整理副本复制后校验不一致：%s' % dst)
        os.replace(tmp, dst)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _dest_path(root, category, year, reason, filename, ignore=None):
    if category:
        folder = os.path.join(root, '整理库', category, _safe_component(year or '未标日期', 20))
    else:
        folder = os.path.join(root, '整理库', PENDING, _safe_component(reason or '类型不确定', 30))
    name = _fit_name(_safe_component(filename, 200) if filename else '未命名')
    candidate = os.path.join(folder, name)
    stem, ext = os.path.splitext(name)
    i = 2
    ignore_real = os.path.realpath(ignore) if ignore else ''
    while os.path.exists(candidate) and os.path.realpath(candidate) != ignore_real:
        candidate = os.path.join(folder, '%s (%d)%s' % (stem, i, ext))
        i += 1
    return candidate


def organize_file(src, root=None, source_hint='', text=None, year_hint='',
                  session='', source_path=None):
    """把一份原件整理成可浏览副本；返回台账记录。

    原件不会被移动/改名/删除。已经整理过同一 SHA-256 的直接复用，不重复写。
    """
    root = _root(root)
    if not root:
        raise RuntimeError('还没有配置知识存储根目录，无法整理')
    with _lock(root):
        return _organize_file_locked(
            src, root=root, source_hint=source_hint, text=text,
            year_hint=year_hint, session=session, source_path=source_path)


def _organize_file_locked(src, root=None, source_hint='', text=None, year_hint='',
                          session='', source_path=None):
    root = _root(root)
    src = os.path.realpath(os.path.abspath(os.path.expanduser(str(src))))
    if not os.path.isfile(src):
        raise ValueError('原件不存在或不是文件：%s' % src)
    if not is_knowledge_file(os.path.basename(src)):
        raise ValueError('不是知识中枢管理的文件类型（不整理、不复制）：%s' % os.path.basename(src))
    sha = _sha256(src)
    doc_id = 'sha256:' + sha
    existing = _index(root).get(doc_id)
    if existing:
        old_path = existing.get('organized_path') or ''
        old_abs = old_path if os.path.isabs(old_path) else os.path.join(root, old_path)
        if old_path and os.path.isfile(old_abs) and _sha256(old_abs) == sha:
            return {**existing, 'skipped': True}

    info = classify(src, source_hint=source_hint, text=text)
    if year_hint:
        y = _year_of(str(year_hint), '')
        if y != '未标日期':
            info['year'] = y
    category = info.get('content_type') if info.get('confidence', 0) >= CONFIDENCE_MIN else None
    reason = info.get('reason') or '类型不确定'
    dst = _dest_path(root, category, info.get('year'), reason, os.path.basename(src))
    _copy_verified(src, dst)
    rec = {
        'doc_id': doc_id,
        'source_path': source_path or _rel(root, src),
        'source_sha256': sha,
        'content_type': category or '',
        'year': info.get('year') or '未标日期',
        'confidence': info.get('confidence', 0),
        'reason': reason,
        'organized_path': _rel(root, dst),
        'state': 'done' if category else 'pending',
        'rule_version': RULE_VERSION,
        'organized_at': _now(),
        'previous_paths': [],
        'session': session,
    }
    append_manifest(root, rec)
    return rec


# ---------------- 对话归档 JSON → 可读 Markdown ----------------
def _msg_time(msg, day):
    ts = msg.get('ts')
    if isinstance(ts, (int, float)) and ts > 0:
        sec = ts / 1000.0 if ts > 100000000000 else float(ts)
        try:
            return datetime.fromtimestamp(sec)
        except (ValueError, OSError):
            pass
    if day:
        t = str(msg.get('time') or '').strip()
        try:
            return datetime.strptime(day + ' ' + (t or '00:00:00'), '%Y-%m-%d %H:%M:%S')
        except ValueError:
            try:
                return datetime.strptime(day, '%Y-%m-%d')
            except ValueError:
                pass
    return None


def _conv_unique_path(path):
    """整理副本改名的目标已存在时，保持同目录不覆盖，再取一个 (2)。"""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    i = 2
    while True:
        candidate = '%s (%d)%s' % (stem, i, ext)
        if not os.path.exists(candidate):
            return candidate
        i += 1


def organize_conversations(root=None):
    """把 <根>/对话记录/*.json 的会话归档写成整理库/对话记录/YYYY/*.md。

    S-622：会话按 (来源, session) 分组；来源设备/客户端写入整理副本元信息。
    用户自定义显示名时，只改知识中枢里的整理副本标题与文件名；远端原件不动。
    同一会话用稳定文件名；内容增长时原子替换该会话的整理副本（原件 JSON 不动）。
    """
    root = _root(root)
    if not root:
        return {'ok': True, 'sessions': 0, 'skipped': 0, 'conversations_dir_missing': True}
    if not os.path.isdir(os.path.join(root, '对话记录')):
        return {'ok': True, 'sessions': 0, 'skipped': 0, 'conversations_dir_missing': True}
    with _lock(root):
        return _organize_conversations_locked(root=root)


def _organize_conversations_locked(root=None):
    root = _root(root)
    conv_dir = os.path.join(root, '对话记录')
    if not os.path.isdir(conv_dir):
        return {'ok': True, 'sessions': 0, 'skipped': 0, 'conversations_dir_missing': True}
    try:
        import conv_labels
        import conv_origins
        labels = conv_labels.load(root)['items']
        remote_labels = conv_origins.remote_label_map(root)
    except Exception:
        labels, remote_labels = {}, {}
    groups = {}
    files = sorted(f for f in os.listdir(conv_dir) if f.endswith('.json'))
    for fn in files:
        day = os.path.splitext(fn)[0]
        try:
            with open(os.path.join(conv_dir, fn), encoding='utf-8') as f:
                rows = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(rows, list):
            continue
        for msg in rows:
            if not isinstance(msg, dict) or not msg.get('session'):
                continue
            sid = str(msg.get('session'))
            try:
                oid, origin_label = conv_origins.message_origin(msg, remote_labels)
            except Exception:
                oid, origin_label = 'other-legacy', '其他来源（历史归档）'
            gkey = (oid, sid)
            g = groups.setdefault(gkey, {'msgs': [], 'files': set(), 'first': None,
                                         'origin_label': origin_label, 'app_label': ''})
            g['msgs'].append((day, msg))
            g['files'].add(fn)
            if origin_label:
                g['origin_label'] = origin_label
            app_label = str(msg.get('app_label') or '').strip()
            if app_label:
                g['app_label'] = app_label
            dt = _msg_time(msg, day)
            if dt and (g['first'] is None or dt < g['first']):
                g['first'] = dt

    done = skipped = 0
    idx = _index(root)
    legacy_oids = {'wb-legacy', 'dsh-legacy', 'other-legacy'}
    legacy_group_sids = {sid for (oid, sid) in groups if oid in legacy_oids}
    mergeable_sids = {sid for (oid, sid) in groups if oid not in legacy_oids}
    active_paths = set()
    session_paths = {}       # (origin_id, session) -> [台账行]（旧版可能留下多份副本）
    legacy_paths = {}        # 旧台账只有 session，按首次认领给一个分组
    for row in idx.values():
        if not (row.get('session') and row.get('organized_path')):
            continue
        prior_oid = str(row.get('origin_id') or '')
        if prior_oid:
            session_paths.setdefault((prior_oid, str(row['session'])), []).append(row)
        else:
            legacy_paths.setdefault(str(row['session']), []).append(row)
    claimed = set()
    for (oid, sid), g in groups.items():
        msgs = g['msgs']
        msgs.sort(key=lambda x: (x[1].get('ts') or 0, x[0], str(x[1].get('time') or '')))
        first = g['first'] or _msg_time(msgs[0][1], msgs[0][0]) or datetime.now()
        custom = labels.get(oid + '|' + sid) or {}
        display_name = str(custom.get('display_name') or '').strip()
        note = str(custom.get('note') or '').strip()
        title = sid
        for _, m in msgs:
            if m.get('role') == 'user' and str(m.get('text') or '').strip():
                title = str(m.get('text')).strip().splitlines()[0].strip()
                break
        title = display_name or title
        title = re.sub(r'[#*`>\[\]()]', '', title)[:80].strip() or sid
        # 同一会话首次整理的路径复用；不因内容增长而改名。
        prev_rows = session_paths.get((oid, sid)) or []
        prev = prev_rows[-1] if prev_rows else None
        old_rel = str(prev.get('organized_path') or '') if prev else ''
        short = hashlib.sha1((oid + '|' + sid).encode('utf-8')).hexdigest()[:6]
        fname = _fit_name('%s %s (%s).md' % (
            first.strftime('%Y-%m-%d'), _safe_component(title, 60), short))
        app_label = str(g.get('app_label') or '').strip()
        if not app_label:
            # 非 DSH 会话没有项目/软件信息，按来源分组：豆包 / WorkBuddy（巴比）/ 其他
            try:
                import conv_sources
                app_label = {'doubao': '豆包', 'babi': 'WorkBuddy',
                             'dsh': 'DSH', 'other': '其他'}.get(
                                 conv_sources.classify(sid), '其他')
            except Exception:
                app_label = '其他'
        base_folder = os.path.join(root, '整理库', '对话记录')
        if app_label:
            base_folder = os.path.join(base_folder, _safe_component(app_label, 40))
        base_folder = os.path.join(base_folder, first.strftime('%Y'))
        # 2.0.92：旧版来源软件名/来源行变化时同一会话曾被写成多份、各有一份台账。
        # 优先复用已经存在的规范文件名那份（台账行可能指向早已迁走的旧路径，不认它），
        # 其次用指向仍存在文件的台账行；都没有才给新名字，避免每次整理都新增 (N)。
        canonical_abs = os.path.join(base_folder, fname)
        canonical_rel = _rel(root, canonical_abs)
        picked = None
        for row in prev_rows:
            rel0 = str(row.get('organized_path') or '')
            if rel0 and os.path.realpath(os.path.join(root, rel0)) == os.path.realpath(canonical_abs):
                picked = row
                break
        if picked is not None:
            prev, old_rel = picked, str(picked.get('organized_path') or '')
        elif os.path.isfile(canonical_abs):
            prev, old_rel = None, canonical_rel
        else:
            existing = [r for r in prev_rows
                        if r.get('organized_path')
                        and os.path.isfile(os.path.join(root, r['organized_path']))]
            in_dir = [r for r in existing
                      if os.path.realpath(os.path.dirname(os.path.join(root, r['organized_path'])))
                      == os.path.realpath(base_folder)]
            if existing:
                prev = (in_dir or existing)[-1]
                old_rel = str(prev.get('organized_path') or '')
            elif prev_rows:
                prev = prev_rows[-1]
                old_rel = str(prev.get('organized_path') or '')
        if not old_rel:
            candidates = legacy_paths.get(sid) or []
            for row in candidates:
                rel0 = row.get('organized_path') or ''
                if rel0 and rel0 not in claimed:
                    prev = row
                    old_rel = rel0
                    break
        old_abs = os.path.join(root, old_rel) if old_rel else ''
        old_exists = bool(old_abs and os.path.isfile(old_abs))
        # 只有用户自定义名（或从自定义名恢复默认）才改文件名；普通内容增长不改名。
        want_rename = bool(old_exists and (display_name or (prev and prev.get('custom_title'))))
        if old_exists and not want_rename:
            if os.path.realpath(os.path.dirname(old_abs)) == os.path.realpath(base_folder):
                dst = old_abs
            else:
                # 来源软件后来才认出来：把已整理的副本移到 对话记录/<软件>/<年份>/
                target = os.path.join(base_folder, os.path.basename(old_abs))
                dst = target if not os.path.exists(target) else _conv_unique_path(target)
        else:
            target = os.path.join(base_folder, fname)
            if old_exists and os.path.realpath(target) == os.path.realpath(old_abs):
                dst = old_abs
            elif os.path.exists(target):
                dst = _conv_unique_path(target)
            else:
                dst = target
        active_paths.add(_rel(root, dst))
        claimed.add(_rel(root, dst))
        if old_rel:
            claimed.add(old_rel)
        role_name = {'user': '我', 'assistant': '助手', 'system': '系统'}
        src_line = g.get('origin_label') or '对话记录'
        src_parts = [x.strip() for x in src_line.split('·')]
        if app_label and app_label not in src_parts:
            src_line = (src_line + ' · ' + app_label) if src_line else app_label
        lines = [
            '# ' + title,
            '',
            '> 来源：%s；会话：`%s`；开始：%s；消息数：%d' % (
                src_line, sid,
                first.strftime('%Y-%m-%d %H:%M:%S'), len(msgs)),
            '',
        ]
        if note:
            lines.append('> 备注：' + note.replace('\n', '\n> '))
            lines.append('')
        for day, m in msgs:
            dt = _msg_time(m, day)
            role = role_name.get(str(m.get('role') or ''), str(m.get('role') or '消息'))
            when = dt.strftime('%Y-%m-%d %H:%M:%S') if dt else day
            lines.append('## %s · %s' % (role, when))
            lines.append('')
            lines.append(str(m.get('text') or '').strip())
            lines.append('')
        body = '\n'.join(lines).rstrip() + '\n'
        sha = _sha_text(body)
        doc_id = 'sha256:' + sha
        old = _index(root).get(doc_id)
        if old and old.get('organized_path'):
            old_same = os.path.join(root, old['organized_path'])
            if os.path.isfile(old_same) and _sha_text(open(old_same, encoding='utf-8').read()) == sha:
                # 内容没变但归档目录变了（如旧年份目录里的副本，来源软件后来才归出来）：
                # 不能按“跳过”处理，要继续走到下面写到新目录并清掉旧副本。
                if os.path.realpath(old_same) == os.path.realpath(dst):
                    skipped += 1
                    continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + '.kb-organizing-%d' % os.getpid()
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dst)
        new_rel = _rel(root, dst)
        # 改名后的旧整理副本：只删“整理库/对话记录”里由台账管理的副本，
        # 绝不碰原件库、源 JSON 或知识根外的文件。先写好新副本，再清旧副本。
        if old_exists and old_rel and old_rel != new_rel:
            old_root = os.path.realpath(os.path.join(root, '整理库', '对话记录'))
            old_real = os.path.realpath(old_abs)
            if old_real.startswith(old_root + os.sep):
                try:
                    os.unlink(old_abs)
                except OSError:
                    pass
        rec = {
            'doc_id': doc_id,
            'source_path': '对话记录/' + sorted(g['files'])[0],
            'source_sha256': sha,
            'content_type': '对话记录',
            'year': first.strftime('%Y'),
            'confidence': 0.99,
            'reason': '对话归档会话',
            'organized_path': new_rel,
            'state': 'done',
            'rule_version': RULE_VERSION,
            'organized_at': _now(),
            'previous_paths': [old_rel] if old_rel and old_rel != new_rel else [],
            'session': sid,
            'origin_id': oid,
            'origin_label': g.get('origin_label') or '',
            'app_label': app_label,
            'custom_title': bool(display_name),
        }
        append_manifest(root, rec)
        done += 1
    # S-622：旧归档补上来源后，原来的“历史归档”分组可能已并入本机/远程分组。
    # 只清理确认已被真实来源分组取代、且不在本次 active_paths 里的整理副本；
    # 仍无法判断来源的旧分组、来源被删除的会话副本都保留。
    stale_removed = 0
    managed_root = os.path.realpath(os.path.join(root, '整理库', '对话记录'))
    for row in idx.values():
        prior_oid = str(row.get('origin_id') or '')
        sid = str(row.get('session') or '')
        rel = row.get('organized_path') or ''
        if (prior_oid not in legacy_oids or sid not in mergeable_sids
                or sid in legacy_group_sids or not rel or rel in active_paths):
            continue
        p = os.path.realpath(os.path.join(root, rel))
        if p.startswith(managed_root + os.sep) and os.path.isfile(p):
            try:
                os.unlink(p)
                stale_removed += 1
            except OSError:
                pass
    # 2.0.92：同一会话的其他受管副本（旧版按不同来源软件名/来源行各写一份）一律清掉，
    # 只留本次激活的那一份；只动 整理库/对话记录 下、有台账的副本。
    active_keys = set(groups.keys())
    for row in idx.values():
        prior_oid = str(row.get('origin_id') or '')
        sid = str(row.get('session') or '')
        rel = row.get('organized_path') or ''
        if not rel or (prior_oid, sid) not in active_keys or rel in active_paths:
            continue
        p = os.path.realpath(os.path.join(root, rel))
        if p.startswith(managed_root + os.sep) and os.path.isfile(p):
            try:
                os.unlink(p)
                stale_removed += 1
            except OSError:
                pass
    # 台账按 doc_id 索引，同一内容的多个旧副本在 idx 里只看到最后一条；再按整理副本
    # 头部的“会话：`<sid>`”扫一遍文件系统：属于本次激活会话、却不在 active_paths 的
    # 受管副本一律清掉（PDF 转写等没有会话头的文件不动，来源无法判断的旧副本也不动）。
    active_real = {os.path.realpath(os.path.join(root, p)) for p in active_paths}
    active_sids = {sid for (_o, sid) in groups}
    conv_sid_re = re.compile(r'会话：`([^`]+)`')
    try:
        for dp, _dn, fns in os.walk(managed_root):
            for fn in fns:
                if not fn.endswith('.md'):
                    continue
                fp = os.path.join(dp, fn)
                if os.path.realpath(fp) in active_real:
                    continue
                try:
                    with open(fp, encoding='utf-8') as fh:
                        head = fh.read(1500)
                except OSError:
                    continue
                m = conv_sid_re.search(head)
                if not m or m.group(1) not in active_sids:
                    continue
                try:
                    os.unlink(fp)
                    stale_removed += 1
                except OSError:
                    pass
    except OSError:
        pass
    # 清掉清完后留下的空目录（旧年份目录、空软件目录），不删 对话记录 根目录本身。
    for dp, _dn, _fn in os.walk(managed_root, topdown=False):
        if os.path.realpath(dp) == managed_root:
            continue
        try:
            os.rmdir(dp)
        except OSError:
            pass
    return {'ok': True, 'sessions': done, 'skipped': skipped,
            'groups': len(groups), 'stale_removed': stale_removed}


# ---------------- 批量：把已有原件/外部采集补出整理副本 ----------------
def organize_tree(root=None, include_external=False):
    root = _root(root)
    if not root:
        return {'ok': False, 'error': '还没有配置知识存储根目录', 'done': 0, 'skipped': 0, 'pending': 0}
    done = skipped = pending = errors = 0
    seen = set()

    def handle(path, hint=''):
        nonlocal done, skipped, pending, errors
        if path in seen:
            return
        seen.add(path)
        name = os.path.basename(path)
        if name.startswith('.') or '.old.' in name or not is_knowledge_file(name):
            return
        try:
            rec = organize_file(path, root=root, source_hint=hint)
            if rec.get('skipped'):
                skipped += 1
            elif rec.get('state') == 'pending':
                pending += 1
            else:
                done += 1
        except Exception as e:  # noqa: BLE001
            errors += 1
            print('[organize] 失败 %s: %s' % (path, e), file=__import__('sys').stderr)

    sources_dir = os.path.join(root, '原件库')
    for dp, dns, fns in os.walk(sources_dir, followlinks=False):
        dns[:] = [d for d in dns if d not in ('旧版我的文档',) and not os.path.islink(os.path.join(dp, d))]
        for fn in sorted(fns):
            path = os.path.join(dp, fn)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            rel = os.path.relpath(path, sources_dir)
            hint = '对话记录' if ('对话' in rel.split(os.sep)[0:2] or '豆包' in rel) else ''
            handle(path, hint)
    if include_external:
        ext_files = os.path.join(root, '外部采集', 'files')
        cat_map = {'std': 'extlib:std', 'lit': 'extlib:lit', 'law': 'extlib:law', 'spec': 'extlib:spec'}
        for dp, dns, fns in os.walk(ext_files, followlinks=False):
            dns[:] = [d for d in dns if d not in ('_old',) and not os.path.islink(os.path.join(dp, d))]
            rel = os.path.relpath(dp, ext_files)
            parts = rel.split(os.sep)
            hint = cat_map.get(parts[0], '') if parts else ''
            names = set(fns)
            for fn in sorted(fns):
                if not is_knowledge_file(fn):
                    continue
                if fn.startswith('_') or fn == 'manifest.json':
                    continue
                stem = os.path.splitext(fn)[0]
                if fn.lower().endswith('.txt') and (
                        (stem + '.html') in names or (stem + '.pdf') in names
                        or (stem + '.htm') in names):
                    continue
                # 与源站原始归档同名的解析文本不单独再整理一份
                if fn.lower().endswith('.md') and (stem + '.html' in names or stem + '.pdf' in names):
                    continue
                handle(os.path.join(dp, fn), hint)
    conv = organize_conversations(root=root)
    return {'ok': True, 'done': done, 'skipped': skipped, 'pending': pending,
            'errors': errors, 'conversations': conv, 'total': len(seen)}


# ---------------- A-20：浏览、手动重分类、待确认重试、撤销 ----------------
def _require_root(root=None):
    root = _root(root)
    if not root:
        raise RuntimeError('还没有配置知识存储根目录')
    if not os.path.isdir(root):
        raise RuntimeError('知识存储根目录不可用：%s' % root)
    return root


def _organized_abs(root, rel):
    if not isinstance(rel, str) or not rel.strip():
        raise ValueError('台账缺少整理副本路径')
    path = rel if os.path.isabs(rel) else os.path.join(root, rel)
    base = os.path.realpath(os.path.join(root, '整理库'))
    real = os.path.realpath(path)
    try:
        inside = os.path.commonpath([base, real]) == base
    except ValueError:
        inside = False
    if not inside or real == base:
        raise ValueError('整理副本路径不在整理库内，已拒绝')
    return real


def _source_abs(root, rel):
    if not isinstance(rel, str) or not rel.strip():
        return ''
    path = rel if os.path.isabs(rel) else os.path.join(root, rel)
    return os.path.realpath(path)


def _copy_sha_ok(path, row):
    expected = str(row.get('source_sha256') or '')
    if not expected and str(row.get('doc_id') or '').startswith('sha256:'):
        expected = str(row['doc_id']).split(':', 1)[1]
    return bool(expected) and os.path.isfile(path) and _sha256(path) == expected


def _move_without_overwrite(src, dst):
    """移动整理副本，目标已存在绝不覆盖；同盘优先硬链接原子占位，跨盘退回复制。"""
    src = os.path.realpath(src)
    dst = os.path.realpath(dst)
    if src == dst:
        return
    if os.path.exists(dst) or os.path.islink(dst):
        raise FileExistsError('目标位置已有同名文件，未覆盖：%s' % os.path.basename(dst))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        os.link(src, dst)
    except OSError as e:
        import errno
        if e.errno not in (errno.EXDEV, errno.EPERM, errno.EOPNOTSUPP,
                           errno.ENOTSUP, errno.EMLINK, errno.ENOSYS):
            raise
    else:
        try:
            os.unlink(src)
        except OSError:
            try:
                os.unlink(dst)
            except OSError:
                pass
            raise
        return
    # 不支持硬链接的盘（如 exFAT）：先独占占位，再复制到临时文件，校验后替换自己的占位。
    fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(fd)
    tmp = dst + '.kb-organizing-adjust-%d' % os.getpid()
    try:
        shutil.copy2(src, tmp)
        if _sha256(src) != _sha256(tmp):
            raise RuntimeError('移动整理副本时校验不一致：%s' % dst)
        os.replace(tmp, dst)
        os.unlink(src)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        try:
            os.unlink(dst)
        except OSError:
            pass
        raise


def _undo_snapshot(row):
    return {
        'content_type': row.get('content_type') or '',
        'year': row.get('year') or '未标日期',
        'confidence': row.get('confidence', 0),
        'reason': row.get('reason') or '',
        'organized_path': row.get('organized_path') or '',
        'state': row.get('state') or '',
        'manual': bool(row.get('manual')),
    }


def _undo_stack(row):
    return [x for x in (row.get('undo') or []) if isinstance(x, dict)]


def _public_row(row, root):
    rel = row.get('organized_path') or ''
    try:
        exists = bool(rel and os.path.isfile(_organized_abs(root, rel)))
    except ValueError:
        exists = False
    out = {k: row.get(k) for k in (
        'doc_id', 'source_path', 'source_sha256', 'content_type', 'year',
        'confidence', 'reason', 'organized_path', 'state', 'rule_version',
        'organized_at', 'previous_paths', 'session', 'origin_id', 'origin_label',
        'custom_title', 'manual', 'adjusted_at', 'adjust_kind') if k in row}
    out['filename'] = os.path.basename(rel)
    out['undoable'] = bool(_undo_stack(row))
    out['undo_depth'] = len(_undo_stack(row))
    out['organized_exists'] = exists
    return out


def organization_summary(root=None):
    """当前台账（每个 doc_id 取最后一条）的计数，供设置页与界面列表使用。"""
    root = _require_root(root)
    rows = list(_index(root).values())
    counts = {}
    for row in rows:
        typ = row.get('content_type') or '待确认'
        counts[typ] = counts.get(typ, 0) + 1
    return {
        'total': len(rows),
        'done': sum(1 for r in rows if r.get('state') == 'done'),
        'pending': sum(1 for r in rows if r.get('state') == 'pending'),
        'conversations': sum(1 for r in rows if r.get('session')),
        'undoable': sum(1 for r in rows if _undo_stack(r) and not r.get('session')),
        'types': counts,
        'root': root,
    }


def list_organizations(root=None, state='', category='', q='', offset=0, limit=50):
    root = _require_root(root)
    rows = list(_index(root).values())
    state = str(state or '').strip()
    category = str(category or '').strip()
    q = str(q or '').strip().lower()
    if state:
        rows = [r for r in rows if (r.get('state') or '') == state]
    if category:
        rows = [r for r in rows if (r.get('content_type') or '待确认') == category]
    if q:
        rows = [r for r in rows if q in ' '.join(str(r.get(k) or '') for k in (
            'organized_path', 'source_path', 'content_type', 'reason', 'year')).lower()]
    rows.sort(key=lambda r: (str(r.get('adjusted_at') or r.get('organized_at') or ''),
                             str(r.get('doc_id') or '')), reverse=True)
    total = len(rows)
    try:
        offset = max(0, int(offset))
    except (TypeError, ValueError):
        offset = 0
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 50
    limit = max(1, min(limit, 200))
    return {
        'ok': True, 'total': total, 'offset': offset, 'limit': limit,
        'items': [_public_row(r, root) for r in rows[offset:offset + limit]],
        'summary': organization_summary(root),
    }


def _next_undo(row, snapshot):
    stack = _undo_stack(row)
    stack.append(snapshot)
    return stack[-UNDO_LIMIT:]


def _move_and_record(root, row, target, updates):
    """把现有整理副本移到 target，追加一条新台账；台账写失败则把文件移回。"""
    old_abs = _organized_abs(root, row.get('organized_path'))
    target = os.path.realpath(target)
    if not _copy_sha_ok(old_abs, row):
        raise ValueError('整理副本内容与台账不一致或文件不存在，未修改')
    moved = old_abs != target
    if moved:
        _move_without_overwrite(old_abs, target)
    new_rel = _rel(root, target)
    rec = dict(row)
    rec.update(updates)
    rec['organized_path'] = new_rel
    rec['organized_at'] = _now()
    rec['adjusted_at'] = rec['organized_at']
    prev = list(row.get('previous_paths') or [])
    if moved and row.get('organized_path') and new_rel != row.get('organized_path'):
        prev.append(row.get('organized_path'))
    rec['previous_paths'] = prev
    try:
        append_manifest(root, rec)
    except Exception:
        if moved:
            try:
                _move_without_overwrite(target, old_abs)
            except Exception as rollback_error:  # noqa: BLE001
                raise RuntimeError('台账写入失败，且整理副本回退失败：%s' % rollback_error)
        raise
    return rec


def reclassify_document(doc_id, category, root=None):
    """手动把一份普通文档的整理副本改到固定大类下；原件不动，可撤销。"""
    root = _require_root(root)
    doc_id = str(doc_id or '').strip()
    category = str(category or '').strip()
    if category not in TYPES:
        raise ValueError('只能归到固定大类之一：' + '、'.join(TYPES))
    with _lock(root):
        row = _index(root).get(doc_id)
        if not row:
            raise ValueError('找不到这条整理记录，请刷新后重试')
        if row.get('session'):
            raise ValueError('对话整理副本由「对话记录」页管理，不能在这里改分类')
        if row.get('state') == 'done' and row.get('content_type') == category:
            return {'ok': True, 'changed': False, 'record': _public_row(row, root)}
        old_abs = _organized_abs(root, row.get('organized_path'))
        filename = os.path.basename(old_abs)
        target = _dest_path(root, category, row.get('year'), row.get('reason') or '',
                            filename, ignore=old_abs)
        updates = {
            'content_type': category,
            'state': 'done',
            'confidence': 1.0,
            'reason': '手动归类为：' + category,
            'manual': True,
            'adjust_kind': 'manual',
        }
        updates['undo'] = _next_undo(row, _undo_snapshot(row))
        rec = _move_and_record(root, row, target, updates)
        return {'ok': True, 'changed': True, 'record': _public_row(rec, root)}


def _source_hint_for(root, row):
    source = _source_abs(root, row.get('source_path') or '')
    rel = _rel(root, source) if source else ''
    parts = rel.split(os.sep) if rel else []
    ext_map = {'std': 'extlib:std', 'lit': 'extlib:lit', 'law': 'extlib:law',
               'spec': 'extlib:spec'}
    if len(parts) >= 4 and parts[0] == '外部采集' and parts[1] == 'files':
        return ext_map.get(parts[2], '')
    if '对话' in parts[:3] or any('豆包' in x for x in parts):
        return '对话记录'
    return ''


def retry_pending(doc_id, root=None):
    """只重试待确认项：重新读原件分类；能确定就移出待确认，仍不确定保持不动。"""
    root = _require_root(root)
    doc_id = str(doc_id or '').strip()
    with _lock(root):
        row = _index(root).get(doc_id)
        if not row:
            raise ValueError('找不到这条整理记录，请刷新后重试')
        if row.get('session'):
            raise ValueError('对话整理副本由「对话记录」页管理，不能在这里重试')
        if row.get('state') != 'pending':
            raise ValueError('这条已经归类完成，不需要重试')
        src = _source_abs(root, row.get('source_path') or '')
        name = os.path.basename(src)
        if not src or not os.path.isfile(src):
            raise ValueError('原件已不在原位置，无法重试（原件没有被软件删除）')
        if not is_knowledge_file(name):
            raise ValueError('不是知识中枢管理的文件类型（不整理、不复制）')
        info = classify(src, source_hint=_source_hint_for(root, row))
        category = info.get('content_type')
        conf = info.get('confidence', 0)
        if not category or conf < CONFIDENCE_MIN:
            # 仍不确定：绝不硬塞；只刷新最近一次尝试的原因与年份。
            rec = dict(row)
            rec.update({
                'year': info.get('year') or row.get('year') or '未标日期',
                'confidence': conf,
                'reason': info.get('reason') or row.get('reason') or '类型不确定',
                'adjusted_at': _now(), 'adjust_kind': 'retry',
            })
            if any(rec.get(k) != row.get(k) for k in
                   ('year', 'confidence', 'reason', 'adjusted_at', 'adjust_kind')):
                append_manifest(root, rec)
            return {'ok': True, 'changed': False, 'still_pending': True,
                    'record': _public_row(rec, root)}
        old_abs = _organized_abs(root, row.get('organized_path'))
        target = _dest_path(root, category, info.get('year'), info.get('reason') or '',
                            os.path.basename(old_abs), ignore=old_abs)
        updates = {
            'content_type': category, 'year': info.get('year') or '未标日期',
            'state': 'done', 'confidence': conf, 'reason': info.get('reason') or '',
            'manual': False, 'adjust_kind': 'retry',
        }
        updates['undo'] = _next_undo(row, _undo_snapshot(row))
        rec = _move_and_record(root, row, target, updates)
        return {'ok': True, 'changed': True, 'still_pending': False,
                'record': _public_row(rec, root)}


def retry_all_pending(root=None, limit=0):
    """批量重试待确认项；逐项独立提交，一项失败不影响其它项。"""
    root = _require_root(root)
    rows = [r for r in _index(root).values()
            if r.get('state') == 'pending' and not r.get('session')]
    rows.sort(key=lambda r: str(r.get('organized_at') or ''))
    if limit:
        rows = rows[:max(0, int(limit))]
    out = {'ok': True, 'tried': 0, 'done': 0, 'pending': 0, 'errors': 0,
           'failed': []}
    for row in rows:
        out['tried'] += 1
        try:
            r = retry_pending(row.get('doc_id'), root=root)
            if r.get('changed'):
                out['done'] += 1
            else:
                out['pending'] += 1
        except Exception as e:  # noqa: BLE001
            out['errors'] += 1
            if len(out['failed']) < 10:
                out['failed'].append({'doc_id': row.get('doc_id'),
                                      'error': str(e)[:200]})
    out['remaining'] = organization_summary(root)['pending']
    return out


def undo_document(doc_id, root=None):
    """撤销该文档最近一次手动归类/重试；文件与台账一起恢复，再写一条新台账。"""
    root = _require_root(root)
    doc_id = str(doc_id or '').strip()
    with _lock(root):
        row = _index(root).get(doc_id)
        if not row:
            raise ValueError('找不到这条整理记录，请刷新后重试')
        if row.get('session'):
            raise ValueError('对话整理副本由「对话记录」页管理，不能在这里撤销')
        stack = _undo_stack(row)
        if not stack:
            raise ValueError('这条没有可撤销的调整')
        prior = stack.pop()
        ptype = prior.get('content_type') or ''
        pstate = prior.get('state') or ('done' if ptype else 'pending')
        if pstate == 'done' and ptype not in TYPES:
            raise ValueError('上一版分类记录无效，不能撤销')
        if pstate == 'pending' and ptype:
            raise ValueError('上一版整理状态无效，不能撤销')
        target = _organized_abs(root, prior.get('organized_path'))
        old_abs = _organized_abs(root, row.get('organized_path'))
        if target != old_abs and (os.path.exists(target) or os.path.islink(target)):
            raise ValueError('原来的整理位置已有文件，无法覆盖；未执行撤销')
        updates = {
            'content_type': ptype, 'year': prior.get('year') or '未标日期',
            'confidence': prior.get('confidence', 0),
            'reason': prior.get('reason') or '',
            'state': pstate, 'manual': bool(prior.get('manual')),
            'adjust_kind': 'undo', 'undo': stack,
        }
        rec = _move_and_record(root, row, target, updates)
        return {'ok': True, 'changed': True, 'record': _public_row(rec, root)}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description='按固定大类/年份整理知识根内的原件副本')
    ap.add_argument('--root', default='')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--external', action='store_true', help='同时整理外部采集归档')
    ap.add_argument('--conversations-only', action='store_true')
    ns = ap.parse_args(argv)
    if ns.conversations_only:
        out = organize_conversations(ns.root or None)
    else:
        out = organize_tree(ns.root or None, include_external=ns.external)
    if ns.json:
        print('KBJSON' + json.dumps(out, ensure_ascii=False))
    else:
        print(out)
    return 0 if out.get('ok', True) else 1


if __name__ == '__main__':
    raise SystemExit(main())
