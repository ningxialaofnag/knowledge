#!/usr/bin/env python3
"""知识沉淀采集器 —— 把散落在各工作区的方案/总结/记录自动收进知识中枢。

设计原则
--------
1. 只做"发现 + 投递": 采集器把文件复制进 rag-stack/inbox/<命名空间>/ 并触发
   主服务入库; 它自己**不跑 ingest**, 保证全机只有一个入库进程(带内存闸门)。
2. 内容哈希去重: 同一路径内容未变则不重复投递; 内容变了就再投一次(同名覆盖)。
3. 原始文件一律保留在 sources/workdocs 下, 它是知识库的"事实源", 索引可重建。

用法
----
    ./venv/bin/python kb_collect.py            # 正常采集
    ./venv/bin/python kb_collect.py --dry-run  # 只看会收哪些, 不落盘
    ./venv/bin/python kb_collect.py --full     # 忽略清单, 全部重收一次
"""
import os
import sys
import json
import time
import shutil
import hashlib
import argparse
import urllib.request

import config
import kb_env  # 与 env.sh 同一套配置口径（端口/数据目录）

BASE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(BASE, 'data', 'kb_collect_manifest.json')
LOG_FILE = os.path.join(BASE, 'logs', 'kb_collect.log')
INBOX = os.path.join(BASE, 'inbox')
API = os.environ.get('RAG_API') or kb_env.web_base()

# (命名空间, 根目录, 是否全类型) —— 命名空间会成为 source 前缀, 例如 沉淀/dsh/AGENTS.md
# full=False: 工作区只收"真文档", 不收 .json/.txt/.yaml 这类程序状态文件(否则污染检索)
# full=True : 投递目录是人为放置的, 全部类型都收
WATCH = [
    ('沉淀/dsh',       config.DSH_APP, False),
    ('沉淀/wb-upgrade', config.WB_APP, False),
    ('沉淀/小蜜',      config.XIAOMI_OPS, False),
    ('沉淀/投递',      config.KB_DROP, True),
]

# 依赖/缓存/构建产物/程序状态目录, 一律不碰
EXCLUDE_DIRS = {
    'node_modules', 'venv', '.venv', '.git', 'dist', 'build', 'out', 'target',
    '__pycache__', '.cache', 'cache', '.next', 'coverage', 'models', 'logs', 'inbox',
    'sources', 'data', 'backups', 'kb-backups', '.dsh', 'tmp', 'temp',
    'state', 'sync', 'migration', 'assets', 'exchange', '.openclaw',
    'generations', 'runs', 'sessions', 'snapshots',  # 同一内容的多次生成稿
    'offtest', '_offtest', 'ui-shots', 'test', 'tests', 'demo', 'tmp',  # 工具测试产物, 非知识
}

# 工作区只认这些"知识型"格式
EXTS_DOC = {'.md', '.markdown', '.pdf', '.docx', '.doc', '.xlsx', '.pptx', '.csv'}
# 投递目录额外允许这些
EXTS_ALL = EXTS_DOC | {'.txt', '.json', '.yaml', '.yml', '.html'}

MAX_BYTES = int(os.environ.get('RAG_COLLECT_MAX_MB', '80')) * 1024 * 1024
MAX_FILES_PER_RUN = int(os.environ.get('RAG_COLLECT_MAX_FILES', '300'))
# 这些后缀通常是程序配置/依赖清单, 收了也没检索价值, 且噪音大
SKIP_NAMES = {
    'package.json', 'package-lock.json', 'tsconfig.json', 'pnpm-lock.yaml',
    'composer.json', 'yarn.lock', 'poetry.lock', 'requirements.txt',
}


def log(msg):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except OSError:
        pass


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def load_manifest():
    try:
        with open(MANIFEST, encoding='utf-8') as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_manifest(m):
    os.makedirs(os.path.dirname(MANIFEST), exist_ok=True)
    tmp = MANIFEST + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(m, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, MANIFEST)


def iter_candidates(root, full=False):
    """遍历一个根目录, 产出可沉淀的文件绝对路径。"""
    allowed = EXTS_ALL if full else EXTS_DOC
    if not os.path.isdir(root):
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in EXCLUDE_DIRS and not d.startswith('.')]
        for fn in filenames:
            if fn.startswith('.') or '.bak.' in fn or '.old.' in fn or fn.endswith('.tmp'):
                continue
            if fn.lower() in SKIP_NAMES:
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext not in allowed:
                continue
            p = os.path.join(dirpath, fn)
            try:
                if os.path.getsize(p) > MAX_BYTES or os.path.getsize(p) == 0:
                    continue
            except OSError:
                continue
            yield p


def trigger_ingest():
    """通知主服务开始入库(采集器自己不动索引)。"""
    try:
        req = urllib.request.Request(API + '/api/ingest/trigger', data=b'', method='POST')
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode('utf-8') or '{}')
    except Exception as e:
        log(f'触发入库失败(文件已进 inbox, 下次会被处理): {e}')
        return {'ok': False}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--full', action='store_true', help='忽略哈希清单, 全部重收')
    a = ap.parse_args()

    manifest = {} if a.full else load_manifest()
    picked = skipped = failed = 0
    details = []

    for ns, root, full in WATCH:
        if not os.path.isdir(root):
            log(f'[跳过] 目录不存在: {root}')
            continue
        for src in iter_candidates(root, full=full):
            if picked >= MAX_FILES_PER_RUN:
                log(f'[限流] 本轮已达 {MAX_FILES_PER_RUN} 个, 剩余下轮继续')
                break
            rel = os.path.relpath(src, root)
            try:
                h = sha256(src)
            except OSError as e:
                log(f'[跳过] 读取失败 {src}: {e}')
                continue
            rec = manifest.get(src) or {}
            if rec.get('hash') == h:
                skipped += 1
                continue
            dst = os.path.join(INBOX, ns, rel)
            if a.dry_run:
                log(f'[将收] {ns}/{rel}')
                picked += 1
                continue
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                tmp = dst + f'.tmp.{os.getpid()}'
                shutil.copy2(src, tmp)
                os.replace(tmp, dst)
                manifest[src] = {
                    'hash': h,
                    'ns': ns,
                    'rel': rel,
                    'source': f'{ns}/{rel}'.replace(os.sep, '/'),
                    'at': time.strftime('%Y-%m-%d %H:%M:%S'),
                    'size': os.path.getsize(src),
                }
                picked += 1
                details.append(f'{ns}/{rel}')
            except OSError as e:
                failed += 1
                log(f'[失败] 投递 {src}: {e}')

    if not a.dry_run:
        # 清理已不存在的源条目, 防止清单无限膨胀
        for k in list(manifest.keys()):
            if not os.path.exists(k):
                manifest.pop(k, None)
        save_manifest(manifest)

    log(f'[汇总] 新收 {picked} 跳过 {skipped} 失败 {failed} 清单 {len(manifest)}'
        + ('  (dry-run)' if a.dry_run else ''))
    if details and not a.dry_run:
        for d in details[:20]:
            log(f'  + {d}')
        if len(details) > 20:
            log(f'  ... 其余 {len(details) - 20} 个')

    if picked and not a.dry_run:
        r = trigger_ingest()
        log(f'[入库] {json.dumps(r, ensure_ascii=False)}')
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
