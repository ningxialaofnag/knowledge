"""知识生成/调度设置：只读写知识侧参数，不重复模型服务配置。

第 16 步要求保留系统设置中的知识参数；模型、渠道、流程等智能写作设置由第 17 步的
产品设置六节负责。旧 ``data/config/system.json`` 仍是知识维护 worker 的配置源，
因此这里沿用该文件，但只接受知识侧白名单字段，不接受 ``ai.model`` 或模型密钥。
"""

from __future__ import annotations

import copy
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from kb_core import config as kb_config

_SAVE_LOCK = threading.RLock()


def _data_root() -> Path:
    return Path(kb_config.KB_DATA_ROOT)


def config_file() -> Path:
    return _data_root() / 'config' / 'system.json'


def _default_upload() -> dict[str, Any]:
    return {
        'inbox_dir': str(kb_config.KB_INBOX_DIR),
        'doc_dir': str(kb_config.KB_WORKDOCS_DIR),
        'auto_ingest': True,
        'keep_original': True,
    }


DEFAULT: dict[str, dict[str, Any]] = {
    'upload': _default_upload(),
    'schedule': {
        'night_start': '18:00',
        'night_end': '08:30',
        'kpage_batch': 100,
        'doc_batch': 50,
        'enable_night': True,
        'enable_kpage': True,
    },
    'graph': {
        'auto_link': True,
        'link_threshold': 0.72,
        'max_nodes_display': 0,
        'refresh_interval': 8000,
    },
    'ai': {
        'temperature': 0.2,
        'max_tokens': 4000,
        'points_per_page': 6,
    },
    'conversation': {
        'auto_sync': True,
        'sync_interval_min': 30,
        'extract_decisions': True,
        'extract_ideas': True,
    },
}

# 只允许修改知识侧字段。ai.model 等归第 17 步模型设置，不在这里写。
SPEC: dict[str, Any] = {
    'upload.auto_ingest': lambda v: _bool(v),
    'upload.keep_original': lambda v: _bool(v),
    'schedule.night_start': lambda v: _time(v),
    'schedule.night_end': lambda v: _time(v),
    'schedule.kpage_batch': lambda v: _int(1, 1000)(v),
    'schedule.doc_batch': lambda v: _int(1, 1000)(v),
    'schedule.enable_night': lambda v: _bool(v),
    'schedule.enable_kpage': lambda v: _bool(v),
    'graph.auto_link': lambda v: _bool(v),
    'graph.link_threshold': lambda v: _float(0.0, 1.0)(v),
    'graph.max_nodes_display': lambda v: _int(0, 100000)(v),
    'graph.refresh_interval': lambda v: _int(1000, 3600000)(v),
    'ai.temperature': lambda v: _float(0.0, 2.0)(v),
    'ai.max_tokens': lambda v: _int(256, 32000)(v),
    'ai.points_per_page': lambda v: _int(1, 20)(v),
    'conversation.auto_sync': lambda v: _bool(v),
    'conversation.sync_interval_min': lambda v: _int(1, 1440)(v),
    'conversation.extract_decisions': lambda v: _bool(v),
    'conversation.extract_ideas': lambda v: _bool(v),
}

EFFECTS = {
    'upload.auto_ingest': '下一轮上传/扫描',
    'upload.keep_original': '下次上传',
    'schedule.night_start': '下一轮调度',
    'schedule.night_end': '下一轮调度',
    'schedule.kpage_batch': '下一轮知识页编译',
    'schedule.doc_batch': '下一轮入库',
    'schedule.enable_night': '下一轮调度',
    'schedule.enable_kpage': '下一轮调度',
    'graph.auto_link': '下一轮编译',
    'graph.link_threshold': '下一轮编译',
    'graph.max_nodes_display': '下次打开图谱页',
    'graph.refresh_interval': '下次打开图谱页',
    'ai.temperature': '下一轮生成',
    'ai.max_tokens': '下一轮生成',
    'ai.points_per_page': '下一轮知识页编译',
    'conversation.auto_sync': '下一轮同步',
    'conversation.sync_interval_min': '下一轮同步',
    'conversation.extract_decisions': '下一轮同步',
    'conversation.extract_ideas': '下一轮同步',
}


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError('需要布尔值')


def _int(lo: int, hi: int):
    def check(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError('需要整数')
        if not lo <= value <= hi:
            raise ValueError(f'整数需在 {lo}~{hi} 之间')
        return value

    return check


def _float(lo: float, hi: float):
    def check(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError('需要数字')
        number = float(value)
        if not lo <= number <= hi:
            raise ValueError(f'数值需在 {lo}~{hi} 之间')
        return number

    return check


def _time(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError('时间需要 HH:MM 字符串')
    try:
        hour, minute = value.split(':')
        hour, minute = int(hour), int(minute)
    except Exception as exc:  # noqa: BLE001
        raise ValueError('时间格式应为 HH:MM') from exc
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError('时间超出范围')
    return f'{hour:02d}:{minute:02d}'


def _merge(dst: dict[str, Any], src: dict[str, Any]) -> dict[str, Any]:
    for key, value in (src or {}).items():
        if isinstance(value, dict) and isinstance(dst.get(key), dict):
            _merge(dst[key], value)
        elif isinstance(dst.get(key), dict):
            continue
        else:
            dst[key] = copy.deepcopy(value)
    return dst


def load() -> dict[str, Any]:
    merged = copy.deepcopy(DEFAULT)
    path = config_file()
    raw: Any = {}
    try:
        if path.is_file():
            raw = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raw = {}
    if isinstance(raw, dict):
        _merge(merged, raw)
    return merged


def save(cfg: dict[str, Any]) -> None:
    with _SAVE_LOCK:
        path = config_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8'
        )
        os.replace(tmp, path)


def apply_patch(patch: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(patch, dict):
        raise ValueError('请求体必须是 JSON 对象')
    with _SAVE_LOCK:
        cfg = load()
        flat: dict[str, Any] = {}
        for section, values in patch.items():
            if isinstance(values, dict):
                for key, value in values.items():
                    flat[f'{section}.{key}'] = value
            else:
                raise ValueError(f'{section} 必须是对象')
        for dotted, value in flat.items():
            checker = SPEC.get(dotted)
            if checker is None:
                raise ValueError(f'不允许修改的字段：{dotted}')
            section, key = dotted.split('.', 1)
            cfg[section][key] = checker(value)
        cfg['_saved_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        save(cfg)
        return cfg


def public_config(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """只返回 SPEC 白名单中的知识侧字段，历史遗留键与模型配置不回传。"""
    source = cfg if cfg is not None else load()
    out: dict[str, Any] = {}
    for dotted in SPEC:
        section, key = dotted.split('.', 1)
        values = source.get(section) if isinstance(source, dict) else None
        if isinstance(values, dict) and key in values:
            value = values[key]
        else:
            value = DEFAULT.get(section, {}).get(key)
        out.setdefault(section, {})[key] = copy.deepcopy(value)
    if isinstance(source, dict) and source.get('_saved_at'):
        out['_saved_at'] = source['_saved_at']
    return out


def effects() -> dict[str, str]:
    return dict(EFFECTS)


__all__ = [
    'DEFAULT',
    'EFFECTS',
    'SPEC',
    'apply_patch',
    'config_file',
    'effects',
    'load',
    'public_config',
    'save',
]
