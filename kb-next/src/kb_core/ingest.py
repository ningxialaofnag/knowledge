"""kb_ingest 的最小落盘/排队接口（第 3 步）。

旧上传处理器把「写收件箱 + 启动 Node/后台入库编译」混在一起。第 3 步只迁
知识工具能调用的落盘与排队部分；真正的内容解析/向量化 worker 属于旧 worker，
明确不在本步迁移。产品层在后续步骤接入后台任务后消费 `inbox` 与信号文件。
"""
from __future__ import annotations

import os
import re
import time

from kb_core import config
from kb_core import rag_utils as ru

_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _safe_folder(folder: str) -> str:
    parts = []
    for seg in str(folder or "").replace("\\", "/").split("/"):
        seg = _BAD.sub("_", seg.strip()).lstrip(".")
        if seg:
            parts.append(seg[:120])
    return os.path.join(*parts) if parts else ""


def inbox_dir(folder: str = "") -> str:
    base = config.KB_INBOX_DIR
    sub = _safe_folder(folder)
    target = os.path.join(base, sub) if sub else base
    os.makedirs(target, exist_ok=True)
    return ru.ensure_under(target, base)


def save_upload(filename: str, data: bytes, folder: str = "") -> str:
    """把内容原子写到知识收件箱，返回落盘路径。"""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("文件内容非法")
    name = ru.safe_filename(filename)
    target = os.path.join(inbox_dir(folder), name)
    if os.path.exists(target):
        os.replace(target, target + ".bak." + time.strftime("%Y%m%d%H%M%S"))
    tmp = target + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, target)
    return target


def trigger_ingest(background: bool = True) -> dict:
    """登记一个待入库信号；不在本步启动 worker。"""
    marker = os.path.join(config.KB_DATA_ROOT, ".kb_ingest_pending")
    os.makedirs(os.path.dirname(marker), exist_ok=True)
    with open(marker, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n")
    return {"queued": True, "worker": "not-migrated", "background": bool(background)}


def pending_count() -> int:
    base = config.KB_INBOX_DIR
    if not os.path.isdir(base):
        return 0
    n = 0
    for _, _, files in os.walk(base):
        n += len([f for f in files if not f.startswith(".") and not f.endswith(".tmp")])
    return n


def ingest_status() -> dict:
    return {"running": False, "pending": pending_count(), "worker": "not-migrated"}
