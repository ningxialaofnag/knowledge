"""文档库上传落盘（kb-next 同进程）：保留文件夹层级，直接写入 workdocs。

解析、OCR、向量入库与知识页编译仍由既有维护 worker 负责；本模块只负责把
上传的文件可靠、原子地放进共享文档库，并发出编译信号，不复制旧 worker 的
重活，也不启动任何进程。
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import time

from kb_core import config
from kb_core import rag_utils as ru

_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
UPLOAD_HISTORY_DIR = '.upload-history'
MAX_UPLOAD_HISTORY = 5

# 知识库可解析的文档类型（与 stats.CANDIDATE_EXTS / dirsync.DOC_EXTS 对齐）。
# 文件夹里夹带的压缩包、图片、音视频、可执行文件、临时文件等一律跳过，
# 既不落盘也不计为失败上传。前端同名单保持同步。
UPLOAD_EXTS = frozenset({
    '.docx', '.doc', '.pdf', '.pptx', '.ppt', '.xlsx', '.xls', '.wps',
    '.md', '.markdown', '.txt', '.csv', '.html', '.htm',
})


def is_upload_supported(filename: str) -> bool:
    return os.path.splitext(str(filename or ''))[1].lower() in UPLOAD_EXTS


def _text_bytes(n: int) -> str:
    n = int(n or 0)
    if n >= 1073741824:
        return f"{n / 1073741824:.1f} GB"
    if n >= 1048576:
        return f"{n / 1048576:.1f} MB"
    if n >= 1024:
        return f"{round(n / 1024)} KB"
    return f"{n} B"


def safe_seg(seg: str) -> str:
    out = _BAD.sub('_', str(seg)).strip().lstrip('.').strip().rstrip('.')
    return (out or 'dir')[:120]


def safe_folder(folder: str) -> str:
    parts = []
    for seg in str(folder or '').replace('\\', '/').split('/'):
        seg = seg.strip()
        if not seg or seg in ('.', '..'):
            continue
        seg = _BAD.sub('_', seg).lstrip('.')
        if seg:
            parts.append(safe_seg(seg))
    return '/'.join(parts)


def _rel_to_root(path: str) -> str:
    p = os.path.abspath(path)
    try:
        rel = os.path.relpath(p, config.KB_ROOT)
    except ValueError:
        return p
    return p if rel.startswith('..') else rel.replace(os.sep, '/')


def upload_where(folder: str = '') -> dict:
    """上传落点：kb-next 直接写文档库，不再经过收件箱。"""
    sub = safe_folder(folder)
    target = os.path.join(config.KB_WORKDOCS_DIR, sub) if sub else config.KB_WORKDOCS_DIR
    return {
        'direct': True,
        'inbox': '',
        'doc': _rel_to_root(target),
        'sub': sub,
    }


def _max_bytes() -> int:
    raw = os.environ.get('KB_MAX_FILE_MB') or os.environ.get('RAG_MAX_FILE_MB') or '1024'
    try:
        return max(1, int(raw)) * 1024 * 1024
    except (TypeError, ValueError):
        return 1024 * 1024 * 1024


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def save_upload_stream(filename: str, fileobj, folder: str = '',
                       rel_path: str = '', max_bytes: int | None = None) -> dict:
    """把一条上传流原子写入 workdocs，返回条目的相对路径与大小。

    同名不同内容时把旧文件移到隐藏目录 ``.upload-history/<相对路径>`` 留档，
    每个目标只保留最近 MAX_UPLOAD_HISTORY 份；同名同内容直接跳过。
    """
    rel_raw = str(rel_path or filename or '').replace('\\', '/')
    parts = [p for p in rel_raw.split('/') if p not in ('', '.', '..')]
    if not parts:
        raise ValueError('文件名为空')
    if not is_upload_supported(parts[-1]):
        raise ValueError(
            '不支持的文件类型，已跳过（仅支持 DOC/DOCX/PDF/PPT/PPTX/XLS/XLSX/WPS/MD/TXT/CSV/HTML）'
        )
    parts = parts[-6:]
    safe_parts = [safe_seg(p) for p in parts[:-1]]
    name = ru.safe_filename(parts[-1])
    base = safe_folder(folder)
    folder_rel = '/'.join([p for p in (base, *safe_parts) if p])
    rel = f'{folder_rel}/{name}' if folder_rel else name
    workdocs = os.path.abspath(config.KB_WORKDOCS_DIR)
    target = os.path.abspath(os.path.join(workdocs, rel))
    if target != workdocs and not target.startswith(workdocs + os.sep):
        raise ValueError('上传路径越界')
    os.makedirs(os.path.dirname(target), exist_ok=True)
    limit = max_bytes if max_bytes is not None else _max_bytes()

    fd, tmp = tempfile.mkstemp(prefix='.upload.', suffix='.tmp',
                               dir=os.path.dirname(target))
    try:
        written = 0
        with os.fdopen(fd, 'wb') as out:
            while True:
                chunk = fileobj.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > limit:
                    raise ValueError(f'文件超过 {limit // (1024 * 1024)}MB')
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        if written == 0:
            raise ValueError('空文件')
        incoming = _sha256(tmp)
        skipped = ''
        if os.path.isfile(target):
            try:
                if _sha256(target) == incoming:
                    skipped = '内容未变'
            except OSError:
                skipped = ''
        if not skipped:
            if os.path.exists(target):
                _archive_old_file(workdocs, rel, target)
            os.replace(tmp, target)
        else:
            os.unlink(tmp)
        return {
            'path': rel,
            'name': name,
            'dir': folder_rel,
            'size': written,
            'size_text': _text_bytes(written),
            'skipped': skipped,
        }
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _archive_old_file(workdocs: str, rel: str, target: str) -> str:
    """把将被覆盖的旧文件移入隐藏历史目录，并按目标保留最近若干份。"""
    archive_dir = os.path.join(workdocs, UPLOAD_HISTORY_DIR, os.path.dirname(rel))
    os.makedirs(archive_dir, exist_ok=True)
    name = os.path.basename(rel)
    # 固定宽度的 秒.纳秒 序列：即使旧的后缀名被裁掉，新名字也不会因为
    # 少了后缀而排到更旧。删掉旧归档后下一次仍能按名字正确排序。
    now_ns = time.time_ns()
    stamp = (
        time.strftime('%Y%m%d%H%M%S', time.localtime(now_ns / 1_000_000_000))
        + f'.{now_ns % 1_000_000_000:09d}'
    )
    backup = os.path.join(archive_dir, f'{name}.old.{stamp}')
    n = 1
    while os.path.exists(backup):
        backup = os.path.join(archive_dir, f'{name}.old.{stamp}.{n:06d}')
        n += 1
    shutil.move(target, backup)
    _prune_old_files(archive_dir, name)
    return backup


def _prune_old_files(archive_dir: str, name: str) -> None:
    prefix = f'{name}.old.'
    try:
        entries = [
            e for e in os.scandir(archive_dir)
            if e.is_file(follow_symlinks=False) and e.name.startswith(prefix)
        ]
    except OSError:
        return
    entries.sort(key=lambda e: e.name, reverse=True)
    for e in entries[MAX_UPLOAD_HISTORY:]:
        try:
            os.unlink(e.path)
        except OSError:
            pass


def trigger_compile(reason: str = 'upload') -> bool:
    """写编译/入库信号；既有 night_run 守护在下一轮看到它会只跑这一批。

    S-699：Windows 没有 cron 的 kb_ingest_daemon，新壳直接写 workdocs 后还需要
    root app 内的 Windows 入库线程消费 .ingest_kick → bulk_ingest.py。
    """
    marker = os.path.join(config.KB_DATA_ROOT, '.compile_kick')
    ingest_marker = os.path.join(config.KB_DATA_ROOT, '.ingest_kick')
    try:
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        with open(marker, 'w', encoding='utf-8') as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {reason}\n")
        with open(ingest_marker, 'w', encoding='utf-8') as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {reason}\n")
        return True
    except OSError:
        return False


def pending_count() -> int:
    """仍留在收件箱里的文件数（兼容旧字段；kb-next 上传已直接落文档库）。"""
    base = config.KB_INBOX_DIR
    if not os.path.isdir(base):
        return 0
    n = 0
    for _, _, files in os.walk(base):
        for fn in files:
            if fn.startswith('.') or '.bak.' in fn or fn.endswith('.tmp'):
                continue
            n += 1
    return n
