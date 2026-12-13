#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""conv_sync.py — 「对话记录同步」的配置 / 自动探测 / 状态 / 一键执行。

为什么有它（2026-12-12 用户原话）
--------------------------------
「每次配置这个还是挺麻烦的，让智能体搞半天。昨天晚上搞了半晚上，就是这台新机器才搞定。」
「至少让用户知道要按哪些步骤、哪些配置，然后能搞定这件事。」

在此之前，对话同步是「SSH 进去改脚本里的路径、再手动跑 python」——用户看不到自己缺哪一步。
现在把三件事收进系统设置 → 09 对话记录同步：

  ① 每个来源的数据在哪：自动探测常见位置，也可以手填，填完保存；
  ② 每个来源同步了没有：文件数、已归档条数、最后同步时间、上次导入结果；
  ③ 每个来源要怎么配：三步说明 + 一个「立即同步」按钮。

来源与各自的入口（都不改原有导入逻辑，只把目录变成可配置）
--------------------------------------------------------
  doubao  豆包 App 导出的 Markdown        → conv_import_doubao.py（KB_DOUBAO_DIR）
  babi    WorkBuddy 本机会话（2.176）     → conv_babi_sync.py（WB_HOME；内部先跑
                                            wb_conv_export.py，旧版 md 仍在时再跑
                                            conv_import_xiaomi.py，幂等）
  dsh     DSH 会话目录 .dsh/sessions      → dsh_conv_sync.py（DSH_HOME）
  wechat  微信：没有独立归档器；消息经通道进 DSH/WorkBuddy 的会话，跟着上两条走

