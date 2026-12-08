#!/usr/bin/env python3
"""知识页批量生成(并行) - 覆盖所有已入库文档

在 knot.gen_page 基础上增加:
- 3 线程并行, 适配 LLM API
- 只处理向量库中真实可检索的文档, 按 source 去重
- 已有知识页跳过, 可断点续跑
- 独立状态文件 + 原子写
"""
import os
import sys
import json
import time
import glob
import threading
import concurrent.futures

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')

import config
import rag_utils as ru
import wiki_engine as wiki

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(config.DATA_DIR, 'kpage_batch_state.json')
LOCK = os.path.join(config.DATA_DIR, '.kpage_batch.lock')
LOG = os.path.join(config.LOG_DIR, 'kpage_batch.log')
WORKERS = int(os.environ.get('RAG_KPAGE_WORKERS', '3'))
_state_lock = threading.Lock()


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    # stdout 已重定向到同一日志时避免重复写入
    try:
        a = os.fstat(1)
        b = os.stat(LOG)
        same = (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)
    except OSError:
        same = False
    if not same:
        with _state_lock:
            with open(LOG, 'a', encoding='utf-8') as f:
                f.write(line + '\n')


def existing_sources():
    out = set()
    for f in glob.glob(os.path.join(config.KPAGE_DIR, '*.json')):
        d = ru.read_json(f, None)
        if isinstance(d, dict) and d.get('source'):
            out.add(str(d['source']))
    return out


def targets():
    """返回待生成知识页的绝对路径列表(已入库文档优先)。"""
    done = existing_sources()
    srcs = []
    try:
        db = wiki.get_db()
        if 'documents' in db.table_names():
            df = db.open_table('documents').to_pandas()
            srcs = [s for s in df[df['doc_type'] != 'conversation']['source'].dropna().unique().tolist()]
    except Exception as e:
        log(f'读取向量来源失败: {e}')
    # 已编译但尚未进向量库的文档也生成知识页(扩大覆盖)
    try:
        ns = ru.read_json(os.path.join(config.DATA_DIR, 'night_state.json'), {}) or {}
        for p in ns.get('compiled', []) or []:
            if not isinstance(p, str):
                continue
            try:
                rel = os.path.relpath(p, config.WORKDOCS_DIR) if os.path.isabs(p) else p
            except ValueError:
                continue
            if rel not in done and os.path.isfile(os.path.join(config.WORKDOCS_DIR, rel)):
                srcs.append(rel)
    except Exception as e:
        log(f'读取已编译清单失败: {e}')
    rels = []
    missing = []
    for s in sorted(set(str(x) for x in srcs)):
        rel = s
        if rel.startswith('2026-12/'):
            # 上传文档副本, 对应 sources/workdocs 同名文件
            rel = os.path.basename(rel)
        if rel in done:
            continue
        p = os.path.join(config.WORKDOCS_DIR, rel)
        if os.path.isfile(p):
            rels.append(p)
        else:
            missing.append(s)
    # 知识页状态里已标记 done 的文件也跳过
    st = ru.read_json(STATE, {}) or {}
    failed = set(st.get('failed', []))
    rels = [p for p in rels if p not in failed and os.path.basename(p) not in failed]
    return rels, missing


def save_state(ok, fail, total, done_count, started):
    with _state_lock:
        st = ru.read_json(STATE, {}) or {}
        st.setdefault('done', [])
        st.setdefault('failed', [])
        st['done'] = list(dict.fromkeys(st['done']))
        st['failed'] = list(dict.fromkeys(st['failed']))
        st.update({'updated': time.strftime('%Y-%m-%d %H:%M:%S'),
                   'last_run': {'ok': ok, 'fail': fail, 'total': total,
                                'covered': done_count, 'elapsed_s': round(time.time() - started, 1)},
                   'pid': os.getpid()})
        ru.write_json(STATE, st)


def main():
    try:
        lock = ru.FileLock(LOCK, timeout=0)
        lock.acquire()
    except TimeoutError:
        print('已有知识页批量任务在运行', flush=True)
        return
    try:
        t0 = time.time()
        todo, missing = targets()
        limit = 0
        if len(sys.argv) > 1:
            try:
                limit = int(sys.argv[1])
            except ValueError:
                limit = 0
        if limit > 0:
            todo = todo[:limit]
        log(f'=== 知识页批量生成 === 待生成={len(todo)} 缺原文={len(missing)} 并发={WORKERS} limit={limit}')
        if missing:
            log(f'缺原文样例: {missing[:5]}')
        st = ru.read_json(STATE, {}) or {}
        done = set(st.get('done', []))
        failed = set(st.get('failed', []))
        ok = fail = 0
        done_count = 0

        def work(path):
            import knot
            return path, knot.gen_page(path)

        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futs = {ex.submit(work, p): p for p in todo}
            for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
                path = futs[fut]
                try:
                    _, page = fut.result()
                    out = os.path.join(config.KPAGE_DIR, page['id'] + '.json')
                    ru.write_json(out, page)
                    with _state_lock:
                        st = ru.read_json(STATE, {}) or {}
                        st.setdefault('done', []).append(path)
                        st['done'] = list(dict.fromkeys(st['done']))
                        st['failed'] = [x for x in st.get('failed', []) if x != path]
                        st['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
                        ru.write_json(STATE, st)
                    done.add(path)
                    ok += 1
                    done_count += 1
                    q = (page.get('quality') or {}).get('score')
                    log(f'[{i}/{len(todo)}] ✓ {page["title"][:26]} ({len(page["points"])}要点 质量{q})')
                except Exception as e:
                    with _state_lock:
                        st = ru.read_json(STATE, {}) or {}
                        st.setdefault('failed', []).append(path)
                        st['failed'] = list(dict.fromkeys(st['failed']))
                        st['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
                        ru.write_json(STATE, st)
                    failed.add(path)
                    fail += 1
                    log(f'[{i}/{len(todo)}] ✗ {os.path.basename(path)[:38]} {str(e)[:80]}')
                if i % 10 == 0:
                    save_state(ok, fail, len(todo), len(existing_sources()), t0)
        save_state(ok, fail, len(todo), len(existing_sources()), t0)
        log(f'=== 完成 === 成功={ok} 失败={fail} 现有知识页={len(existing_sources())} '
            f'耗时={(time.time() - t0) / 60:.1f}min')
    finally:
        try:
            lock.release()
        except Exception:
            pass


if __name__ == '__main__':
    main()
