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
  babi    WorkBuddy / 小蜜导出的会话 md   → conv_import_xiaomi.py（KB_XIAOMI_DIR）
  dsh     DSH 会话目录 .dsh/sessions      → dsh_conv_sync.py（DSH_HOME）
  wechat  微信：没有独立归档器；消息经通道进 DSH/WorkBuddy 的会话，跟着上两条走

配置与运行状态都落在 data/conv_sync.json（不进 git 的数据目录）。
"""

from __future__ import annotations

import glob
import json
import os
import re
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
# S-604: simplified conversation-sync setup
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
    try:
        import conv_import_doubao as _doubao
        n = _doubao.count_transcripts(d)
    except Exception:
        n = len(glob.glob(os.path.join(d, '**', '*豆包*.md'), recursive=True))
    return True, n, ('找到 %d 个豆包对话文件' % n) if n else '目录在，但里面没有可识别的豆包对话'


_BABI_NAME = __import__('re').compile(r'^\d{4}-\d{2}-\d{2}#[0-9a-fA-F]{8}-p\d+\.md$')


def _wb_projects(d):
    """d 可能是 .workbuddy 本身，也可能是它的上一级。返回含 projects/ 的那个。"""
    for cand in (os.path.join(d, 'projects'), os.path.join(d, '.workbuddy', 'projects')):
        if os.path.isdir(cand):
            return cand
    return ''


def _wb_root(d):
    """规范化成真正含 projects/ 的 .workbuddy 目录（dsh_conv_sync 用 WB_HOME 直接读它）。"""
    if d and os.path.isdir(os.path.join(d, 'projects')):
        return d
    if d and os.path.isdir(os.path.join(d, '.workbuddy', 'projects')):
        return os.path.join(d, '.workbuddy')
    return d or ''


def _wb_candidates():
    """WorkBuddy 的 .workbuddy 目录可能在哪（跨 /vol* 布局与 macOS 桌面版）。"""
    out = []
    try:
        out.append(os.path.join(config.APPS_ROOT, 'workbuddy', '.workbuddy'))
        out.append(os.path.join(os.path.dirname(config.APPS_ROOT), '@appdata',
                                'workbuddy', '.workbuddy'))
    except Exception:
        pass
    out += ['/vol1/@appdata/workbuddy/.workbuddy',
            '/vol2/@appdata/workbuddy/.workbuddy',
            os.path.join(HOME, '.workbuddy'),
            os.path.join(HOME, '.workbuddy-ai')]
    return [p for p in out if p]


def _pick_wb(saved=''):
    """选一个 WorkBuddy 目录。

    同时装了老版 WorkBuddy 与新版 WorkBuddy AI 时，两边都有自己的 projects/。
    设置页的「自动找到」应落在最近有会话写入的那一边（都为空时才取第一个）；
    真正的实时监听和批量导出会同时读两边，见 wb_conv_export.wb_homes()。
    """
    if saved and _wb_projects(saved):
        return _wb_root(saved)
    best, best_mtime = '', -1.0
    first = ''
    for c in _wb_candidates():
        proj = _wb_projects(c)
        if not proj:
            continue
        root = _wb_root(c)
        if not first:
            first = root
        for p in glob.glob(os.path.join(proj, '*', '*.jsonl')):
            try:
                mt = os.path.getmtime(p)
            except OSError:
                continue
            if mt > best_mtime:
                best, best_mtime = root, mt
    return best or first or saved or ''


def _count_babi(d):
    """WorkBuddy 的会话在它自己的库里：.workbuddy/projects/<cwd>/<uuid>.jsonl。

    2026-12-13 之前这里只看 sources/workdocs/对话/xiaomi/*.md（旧机 sync-chats.cjs
    导出的分段）。新机没有那套导出，于是卡片一直显示「目录在，但里面是空的」，
    而实际上 WorkBuddy 的对话早就由 wb_conv_export.py 直接读 jsonl 进库了——
    用户看到「空的」就以为没同步。现在按真正的源来数。
    """
    if not d or not os.path.isdir(d):
        return False, 0, '目录不存在'
    proj = _wb_projects(d)
    if not proj:
        return True, 0, '目录在，但里面没有 projects/（要填 WorkBuddy 的 .workbuddy 目录）'
    files = glob.glob(os.path.join(proj, '*', '*.jsonl'))
    if files:
        return True, len(files), '找到 %d 个 WorkBuddy 会话文件（%s）' % (len(files), proj)
    return True, 0, 'projects 目录在，但里面还没有会话'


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


def _default_choice(src):
    """默认候选里有数据的优先（例如豆包导出在下载目录，而 sources 只是空壳）。

    旧实现只取第一个存在的目录，sources 永远存在，于是下载目录里真有导出文件时
    状态也一直显示「没有」。现在先挑 check() 能找到文件的目录，实在没有才退回
    第一个存在且可用的目录。
    """
    first_ok = ''
    for p in src.get('defaults') or []:
        try:
            if not p or not os.path.isdir(p):
                continue
            ok, n, _note = src['check'](p)
            if ok and n > 0:
                return p
            if ok and not first_ok:
                first_ok = p
        except Exception:
            continue
    return first_ok


# 来源的默认目录里，有些旧机路径是按 OS 写死的；运行时统一从当前用户目录判断存在性。
SOURCES = [
    {
        'key': 'doubao', 'name': '豆包', 'icon': '◈', 'color': '#4dabf7',
        'kind': 'md', 'env': 'KB_DOUBAO_DIR', 'check': _count_doubao,
        'cmd': ['conv_import_doubao.py'],
        'defaults': [config.SOURCES_DIR,
                     os.path.join(config.SOURCES_DIR, '对话'),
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
        'kind': 'wb', 'env': 'WB_HOME', 'check': _count_babi,
        'cmd': ['conv_babi_sync.py'],
        'defaults': _wb_candidates(),
        'desc': '只读取这台电脑的 WorkBuddy 本地会话（.workbuddy/projects/*.jsonl）；其他电脑和手机云端的记录不会自动出现在这里',
        'steps': [
            '只读取这台电脑的 WorkBuddy 本地会话（.workbuddy/projects/*.jsonl）',
            '其他电脑的本地记录不会自动同步：在那台电脑上用 WorkBuddy「设置 → 数据与安全 → 电脑数据迁移」导入这台电脑后，再点「立即同步」',
            '手机上的云电脑任务与本机记录是分开的；旧电脑已不可用时官方也无法找回它上面的本地任务',
        ],
        'help': '官方说明：只有云电脑任务跨设备；这台电脑任务保存在本机，手机只能查看云电脑任务或连接某台已授权的电脑。旧机的 md 分段仍在 sources/workdocs/对话/xiaomi 里时会被顺带导入。',
        'extra': 'wb',
    },
    {
        'key': 'dsh', 'name': 'DSH', 'icon': '✦', 'color': '#86cfae',
        'kind': 'dsh', 'env': 'DSH_HOME', 'check': _count_dsh,
        'cmd': ['dsh_conv_sync.py', '--quiet', '--force'],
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
        'desc': '个人微信聊天记录暂不支持自动同步；渠道里的微信只是聊天机器人',
        'steps': [
            '「系统设置 → 渠道 → 微信」是连接机器人，收到的只是发给机器人的消息',
            '它不会读取你的个人微信聊天记录，也不是微信消息同步',
        ],
        'help': '个人微信没有可用的官方历史消息同步接口；不要把机器人登录当成微信聊天记录同步。',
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


def _sync_lock_busy():
    """探测 dsh_conv_sync 的单实例锁（cron 进程不在 _PROCS 里，必须看文件锁）。"""
    try:
        path = os.path.join(config.DATA_DIR, '.dsh_conv_sync.lock')
        os.makedirs(config.DATA_DIR, exist_ok=True)
        fh = open(path, 'a+', encoding='utf-8')
        try:
            if not ru.lock_fd(fh.fileno()):
                return True
            ru.unlock_fd(fh.fileno())
        finally:
            fh.close()
        return False
    except Exception:
        return False


def _auto_info():
    """设置页的自动同步开关/间隔 + 最近一次成功（给前端说真话用）。"""
    try:
        import config_manager as cm
        enabled = bool(cm.get('conversation.auto_sync', True))
        interval = int(cm.get('conversation.sync_interval_min', 30) or 30)
    except Exception:
        enabled, interval = True, 30
    interval = max(1, min(interval, 1440))
    st = ru.read_json(os.path.join(config.DATA_DIR, 'conv_auto_state.json'), {}) or {}
    return {'enabled': enabled, 'interval_min': interval,
            'last_run': st.get('last_run'), 'last_attempt': st.get('last_attempt'),
            'last_ok': st.get('last_ok'), 'upstream': 'dsh_conv_sync.py'}


def _run_env_for(cfg):
    env = dict(os.environ)
    env['HF_HUB_OFFLINE'] = '1'
    env.setdefault('PYTHONUNBUFFERED', '1')
    for key, envname in (('doubao', 'KB_DOUBAO_DIR'), ('babi', 'WB_HOME'), ('dsh', 'DSH_HOME')):
        raw = str((cfg.get(key) or {}).get('dir') or '').strip()
        if not raw:
            continue
        p = os.path.abspath(os.path.expanduser(raw))
        if key == 'babi':
            p = _wb_root(p)
        if os.path.isdir(p):
            env[envname] = p
    return env


def _data_updated():
    """对话归档最新一条数据的落盘时间（与状态文件独立的事实口径）。"""
    try:
        files = glob.glob(os.path.join(config.CONV_DIR, '*.json'))
        if not files:
            return ''
        mt = max(os.path.getmtime(f) for f in files)
        return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(mt))
    except OSError:
        return ''


def status():
    cfg = _load()
    counts = _archived_counts()
    runs = cfg.get('_run') or {}
    out = []
    for src in SOURCES:
        k = src['key']
        saved = (cfg.get(k) or {}).get('dir') or ''
        used = _pick_wb(saved) if src['kind'] == 'wb' else (saved or _default_choice(src))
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
            if k == 'dsh':
                try:
                    import remote_sources as _rs
                    extra = 0
                    for home in _rs.staged_homes('dsh'):
                        extra += len(glob.glob(os.path.join(
                            home, 'sessions', '*', 'session-*', 'session.v4.jsonl.zstd')))
                    if extra:
                        n = (n or 0) + extra
                        ok = True
                        note = ((note + ' + ') if note else '') + '跨设备 %d 个会话' % extra
                except Exception:
                    pass
            if k == 'babi' and not saved:
                try:
                    import wb_conv_export as _wbx
                    homes = _wbx.wb_homes()
                    n = sum(len(glob.glob(os.path.join(h, 'projects', '*', '*.jsonl')))
                            for h in homes)
                    if homes:
                        ok = True
                        note = ('找到这台电脑 %d 个 WorkBuddy 会话文件（%s）'
                                % (n, '、'.join(homes)))
                except Exception:
                    pass
            item.update(files=n, note=note,
                        state='missing' if not ok else ('ready' if n else 'empty'))
        r = runs.get(k) or {}
        item.update(last_run=r.get('at'), last_ok=r.get('ok'), last_msg=r.get('msg'))
        out.append(item)
    try:
        import wb_live_sync as _wbl
        live = _wbl.status()
    except Exception:
        live = {'enabled': False, 'running': False, 'pending': False,
                'error': 'WorkBuddy 实时同步模块不可用'}
    try:
        import wb_conv_export as _wbx
        wb_source_choice = _wbx.workbuddy_candidates()
    except Exception as e:  # noqa: BLE001
        wb_source_choice = {'ok': False, 'error': str(e), 'candidates': [], 'selected': []}
    try:
        import remote_sources as _rs
        remote_info = _rs.public_status()
    except Exception as e:  # noqa: BLE001
        remote_info = {'ok': False, 'error': str(e), 'sources': []}
    try:
        state_file = os.path.relpath(STATE, BASE)
    except ValueError:          # Windows 上程序与数据根不在同一盘符
        state_file = STATE
    return {'ok': True, 'sources': out, 'now': time.strftime('%Y-%m-%d %H:%M:%S'),
            'now_run': runs.get('now'), 'data_updated': _data_updated(),
            'auto': _auto_info(),
            'workbuddy_live': live,
            'workbuddy_sources': wb_source_choice,
            'remote_sources': remote_info,
            'state_file': state_file}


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
    if '[skip]' in (out or ''):
        ok = False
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
        return {'ok': False, 'error': '个人微信聊天记录暂不支持同步；渠道里的微信只是聊天机器人，不会读取你的微信消息'}
    if _is_running(key):
        return {'ok': True, 'running': True, 'msg': '正在同步，别重复点'}
    if src['key'] == 'dsh' and _sync_lock_busy():
        return {'ok': False, 'busy': True,
                'error': '另一轮同步正在跑（多半是自动同步），等它结束后再点'}
    cfg = _load()
    saved = (cfg.get(key) or {}).get('dir') or ''
    used = _pick_wb(saved) if src['kind'] == 'wb' else (saved or _default_choice(src))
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
    """「对话记录」页那个一键同步：DSH 会话 + 总线 + WorkBuddy 导出 + 切块入库，一轮做完。

    豆包已经应用内登录时，顺手在后台起一轮豆包同步（不阻塞这里的长耗时）。

    为什么不逐个来源跑：四步共用一次模型加载（一次 3~5 秒），分开点要加载 4 次，
    还各自抢向量库写锁。用户点一下等 6~20 秒，全部跟上。
    """
    if _is_running('now'):
        return {'ok': True, 'running': True, 'msg': '正在同步，别重复点'}
    try:
        import doubao_sync as _dbs
        if _dbs.connected():
            _dbs.start_sync('all')
    except Exception:
        pass
    if _sync_lock_busy():
        return {'ok': False, 'busy': True,
                'error': '另一轮同步正在跑（多半是自动同步），等它结束后再点'}
    env = _run_env_for(_load())
    t0 = time.time()
    try:
        p = subprocess.Popen([PY, 'dsh_conv_sync.py', '--force'], cwd=BASE, env=env,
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
    if p.returncode == 2 or '[skip]' in (out or ''):
        return {'ok': False, 'busy': True,
                'error': '另一轮同步正在跑，本次没有执行'}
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
    secs = round(time.time() - t0, 1)
    with _LOCK:
        cfg = _load()
        cfg.setdefault('_run', {})['now'] = {
            'at': at, 'ok': ok, 'rc': p.returncode,
            'msg': _log_tail(out) or ('完成' if ok else '失败（无输出）'),
            'new': new, 'chunks': chunks, 'secs': secs, 'auto': False,
        }
        _save(cfg)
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
    @bp.route('/api/conv/remote_sources', methods=['GET', 'POST'])
    def api_conv_remote_sources():
        """S-623 跨设备来源：挂载目录/SSH 只读拉取 WorkBuddy、DSH。"""
        try:
            import remote_sources as rs
            if request.method == 'POST':
                d = request.get_json(silent=True) or {}
                if d.get('action') == 'delete':
                    rs.upsert_source(delete_id=str(d.get('id') or ''))
                else:
                    rs.upsert_source(source=d.get('source') or {})
            return jsonify(rs.public_status())
        except Exception as e:  # noqa: BLE001
            return jsonify({'ok': False, 'error': str(e)[:400]}), 400

    @bp.route('/api/conv/remote_sources/sync', methods=['POST'])
    def api_conv_remote_sources_sync():
        try:
            import remote_sources as rs
            d = request.get_json(silent=True) or {}
            ids = d.get('ids') if isinstance(d.get('ids'), list) else None
            r = rs.sync_all(ids=ids)
            return jsonify({**rs.public_status(), 'sync': r})
        except Exception as e:  # noqa: BLE001
            return jsonify({'ok': False, 'error': str(e)[:400]}), 400

    @bp.route('/api/conv/sync/workbuddy_sources', methods=['GET', 'POST'])
    def api_conv_workbuddy_sources():
        """S-620：安装后/设置页选择本机 WorkBuddy 版本与数据根（只读本机，不接云端）。"""
        try:
            import wb_conv_export as wbx
            if request.method == 'POST':
                d = request.get_json(silent=True) or {}
                paths = d.get('paths')
                if paths is None:
                    paths = d.get('homes')
                if not isinstance(paths, list):
                    return jsonify({'ok': False, 'error': 'paths 必须是目录列表'}), 400
                wbx.save_workbuddy_selection(paths)
            return jsonify(wbx.workbuddy_candidates())
        except Exception as e:  # noqa: BLE001
            return jsonify({'ok': False, 'error': str(e)[:300]}), 400

    @bp.route('/api/conv/session_meta', methods=['GET', 'POST'])
    def api_conv_session_meta():
        """S-622：给同步后的会话改显示名/加备注，只改知识中枢显示。"""
        try:
            import conv_labels
            if request.method == 'POST':
                d = request.get_json(silent=True) or {}
                rec = conv_labels.save_entry(
                    d.get('origin_id'), d.get('session'),
                    display_name=d.get('display_name') or '',
                    note=d.get('note') or '')
                org = {}
                root = getattr(config, 'KNOWLEDGE_ROOT', '') or ''
                if root:
                    try:
                        import organizer
                        org = organizer.organize_conversations(root=root)
                    except Exception as e:  # noqa: BLE001
                        org = {'ok': False, 'error': str(e)[:200]}
                return jsonify({'ok': True, 'item': rec, 'organize': org})
            rec = conv_labels.get(request.args.get('origin_id') or '',
                                  request.args.get('session') or '')
            return jsonify({'ok': True, 'item': rec})
        except ValueError as e:
            return jsonify({'ok': False, 'error': str(e)[:300]}), 400
        except Exception as e:  # noqa: BLE001
            ru.log.exception('会话改名/备注失败')
            return jsonify({'ok': False, 'error': str(e)[:300]}), 500

    @bp.route('/api/conv/sync/status')
    def api_conv_sync_status():
        try:
            d = status()
            d['wb_files'] = _wb_files_status()
            try:
                import doubao_sync as _dbs
                d['doubao_app'] = _dbs.public_status()
            except Exception:
                d['doubao_app'] = {'ok': False, 'error': '豆包应用内同步模块不可用'}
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
        cands.sort(key=lambda c: (1 if c.get('ok') else 0, c.get('files') or 0), reverse=True)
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
        if not path and src['kind'] != 'wb':
            ok, n, note = src['check'](_default_choice(src))
        return jsonify({'ok': True, 'key': key, 'dir': path, 'files': n,
                        'state': 'ready' if ok and n else ('empty' if ok else 'missing'),
                        'note': note})

    @bp.route('/api/conv/sync/import_doubao', methods=['POST'])
    def api_conv_sync_import_doubao():
        """用户从豆包 App 导出的聊天记录：直接选文件，不用找目录、不用填路径。"""
        files = request.files.getlist('files') or []
        if not files:
            return jsonify({'ok': False, 'error': '没有收到文件。请先在豆包 App 导出聊天记录，再选择导出的 .md 文件。'}), 400
        dest = os.path.join(config.SOURCES_DIR, '对话', '豆包导入')
        try:
            os.makedirs(dest, exist_ok=True)
        except OSError as exc:
            return jsonify({'ok': False, 'error': '创建导入目录失败：%s' % exc}), 500
        saved, skipped = [], []
        for fs in files:
            raw = os.path.basename(str(fs.filename or '').replace('\\', '/')).strip()
            if not raw or raw in ('.', '..') or not raw.lower().endswith(('.md', '.markdown')):
                skipped.append(raw or '（未命名文件）')
                continue
            name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', raw).strip().strip('.')
            if not name:
                skipped.append(raw)
                continue
            if '豆包' not in name:
                name = '豆包-' + name
            if len(name) > 160:
                stem, ext = os.path.splitext(name)
                name = stem[:160 - len(ext)] + ext
            tmp = os.path.join(dest, '.%s.uploading-%d-%d' % (name, os.getpid(), threading.get_ident()))
            final = os.path.join(dest, name)
            try:
                fs.save(tmp)
                if os.path.getsize(tmp) > 200 * 1024 * 1024:
                    raise ValueError('文件超过 200MB，暂不支持')
                os.replace(tmp, final)
                saved.append(name)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                skipped.append(raw or name)
        if not saved:
            return jsonify({'ok': False, 'error': '没有可导入的 .md 聊天记录文件；请选择豆包导出的 Markdown 文件。'}), 400
        with _LOCK:
            cfg = _load()
            item = cfg.setdefault('doubao', {})
            item['dir'] = dest
            item['saved_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
            _save(cfg)
        # 保存完直接同步全部：用户选完文件就看到「已导入并同步」，不用再找路径。
        sync = run_now()
        msg = '已导入 %d 个豆包文件' % len(saved)
        if skipped:
            msg += '（跳过 %d 个非 Markdown/超限文件）' % len(skipped)
        if sync.get('ok'):
            msg += '并同步完成：' + (sync.get('msg') or '完成')
        else:
            msg += '；自动同步未完成：' + (sync.get('error') or sync.get('msg') or '请点「立即同步全部」再试')
        return jsonify({'ok': True, 'saved': saved, 'skipped': skipped,
                        'msg': msg, 'sync': sync})

    @bp.route('/api/conv/sync/now', methods=['POST'])
    def api_conv_sync_now():
        r = run_now()
        code = 200 if r.get('ok') else (409 if r.get('busy') else 500)
        return jsonify(r), code

    @bp.route('/api/conv/sync/run', methods=['POST'])
    def api_conv_sync_run():
        d = request.get_json(silent=True) or {}
        key = str(d.get('key') or '').strip()
        if key == 'wb_files':
            return jsonify(run_wb_files())
        r = run_source(key)
        code = 200 if r.get('ok') else (409 if r.get('busy') else 400)
        return jsonify(r), code


def register(app):
    if bp is None:
        return
    app.register_blueprint(bp)
    try:
        import doubao_sync as _dbs
        _dbs.register(app)
    except Exception:
        ru.log.warning('豆包应用内同步路由注册失败（其它对话来源不受影响）', exc_info=True)