配置与运行状态都落在 data/conv_sync.json（不进 git 的数据目录）。
"""

from __future__ import annotations

import glob
import json
import re
import os
import subprocess
import sys
import threading
import time

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import config          # noqa: E402
import rag_utils as ru  # noqa: E402

try:
    from flask import Blueprint, jsonify, request
except Exception:      # pragma: no cover - flask 一定在
    Blueprint = None

DATA_DIR = config.DATA_DIR
STATE = os.path.join(DATA_DIR, 'conv_sync.json')
PY = os.path.join(BASE, 'venv', 'bin', 'python')
if not os.path.exists(PY):
    PY = sys.executable
HOME = os.path.expanduser('~')

_LOCK = threading.Lock()
_PROCS = {}            # key -> {'p': Popen, 'start': ts, 'lines': []}

bp = Blueprint('conv_sync', __name__)


# ────────────────────────── 状态文件 ──────────────────────────
def _load():
    raw = ru.read_json(STATE, None)
    return raw if isinstance(raw, dict) else {}


def _save(cfg):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        ru.write_json(STATE, cfg)
    except Exception:
        ru.log.exception('conv_sync 状态写盘失败')


# ────────────────────────── 各来源的探测与计数 ──────────────────────────
def _count_doubao(d):
    if not d or not os.path.isdir(d):
        return False, 0, '目录不存在'
    n = len(glob.glob(os.path.join(d, '**', '*豆包*.md'), recursive=True))
    return True, n, ('找到 %d 个豆包导出文件' % n) if n else '目录在，但里面没有「*豆包*.md」'


_BABI_NAME = re.compile(r'^\d{4}-\d{2}-\d{2}#[0-9a-fA-F]{8}-p\d+\.md$')


def _count_babi(d):
    if not d or not os.path.isdir(d):
        return False, 0, '目录不存在'
    files = glob.glob(os.path.join(d, '*.md'))
    n = sum(1 for f in files if _BABI_NAME.match(os.path.basename(f)))
    if n:
        return True, n, '找到 %d 个 WorkBuddy 会话分段' % n
    if files:
        return True, 0, '目录里有 %d 个 md，但都不像 WorkBuddy 导出（应为 YYYY-MM-DD#xxxxxxxx-pNNN.md）' % len(files)
    return True, 0, '目录在，但里面是空的'


def _wb_candidates():
    """WorkBuddy 的 .workbuddy 目录可能在哪。

    1.4 的布局是数据卷 /vol1、代码在 /vol2，所以不能只看 APPS_ROOT。
    """
    out = []
    try:
        out.append(os.path.join(config.APPS_ROOT, 'workbuddy', '.workbuddy'))
        out.append(os.path.join(os.path.dirname(config.APPS_ROOT), '@appdata',
                                'workbuddy', '.workbuddy'))
    except Exception:
        pass
    out += ['/vol1/@appdata/workbuddy/.workbuddy',
            '/vol2/@appdata/workbuddy/.workbuddy',
            os.path.join(HOME, '.workbuddy')]
    return [p for p in out if p]


def _wb_projects(d):
    """给定目录 → 真正的 projects 目录；不是就不再猜。"""
    if not d or not os.path.isdir(d):
        return ''
    p = os.path.join(d, 'projects')
    if os.path.isdir(p):
        return p
    return d if glob.glob(os.path.join(d, '*', '*.jsonl')) else ''


def _pick_wb(saved=''):
    if saved and _wb_projects(saved):
        return saved
    for c in _wb_candidates():
        if _wb_projects(c):
            return c
    return saved or ''


def _count_wb(d):
    """WorkBuddy 本机会话：<home>/projects/<cwd-slug>/<uuid>.jsonl。

    2026-12-13 的坑：这里原来查的是旧版导出的 md 目录，WorkBuddy 2.176 之后那个
    目录本来就该是空的 —— 页面于是显示「目录在，但里面是空的」，点同步导 0 条。
    真正的会话在 projects/*.jsonl 里，由 wb_conv_export.py 直接落库。
    """
    proj = _wb_projects(d)
    if not proj:
        return False, 0, '没找到 WorkBuddy 的 .workbuddy/projects（可用 WB_HOME 指定）'
    files = glob.glob(os.path.join(proj, '*', '*.jsonl'))
    if not files:
        return True, 0, '会话目录在（%s），但还没有 .jsonl（WorkBuddy 没用过就是这样）' % proj
    newest = max(files, key=os.path.getmtime)
    return (True, len(files),
            '找到 %d 个会话记录，最新 %s（%s）'
            % (len(files), os.path.basename(newest)[:8],
               time.strftime('%m-%d %H:%M', time.localtime(os.path.getmtime(newest)))))


def _count_dsh(d):
    """DSH 的会话不是平铺的 json：sessions/<工作区>/session-<id>/session.v4.jsonl.zstd
    （dsh_conv_sync.py 也是按这个层级读的）。按会话目录数，而不是 sessions/*.json。"""
    if not d or not os.path.isdir(d):
        return False, 0, '目录不存在'
    for cand in (d, os.path.join(d, '.dsh')):
        sess = os.path.join(cand, 'sessions')
        if os.path.isdir(sess):
            n = len(glob.glob(os.path.join(sess, '*', 'session-*', 'session.v4.jsonl.zstd')))
            if not n:
                n = len([x for x in os.listdir(sess) if os.path.isdir(os.path.join(sess, x))])
            return True, n, '会话目录 %s（%d 个会话）' % (sess, n)
    return False, 0, '这个目录下没有 sessions/'


def _first_existing(paths):
    for p in paths:
        try:
            if p and os.path.isdir(p):
                return p
        except Exception:
            continue
    return ''


SOURCES = [
    {
        'key': 'doubao', 'name': '豆包', 'icon': '◈', 'color': '#4dabf7',
        'kind': 'md', 'env': 'KB_DOUBAO_DIR', 'check': _count_doubao,
        'cmd': ['conv_import_doubao.py'],
        'defaults': [os.path.join(BASE, 'sources'),
                     os.path.join(BASE, 'sources', '对话'),
                     os.path.join(HOME, 'Downloads')],
        'desc': '豆包 App 导出的 Markdown 会话包（一次导出按月切文件）',
        'steps': [
            '豆包 App → 我的 → 设置 → 数据与隐私 → 导出数据（选「对话记录」，格式 Markdown）',
            '把导出的 .md 文件放进下面的目录（或直接把文件夹路径填进来，支持子目录）',
            '点「立即同步」：导入是幂等的，重复点不会重复计数',
        ],
        'help': '导出文件里必须有「会话 ID: 数字」这一行，否则会被当成非对话跳过。',
    },
    {
        'key': 'babi', 'name': 'WorkBuddy（巴比 / 小蜜）', 'icon': '◐', 'color': '#ffd43b',
        'kind': 'wb', 'env': 'WB_HOME', 'check': _count_wb,
        'cmd': ['conv_babi_sync.py'],
        'defaults': _wb_candidates(),
        'desc': 'WorkBuddy 本机会话（projects/*.jsonl，2.176 起；旧版 md 导出仍会顺带导入）',
        'steps': [
            '确认 WorkBuddy 装在这台机器上，并把它的 .workbuddy 目录填进下面（自动探测一般能中）',
            '点「立即同步」：先导本机会话（wb_conv_export.py），旧版 md 还在就一并导入',
            'DSH 那条每 3 分钟会顺带导一次（不用等 cron 的 10 分钟），这里手动点一下是补漏',
        ],
        'help': '找不到会话时看 WB_HOME 指向的目录里有没有 projects/*.jsonl；'
                '旧版 md 必须叫 2026-12-08#69b264e2-p009.md 这种名字才会被导入。',
        'extra': 'wb',
    },
    {
        'key': 'dsh', 'name': 'DSH', 'icon': '✦', 'color': '#86cfae',
        'kind': 'dsh', 'env': 'DSH_HOME', 'check': _count_dsh,
        'cmd': ['dsh_conv_sync.py', '--quiet'],
        'defaults': [os.path.join(config.DSH_HOME, '.dsh'),
                     os.path.join(HOME, '.dsh')],
        'desc': 'DSH 智能体自己的会话（含它与 WorkBuddy 的总线消息）',
        'steps': [
            '确认 DSH 装在哪：默认 <DSH 根>/.dsh/sessions 是它的会话目录',
            '把 .dsh 目录填进来（不是 sessions 本身）；探测按钮会自己找',
            '点「立即同步」：它会增量落盘并入库，活跃会话只重嵌最后一块',
        ],
        'help': 'DSH 升级或换目录后路径会变，重新点一次「自动探测」即可。',
    },
    {
        'key': 'wechat', 'name': '微信', 'icon': '◍', 'color': '#63e6be',
        'kind': 'channel',
        'desc': '微信不单独归档：消息经通道转给 DSH / WorkBuddy，落在它们的会话里',
        'steps': [
            '先在「08 移动端配置」里把微信扫码配对连上',
            '微信里跟助手聊：消息进入该助手的会话，随后由 DSH / WorkBuddy 两条同步带进来',
            '想确认是否通了：看下面两个来源的「已归档」条数在涨',
        ],
        'help': '微信通道只做消息收发，不直接写 conversations/，所以这里没有「立即同步」。',
    },
]

_BY_KEY = {s['key']: s for s in SOURCES}


# ────────────────────────── 状态 ──────────────────────────
def _archived_counts():
    try:
        import conv_sources
        return {s.get('key'): int(s.get('count') or 0)
                for s in conv_sources.summarize().get('sources', [])}
    except Exception:
        ru.log.exception('统计对话来源失败')
        return {}


def _is_running(key):
    p = _PROCS.get(key)
    return bool(p and p.get('p') and p['p'].poll() is None)


def status():
    cfg = _load()
    counts = _archived_counts()
    runs = cfg.get('_run') or {}
    out = []
    for src in SOURCES:
        k = src['key']
        saved = (cfg.get(k) or {}).get('dir') or ''
        if src['kind'] == 'wb':
            used = _pick_wb(saved)
        else:
            used = saved or _first_existing(src.get('defaults') or [])
        item = {
            'key': k, 'name': src['name'], 'icon': src['icon'], 'color': src['color'],
            'desc': src['desc'], 'steps': src['steps'], 'help': src.get('help') or '',
            'kind': src['kind'], 'dir': saved, 'used': used, 'custom': bool(saved),
            'defaults': [p for p in (src.get('defaults') or []) if p],
            'archived': counts.get(k, 0), 'running': _is_running(k),
            'extra': src.get('extra') or '',
        }
        if src['kind'] == 'channel':
            item.update(state='channel', files=None, note=src['desc'])
        else:
            ok, n, note = src['check'](used)
            item.update(files=n, note=note,
                        state='missing' if not ok else ('ready' if n else 'empty'))
        r = runs.get(k) or {}
        item.update(last_run=r.get('at'), last_ok=r.get('ok'), last_msg=r.get('msg'))
        out.append(item)
    return {'ok': True, 'sources': out, 'now': time.strftime('%Y-%m-%d %H:%M:%S'),
            'now_run': runs.get('now'),
            'state_file': os.path.relpath(STATE, BASE)}


# ────────────────────────── 执行 ──────────────────────────
def _log_tail(text, n=3):
    lines = [l.strip() for l in (text or '').splitlines() if l.strip()]
    return ' | '.join(lines[-n:])[:300]


def _watch(key, p):
    try:
        out = p.communicate(timeout=1800)[0] or ''
    except Exception:
        try:
            p.kill()
        except Exception:
            pass
        out = ''
    ok = (p.returncode == 0)
    with _LOCK:
        cfg = _load()
        cfg.setdefault('_run', {})[key] = {
            'at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'ok': ok,
            'rc': p.returncode,
            'msg': _log_tail(out) or ('完成' if ok else '失败（无输出）'),
        }
        _save(cfg)
        _PROCS.pop(key, None)


def run_source(key, wait=False):
    src = _BY_KEY.get(key)
    if not src:
        return {'ok': False, 'error': '未知来源'}
    if src['kind'] == 'channel':
        return {'ok': False, 'error': '微信没有独立导入器：先配对通道，它会跟着 DSH / WorkBuddy 的会话进来'}
    if _is_running(key):
        return {'ok': True, 'running': True, 'msg': '正在同步，别重复点'}
    cfg = _load()
    saved = (cfg.get(key) or {}).get('dir') or ''
    used = _pick_wb(saved) if src['kind'] == 'wb' else (saved or _first_existing(src.get('defaults') or []))
    ok, n, note = src['check'](used)
    if not ok:
        return {'ok': False, 'error': note}
    env = dict(os.environ)
    env['HF_HUB_OFFLINE'] = '1'
    env.setdefault('PYTHONUNBUFFERED', '1')
    if src.get('env'):
        env[src['env']] = used
    try:
        p = subprocess.Popen([PY] + src['cmd'], cwd=BASE, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except Exception as e:
        return {'ok': False, 'error': '启动失败：%s' % e}
    _PROCS[key] = {'p': p, 'start': time.time(), 'dir': used}
    threading.Thread(target=_watch, args=(key, p), daemon=True).start()
    if wait:
        try:
            p.wait(timeout=300)
        except Exception:
            pass
    return {'ok': True, 'running': True, 'dir': used, 'msg': '已开始同步：%s' % os.path.basename(used or '')}


def run_now():
    """「对话记录」页那个一键同步：DSH 会话 + 总线 + 巴比导出 + 切块入库，一轮做完。

    为什么不逐个来源跑：四步共用一次模型加载（一次 3~5 秒），分开点要加载 4 次，
    还各自抢向量库写锁。用户点一下等 6~20 秒，全部跟上。
    """
    if _is_running('now'):
        return {'ok': True, 'running': True, 'msg': '正在同步，别重复点'}
    env = dict(os.environ)
    env['HF_HUB_OFFLINE'] = '1'
    env.setdefault('PYTHONUNBUFFERED', '1')
    t0 = time.time()
    try:
        p = subprocess.Popen([PY, 'dsh_conv_sync.py'], cwd=BASE, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except Exception as e:
        return {'ok': False, 'error': '启动失败：%s' % e}
    _PROCS['now'] = {'p': p, 'start': t0}
    try:
        out = p.communicate(timeout=900)[0] or ''
    except subprocess.TimeoutExpired:
        try:
            p.kill()
        except Exception:
            pass
        _PROCS.pop('now', None)
        return {'ok': False, 'error': '同步超过 15 分钟还没完，看 logs/ 里最后一次输出'}
    _PROCS.pop('now', None)
    ok = (p.returncode == 0)
    new = 0
    m = re.search(r'新消息\s*(\d+)', out)
    if m:
        new = int(m.group(1))
    chunks = 0
    m2 = re.search(r'已入库块\s*(\d+)', out)
    if m2:
        chunks = int(m2.group(1))
    at = time.strftime('%Y-%m-%d %H:%M:%S')
    with _LOCK:
        cfg = _load()
        cfg.setdefault('_run', {})['now'] = {
            'at': at, 'ok': ok, 'rc': p.returncode,
            'msg': _log_tail(out) or ('完成' if ok else '失败（无输出）'),
        }
        _save(cfg)
    secs = round(time.time() - t0, 1)
    return {'ok': ok, 'at': at, 'new': new, 'chunks': chunks, 'secs': secs,
            'msg': ('同步完成：新增 %d 条消息，索引共 %d 块（%.1fs）' % (new, chunks, secs))
                   if ok else ('同步失败：' + _log_tail(out))}


# 附件同步（WorkBuddy 会话里产生的 PPT/PDF/图片）
def run_wb_files():
    if _is_running('wb_files'):
        return {'ok': True, 'running': True, 'msg': '附件同步正在进行'}
    env = dict(os.environ)
    env['HF_HUB_OFFLINE'] = '1'
    p = subprocess.Popen([PY, 'wb_files_sync.py'], cwd=BASE, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    _PROCS['wb_files'] = {'p': p, 'start': time.time()}
    threading.Thread(target=_watch, args=('wb_files', p), daemon=True).start()
    return {'ok': True, 'running': True, 'msg': '附件同步已开始'}


def _wb_files_status():
    idx = os.path.join(DATA_DIR, 'conv_xiaomi_files.json')
    try:
        st = os.stat(idx)
        n = 0
        try:
            data = ru.read_json(idx, None)
            if isinstance(data, dict):
                n = len(data.get('files') or data.get('items') or [])
        except Exception:
            pass
        return {'ok': True, 'count': n,
                'at': time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime)),
                'running': _is_running('wb_files')}
    except OSError:
        return {'ok': False, 'count': 0, 'at': None, 'running': _is_running('wb_files')}


# ────────────────────────── 路由 ──────────────────────────
if bp is not None:
    @bp.route('/api/conv/sync/status')
    def api_conv_sync_status():
        try:
            d = status()
            d['wb_files'] = _wb_files_status()
            return jsonify(d)
        except Exception as e:
            ru.log.exception('conv_sync status 失败')
            return jsonify({'ok': False, 'error': str(e)[:200]}), 500

    @bp.route('/api/conv/sync/detect', methods=['POST'])
    def api_conv_sync_detect():
        d = request.get_json(silent=True) or {}
        key = str(d.get('key') or '').strip()
        src = _BY_KEY.get(key)
        if not src:
            return jsonify({'ok': False, 'error': '未知来源'}), 400
        cands = []
        for p in (src.get('defaults') or []):
            try:
                if os.path.isdir(p):
                    ok, n, note = src['check'](p)
                    cands.append({'dir': p, 'ok': ok, 'files': n, 'note': note})
            except Exception:
                continue
        best = cands[0] if cands else None
        return jsonify({'ok': True, 'key': key, 'found': bool(cands),
                        'candidates': cands, 'best': best})

    @bp.route('/api/conv/sync/save', methods=['POST'])
    def api_conv_sync_save():
        d = request.get_json(silent=True) or {}
        key = str(d.get('key') or '').strip()
        src = _BY_KEY.get(key)
        if not src:
            return jsonify({'ok': False, 'error': '未知来源'}), 400
        path = str(d.get('dir') or '').strip()
        if path:
            path = os.path.expanduser(path)
            if not os.path.isdir(path):
                return jsonify({'ok': False, 'error': '目录不存在：%s' % path}), 400
        with _LOCK:
            cfg = _load()
            item = cfg.setdefault(key, {})
            item['dir'] = path
            item['saved_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
            _save(cfg)
        ok, n, note = src['check'](path or _first_existing(src['defaults']))
        return jsonify({'ok': True, 'key': key, 'dir': path, 'files': n,
                        'state': 'ready' if ok and n else ('empty' if ok else 'missing'),
                        'note': note})

    @bp.route('/api/conv/sync/now', methods=['POST'])
    def api_conv_sync_now():
        r = run_now()
        return jsonify(r), (200 if r.get('ok') else 500)

    @bp.route('/api/conv/sync/run', methods=['POST'])
    def api_conv_sync_run():
        d = request.get_json(silent=True) or {}
        key = str(d.get('key') or '').strip()
        if key == 'wb_files':
            return jsonify(run_wb_files())
        r = run_source(key)
        return jsonify(r), (200 if r.get('ok') else 400)


def register(app):
    if bp is None:
        return
    app.register_blueprint(bp)
