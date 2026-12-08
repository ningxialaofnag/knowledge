#!/usr/bin/env python3
"""日志轮转: 超过阈值时滚动为 .1/.2/... 而不是直接清空(避免丢日志)。"""
import os, sys, time, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import rag_utils as ru

DEFAULT_MAX = int(os.environ.get('RAG_LOG_MAX_BYTES', str(10 * 1024 * 1024)))
BACKUPS = int(os.environ.get('RAG_LOG_BACKUPS', '5'))


def rotate(path, max_bytes=DEFAULT_MAX, backups=BACKUPS):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) <= max_bytes:
            return False
    except OSError:
        return False
    for i in range(backups - 1, 0, -1):
        src, dst = f'{path}.{i}', f'{path}.{i + 1}'
        if os.path.exists(src):
            try:
                os.replace(src, dst)
            except OSError:
                pass
    # copytruncate: 保持正在写日志的进程文件句柄有效(O_APPEND 下不会产生空洞)
    try:
        shutil.copy2(path, path + '.1')
        with open(path, 'w', encoding='utf-8'):
            pass
        return True
    except OSError as e:
        ru.log.warning('日志轮转失败 %s: %s', path, e)
        return False


def rotate_all(log_dir=None, max_bytes=DEFAULT_MAX):
    log_dir = log_dir or config.LOG_DIR
    rotated = []
    if not os.path.isdir(log_dir):
        return rotated
    for fn in sorted(os.listdir(log_dir)):
        if not fn.endswith('.log'):
            continue
        p = os.path.join(log_dir, fn)
        if rotate(p, max_bytes):
            rotated.append(fn)
    return rotated


if __name__ == '__main__':
    mb = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    out = rotate_all(max_bytes=mb * 1024 * 1024)
    print('rotated:', out or 'none')
