#!/usr/bin/env python3
"""quota.py — 资源配额（施工计划 T3.9「权限配额」）。

装到别人 NAS 上以后，"这人会不会把磁盘塞满"必须有上限，而且要**在写入前拦**，
不是等写满了再报错（那时已经晚了）。

四级配额：
    attach   单个附件/上传文件大小     RAG_QUOTA_ATTACH_MB   （默认沿用 MAX_FILE_MB）
    inbox    收件箱总量（用户上传原件）  RAG_QUOTA_INBOX_MB    （默认 20 GB）
    data     数据目录总量（向量库/会话） RAG_QUOTA_DATA_MB     （默认 30 GB）
    sessions 会话条数                  RAG_QUOTA_MAX_SESSIONS（默认 2000）

设计取舍：
    - 目录总量用 `du` 太慢（data 已 3.7 GB），改成后台线程每 5 分钟算一次，
      写入路径只读缓存；没有缓存时（刚启动）放行并触发一次异步统计——
      宁可短暂放行，也不让用户传文件时等 2 秒。
    - 只拦"人主动写入"（上传/新建会话/附件）。后台入库、日志不属于用户可感知的
      写入，塞满了在诊断里报警，不在这里抛异常，避免把后台线程搞崩。
    - 超限抛 QuotaExceeded，调用方转成 429/友好文案，不用 500。
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time

import config

_MB = 1024 * 1024


class QuotaExceeded(RuntimeError):
    """超出配额。调用方应转成 HTTP 429 或 IM 友好提示。"""

    def __init__(self, kind: str, used_mb: float, limit_mb: float, detail: str = ''):
        self.kind = kind
        self.used_mb = round(used_mb, 1)
        self.limit_mb = round(limit_mb, 1)
        self.detail = detail
        msg = {
            'attach': f'文件太大（{used_mb:.0f} MB），上限 {limit_mb:.0f} MB',
            'inbox': f'收件箱已满（{used_mb:.0f}/{limit_mb:.0f} MB），请先清理上传的旧文件',
            'data': f'数据盘配额已满（{used_mb:.0f}/{limit_mb:.0f} MB），请先清理或扩容',
            'sessions': f'会话数已达上限（{used_mb:.0f}/{limit_mb:.0f}），请归档旧会话',
        }[kind]
        if detail:
            msg += f'：{detail}'
        super().__init__(msg)


# ---- 配置读取（运行期改 .env 不用重启，配额的目的是兜底，不必重启生效）----

def _limit(name: str, default: float) -> float:
    """环境变量 > config 里的同名常量 > 默认值。"""
    v = os.environ.get(name)
    if v:
        try:
            return float(v)
        except ValueError:
            pass
    attr = name[len('RAG_'):] if name.startswith('RAG_') else name
    try:
        return float(getattr(config, attr, default))
    except (TypeError, ValueError):
        return float(default)


def attach_limit_mb() -> float:
    v = os.environ.get('RAG_QUOTA_ATTACH_MB')
    if v:
        try:
            return float(v)
        except ValueError:
            pass
    return float(getattr(config, 'MAX_FILE_MB', 100))


def inbox_limit_mb() -> float:
    return _limit('RAG_QUOTA_INBOX_MB', 20480)


def data_limit_mb() -> float:
    return _limit('RAG_QUOTA_DATA_MB', 30720)


def session_limit() -> int:
    return int(_limit('RAG_QUOTA_MAX_SESSIONS', 2000))


# ---- 用量统计 -----------------------------------------------------------

_CACHE = {'ts': 0.0, 'data_mb': 0.0, 'inbox_mb': 0.0, 'sessions': 0}
_TTL = 300           # 5 分钟
_lock = threading.Lock()
_refreshing = threading.Lock()


def _dir_mb(path: str) -> float:
    total = 0
    if not path or not os.path.isdir(path):
        return 0.0
    for root, dirs, files in os.walk(path):
        # 跳过回收站/临时目录，统计的是真实占用
        dirs[:] = [d for d in dirs if d not in ('.Trash', 'tmp')]
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total / _MB


def _count_sessions(db_path: str) -> int:
    if not db_path or not os.path.exists(db_path):
        return 0
    try:
        with sqlite3.connect(f'file:{db_path}?mode=ro', uri=True, timeout=3) as c:
            return int(c.execute('SELECT COUNT(*) FROM sessions').fetchone()[0])
    except Exception:
        return 0


def _refresh() -> None:
    data_mb = _dir_mb(getattr(config, 'DATA_DIR', ''))
    inbox_mb = _dir_mb(getattr(config, 'INBOX_DIR', ''))
    sessions = _count_sessions(getattr(config, 'AGENT_STATE_DB', ''))
    with _lock:
        _CACHE.update(ts=time.time(), data_mb=data_mb, inbox_mb=inbox_mb, sessions=sessions)


def _async_refresh(min_interval: float = 60) -> None:
    if time.time() - _CACHE['ts'] < min_interval:
        return
    if not _refreshing.acquire(blocking=False):
        return

    def _run():
        try:
            _refresh()
        finally:
            _refreshing.release()

    threading.Thread(target=_run, name='quota-refresh', daemon=True).start()


def usage(refresh: bool = False) -> dict:
    """当前用量。缓存过期时同步算一次（诊断/状态页要准），写入路径用 check_*。"""
    if refresh or time.time() - _CACHE['ts'] > _TTL:
        _refresh()
    with _lock:
        return {
            'data_mb': round(_CACHE['data_mb'], 1),
            'inbox_mb': round(_CACHE['inbox_mb'], 1),
            'sessions': _CACHE['sessions'],
        }


# ---- 写入前检查 ---------------------------------------------------------

def check_attach(size_bytes: int) -> None:
    limit = attach_limit_mb()
    if size_bytes / _MB > limit:
        raise QuotaExceeded('attach', size_bytes / _MB, limit)


def check_upload(size_bytes: int) -> None:
    """上传前检查：单文件 + 收件箱总量（预扣本次大小）。

    只走轻量统计（只扫收件箱，不扫 data），首次调用约 0.2 秒，之后走缓存。
    """
    check_attach(size_bytes)
    limit = inbox_limit_mb()
    used = _quick_inbox_mb()
    if used + size_bytes / _MB > limit:
        raise QuotaExceeded('inbox', used, limit)


_inbox_cache = {'ts': 0.0, 'mb': 0.0, 'lock': threading.Lock()}


def _quick_inbox_mb() -> float:
    now = time.time()
    with _inbox_cache['lock']:
        if now - _inbox_cache['ts'] < 60:
            return _inbox_cache['mb']
    mb = _dir_mb(getattr(config, 'INBOX_DIR', ''))
    with _inbox_cache['lock']:
        _inbox_cache.update(ts=now, mb=mb)
    return mb


def check_storage() -> None:
    limit = data_limit_mb()
    u = usage()
    if not u['data_mb']:              # 还没统计过：放行并触发后台统计
        _async_refresh(min_interval=0)
        return
    if u['data_mb'] > limit:
        raise QuotaExceeded('data', u['data_mb'], limit)


def check_session() -> None:
    limit = session_limit()
    used = _count_sessions(getattr(config, 'AGENT_STATE_DB', ''))  # 计数很快，不必缓存
    if used >= limit:
        raise QuotaExceeded('sessions', used, limit)


def summary() -> dict:
    u = usage(refresh=True)
    return {
        'usage': u,
        'limits': {
            'attach_mb': attach_limit_mb(),
            'inbox_mb': inbox_limit_mb(),
            'data_mb': data_limit_mb(),
            'sessions': session_limit(),
        },
        'over': {
            'inbox': u['inbox_mb'] > inbox_limit_mb(),
            'data': u['data_mb'] > data_limit_mb(),
            'sessions': u['sessions'] >= session_limit(),
        },
    }


if __name__ == '__main__':
    import json
    import sys
    print(json.dumps(summary(), ensure_ascii=False, indent=2))
