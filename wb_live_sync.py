#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wb_live_sync.py — WorkBuddy 对话的实时增量同步（应用内线程）。

为什么有它
----------
WorkBuddy 的对话文件会在每轮对话中持续追加。以前 Mac 上没有定时器，只在用户
点「立即同步全部」时才会读取，碰到“刚跟 WorkBuddy 聊完，知识中枢里还没有”的
情况只能等下一次手动同步。这个模块在知识中枢 app 进程里起一个轻量线程，轮询
本机 WorkBuddy 的 projects/*.jsonl，发现内容变化并稳定下来后，调用现有的
dsh_conv_sync.py（仅 WorkBuddy）完成导出 + 入库；应用关闭线程自动退出，不新开
端口、不新开常驻服务。

边界
----
- 同时发现 ~/.workbuddy（老版 WorkBuddy）与 ~/.workbuddy-ai（新版 WorkBuddy AI）；
  自定义 WB_HOME（设置页「高级」）时只读指定目录。
- 只同步 WorkBuddy 本机 projects/*.jsonl；不抓私有接口、不碰云端/其他电脑。
- 2 秒轮询、1.5 秒防抖（可用 KB_WORKBUDDY_LIVE_POLL / KB_WORKBUDDY_LIVE_DEBOUNCE
  覆盖），只在文件 mtime/size 或集合变化时才启动同步；空闲时不加载模型。
- 与手动/定时同步共用 dsh_conv_sync 的单实例锁；锁被占用时保留 dirty，稍后重试。
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import subprocess
import sys
import threading
import time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import config

STATE_NAME = 'wb_live_state.json'
_PERSIST_KEYS = (
    'fingerprint', 'pending', 'last_change_at', 'last_sync_at', 'last_ok',
    'last_error', 'last_new', 'last_chunks', 'last_secs', 'last_homes',
    'last_trigger', 'last_output',
)

_RT = {
    'enabled': False, 'running': False, 'syncing': False, 'pending': False,
    'started_at': '', 'last_change_at': '', 'last_sync_at': '', 'last_ok': None,
    'last_error': '', 'last_new': 0, 'last_chunks': 0, 'last_secs': 0,
    'last_homes': [], 'last_trigger': '', 'last_output': '', 'files': 0,
}
_RT_LOCK = threading.RLock()
_THREAD = None
_STOP = None


def _truthy(value) -> bool:
    return str(value or '').strip().lower() in ('1', 'true', 'yes', 'on')


def enabled_by_env() -> bool:
    return _truthy(os.environ.get('KB_WORKBUDDY_LIVE'))


def _now_text() -> str:
    return time.strftime('%Y-%m-%d %H:%M:%S')


def _state_path() -> str:
    return os.path.join(config.DATA_DIR, STATE_NAME)


def _read_file_json(path: str, default):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return default


def _persist(update: dict) -> None:
    """把需要跨重启的状态写进 data/wb_live_state.json（原子替换）。"""
    path = _state_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        cur = _read_file_json(path, {})
        if not isinstance(cur, dict):
            cur = {}
        for k in _PERSIST_KEYS:
            if k in update:
                cur[k] = update[k]
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(cur, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except Exception:
        pass


def _record(update: dict, persist: bool = True) -> None:
    with _RT_LOCK:
        _RT.update(update)
    if persist:
        _persist(update)


def _configured_dir_raw() -> str:
    """设置页「高级」里手动指定并保存的 WorkBuddy 目录（原始值）。"""
    path = os.path.join(config.DATA_DIR, 'conv_sync.json')
    cfg = _read_file_json(path, {})
    if not isinstance(cfg, dict):
        return ''
    return str(((cfg.get('babi') or {}).get('dir')) or '').strip()


def _normalize_root(raw: str) -> str:
    raw = os.path.abspath(os.path.expanduser(raw))
    if os.path.isdir(os.path.join(raw, 'projects')):
        return raw
    nested = os.path.join(raw, '.workbuddy')
    if os.path.isdir(os.path.join(nested, 'projects')):
        return nested
    return raw


def watched_homes() -> list[str]:
    """当前要监控的 WorkBuddy 数据根。

    手动指定目录（设置页高级）时只读它；否则返回自动发现的老版 + 新版 WorkBuddy AI
    全部数据根（wb_conv_export.wb_homes 已经处理了 WB_HOME 环境变量覆盖）。
    """
    saved = _configured_dir_raw()
    if saved:
        return [_normalize_root(saved)]
    import wb_conv_export as wbx
    return wbx.wb_homes()


def _scan(homes) -> tuple[str, int, int]:
    items = []
    for home in homes or ():
        try:
            for path in glob.glob(os.path.join(home, 'projects', '*', '*.jsonl')):
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                items.append((os.path.realpath(path), st.st_size, st.st_mtime_ns))
        except OSError:
            continue
    items.sort()
    payload = '\n'.join('%s\t%d\t%d' % row for row in items)
    digest = hashlib.sha256(payload.encode('utf-8', 'ignore')).hexdigest()[:32]
    return digest, len(items), sum(row[1] for row in items)


def _auto_sync_enabled() -> bool:
    try:
        import config_manager as cm
        return bool(cm.get('conversation.auto_sync', True))
    except Exception:
        return True


def _sync_env(homes) -> dict:
    env = dict(os.environ)
    env['HF_HUB_OFFLINE'] = '1'
    env['PYTHONUNBUFFERED'] = '1'
    if _configured_dir_raw() and homes:
        env['WB_HOME'] = homes[0]
    return env


def _run_sync(homes) -> dict:
    """调用现有 dsh_conv_sync，只做 WorkBuddy 导出 + 切片入库。"""
    cmd = [sys.executable, os.path.join(BASE, 'dsh_conv_sync.py'),
           '--force', '--wb-only', '--live']
    if _truthy(os.environ.get('KB_WORKBUDDY_LIVE_NO_INGEST')):
        cmd.append('--no-ingest')
    try:
        p = subprocess.Popen(cmd, cwd=BASE, env=_sync_env(homes),
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except Exception as exc:
        return {'ok': False, 'busy': False, 'rc': -1,
                'output': '', 'error': '启动 WorkBuddy 同步失败：%s' % str(exc)[:200]}
    try:
        out = p.communicate(timeout=600)[0] or ''
    except subprocess.TimeoutExpired:
        try:
            p.kill()
        except Exception:
            pass
        try:
            out = p.communicate(timeout=10)[0] or ''
        except Exception:
            out = ''
        return {'ok': False, 'busy': False, 'rc': -1, 'output': out,
                'error': 'WorkBuddy 同步超过 10 分钟，已中止'}
    out = out.strip()
    busy = (p.returncode == 2) or ('[skip]' in out)
    if p.returncode == 0 and not busy:
        return {'ok': True, 'busy': False, 'rc': 0, 'output': out, 'error': ''}
    if busy:
        return {'ok': False, 'busy': True, 'rc': p.returncode, 'output': out,
                'error': '另一轮同步在跑，稍后自动重试'}
    return {'ok': False, 'busy': False, 'rc': p.returncode, 'output': out,
            'error': ('WorkBuddy 同步失败（退出码 %s）：' % p.returncode)
                     + ' | '.join(out.splitlines()[-2:])[:260]}


def _elapsed(seconds: float) -> str:
    return ('%.1f' % max(0.0, seconds)).rstrip('0').rstrip('.')


def _loop(stop_event=None, runner=None, poll=None, debounce=None, homes_fn=None):
    """监听循环；runner/homes_fn/时间参数留给隔离回归测试注入。"""
    stop_event = stop_event or threading.Event()
    runner = runner or _run_sync
    homes_fn = homes_fn or watched_homes
    try:
        poll = float(poll if poll is not None else
                     os.environ.get('KB_WORKBUDDY_LIVE_POLL', '2'))
    except (TypeError, ValueError):
        poll = 2.0
    try:
        debounce = float(debounce if debounce is not None else
                         os.environ.get('KB_WORKBUDDY_LIVE_DEBOUNCE', '1.5'))
    except (TypeError, ValueError):
        debounce = 1.5
    poll = max(0.05, min(poll, 60.0))
    debounce = max(0.0, min(debounce, 30.0))

    saved = _read_file_json(_state_path(), {})
    if not isinstance(saved, dict):
        saved = {}
    saved_fp = str(saved.get('fingerprint') or '')
    homes = list(homes_fn() or [])
    digest, files, _bytes = _scan(homes)
    last_seen = digest
    synced_fp = saved_fp
    dirty = bool(saved.get('pending')) or (digest != saved_fp)
    last_change = time.monotonic()
    retry_after = 0.0
    _record({'enabled': True, 'running': True, 'started_at': _now_text(),
             'pending': dirty, 'files': files, 'last_homes': homes,
             'last_change_at': saved.get('last_change_at') or ''}, persist=False)
    if dirty and not saved_fp:
        _persist({'pending': True})

    next_scan = 0.0
    while not stop_event.is_set():
        now = time.monotonic()
        if now >= next_scan:
            try:
                homes = list(homes_fn() or [])
                new_digest, files, _bytes = _scan(homes)
            except Exception as exc:
                _record({'last_error': '扫描 WorkBuddy 目录失败：%s' % str(exc)[:200]},
                        persist=False)
                new_digest, files, homes = last_seen, _RT.get('files', 0), _RT.get('last_homes') or []
            if new_digest != last_seen:
                last_seen = new_digest
                last_change = now
                if new_digest != synced_fp:
                    dirty = True
                _record({'last_change_at': _now_text(), 'files': files,
                         'last_homes': homes, 'pending': dirty}, persist=False)
            next_scan = now + poll

        if dirty and now >= retry_after and (now - last_change) >= debounce:
            if not _auto_sync_enabled():
                _record({'pending': True, 'last_error': '自动同步已关闭，WorkBuddy 实时同步暂停'},
                        persist=False)
                stop_event.wait(min(poll, 0.2))
                continue
            _record({'syncing': True, 'enabled': True, 'running': True,
                     'last_trigger': 'live', 'pending': True,
                     'last_error': '', 'last_homes': homes, 'files': files}, persist=False)
            t0 = time.monotonic()
            try:
                res = runner(homes) or {}
            except Exception as exc:
                res = {'ok': False, 'busy': False, 'error': str(exc)[:300], 'output': ''}
            elapsed = time.monotonic() - t0
            if res.get('ok'):
                synced_fp = last_seen
                try:
                    homes = list(homes_fn() or [])
                    after_fp, files, _bytes = _scan(homes)
                except Exception:
                    after_fp, homes = last_seen, []
                if after_fp != last_seen:
                    last_seen = after_fp
                    last_change = time.monotonic()
                    dirty = True
                else:
                    dirty = False
                _record({
                    'syncing': False, 'pending': dirty, 'enabled': True, 'running': True,
                    'last_sync_at': _now_text(), 'last_ok': True, 'last_error': '',
                    'last_new': int(_last_new_from_state()), 'last_chunks': int(_last_chunks_from_state()),
                    'last_secs': round(elapsed, 1), 'last_homes': homes, 'files': files,
                    'last_trigger': 'live', 'last_output': (res.get('output') or '')[-500:],
                    'fingerprint': synced_fp,
                }, persist=True)
                retry_after = 0.0
            elif res.get('busy'):
                _record({'syncing': False, 'pending': True, 'enabled': True, 'running': True,
                         'last_error': res.get('error') or '另一轮同步在跑',
                         'last_output': (res.get('output') or '')[-300:]}, persist=False)
                # 锁被占用时不要每个轮询周期都狂起进程；保留 dirty，稍后重试。
                retry_after = time.monotonic() + max(2.0, poll)
            else:
                _record({'syncing': False, 'pending': True, 'enabled': True, 'running': True,
                         'last_sync_at': _now_text(), 'last_ok': False,
                         'last_error': res.get('error') or 'WorkBuddy 同步失败',
                         'last_secs': round(elapsed, 1), 'last_trigger': 'live',
                         'last_output': (res.get('output') or '')[-500:]},
                        persist=False)
                _persist({'pending': True, 'last_sync_at': _RT.get('last_sync_at', ''),
                          'last_ok': False, 'last_error': _RT.get('last_error', '')})
                retry_after = time.monotonic() + max(5.0, poll)
        stop_event.wait(min(poll, 0.5))

    _record({'running': False, 'syncing': False}, persist=False)


def _last_new_from_state() -> int:
    cfg = _read_file_json(os.path.join(config.DATA_DIR, 'conv_sync.json'), {})
    try:
        return int((((cfg or {}).get('_run') or {}).get('babi') or {}).get('new') or 0)
    except Exception:
        return 0


def _last_chunks_from_state() -> int:
    cfg = _read_file_json(os.path.join(config.DATA_DIR, 'conv_sync.json'), {})
    try:
        return int((((cfg or {}).get('_run') or {}).get('babi') or {}).get('chunks') or 0)
    except Exception:
        return 0


def start_watcher() -> bool:
    """在 app 进程内启动监听线程（只有 KB_WORKBUDDY_LIVE=1 时启动）。"""
    global _THREAD, _STOP
    if not enabled_by_env():
        _record({'enabled': False, 'running': False}, persist=False)
        return False
    with _RT_LOCK:
        if _THREAD is not None and _THREAD.is_alive():
            return True
        _STOP = threading.Event()
        _THREAD = threading.Thread(target=_loop, args=(_STOP,), name='wb-live-sync', daemon=True)
        _THREAD.start()
    return True


def stop_watcher() -> None:
    global _STOP
    if _STOP is not None:
        _STOP.set()


def status() -> dict:
    """给 /api/conv/sync/status 使用的运行态摘要。"""
    saved = _read_file_json(_state_path(), {})
    if not isinstance(saved, dict):
        saved = {}
    with _RT_LOCK:
        rt = dict(_RT)
    out = {}
    for k in _PERSIST_KEYS:
        if saved.get(k) not in (None, '', []):
            out[k] = saved[k]
    out.update({k: v for k, v in rt.items() if v not in (None, '', [])})
    out['enabled'] = bool(enabled_by_env() and (rt.get('enabled') or _THREAD is not None))
    out['running'] = bool(_THREAD is not None and _THREAD.is_alive())
    out['syncing'] = bool(rt.get('syncing'))
    out['pending'] = bool(rt.get('pending') or saved.get('pending'))
    out['auto'] = _auto_sync_enabled()
    out['poll_seconds'] = float(os.environ.get('KB_WORKBUDDY_LIVE_POLL', '2') or 2)
    out['debounce_ms'] = int(float(os.environ.get('KB_WORKBUDDY_LIVE_DEBOUNCE', '1.5') or 1.5) * 1000)
    return out


if __name__ == '__main__':
    # 仅为排障/隔离验证提供一次性入口；正常产品由 app.py 的线程启动。
    if '--once' in sys.argv:
        print(json.dumps(_run_sync(watched_homes()), ensure_ascii=False))
    else:
        _loop()
