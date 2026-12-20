"""设置写操作的轻量审计日志（不记录字段值、密钥或令牌）。"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from .generator import data_root_path

_LOCK = threading.Lock()


def audit_path() -> Path:
    return data_root_path() / 'logs' / 'settings-audit.jsonl'


def record(ap, *, action: str, object_id: str = '', fields=()):
    path = audit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        'time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'actor': 'local-service',
        'action': str(action),
        'object': str(object_id),
        'fields': [str(name) for name in fields],
    }
    with _LOCK:
        with path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + '\n')
    logger = getattr(ap, 'logger', None)
    if logger is not None:
        logger.info('settings.audit %s %s fields=%s', action, object_id, ','.join(entry['fields']))
    return entry


__all__ = ['audit_path', 'record']
