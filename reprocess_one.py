#!/usr/bin/env python3
"""重新处理单个异常文档: 重置失败计数 -> 解析/入库 -> 生成知识页。

后台进程运行, 由 /api/reprocess 启动。串行化图谱/状态写入, 避免与夜间任务互踩。
"""
import os
import sys
import json
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')

import config
import rag_utils as ru

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(config.DATA_DIR, 'night_state.json')
RSTATE = os.path.join(config.DATA_DIR, 'reprocess_state.json')
RLOCK = os.path.join(config.DATA_DIR, '.reprocess_state.lock')


def set_state(rel, **kw):
    try:
        with ru.FileLock(RLOCK, timeout=30):
            d = ru.read_json(RSTATE, {}) or {}
            cur = d.get(rel) or {}
            cur.update(kw)
            cur['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
            d[rel] = cur
            # 只保留最近 200 条
            if len(d) > 200:
                items = sorted(d.items(), key=lambda x: str(x[1].get('updated', '')))
                d = dict(items[-200:])
            ru.write_json(RSTATE, d)
    except Exception as e:
        ru.log.warning('写重新处理状态失败: %s', e)


def main():
    if len(sys.argv) < 2:
        print('用法: reprocess_one.py <相对路径>', flush=True)
        return 2
    rel = sys.argv[1]
    try:
        full = ru.ensure_under(os.path.join(config.WORKDOCS_DIR, rel), config.WORKDOCS_DIR)
    except (ValueError, OSError) as e:
        print(f'非法路径: {e}', flush=True)
        return 2
    if not os.path.isfile(full):
        print(f'文件不存在: {full}', flush=True)
        return 2
    set_state(rel, status='running', started=time.strftime('%Y-%m-%d %H:%M:%S'),
              pid=os.getpid(), error=None, result=None)
    print(f'[reprocess] 开始 {rel}', flush=True)

    # 重处理只写向量库/知识页, 不写图谱, 因此可与夜间编译并行;
    # 用独立锁避免同一文档被重复处理。
    lock = None
    try:
        lock = ru.FileLock(os.path.join(config.DATA_DIR, '.reprocess.lock'), timeout=0)
        lock.acquire()
    except TimeoutError:
        set_state(rel, status='error', error='已有重新处理任务在运行, 请稍后重试')
        print('[reprocess] 已有重处理任务, 退出', flush=True)
        return 3

    try:
        ns = ru.read_json(STATE, {}) or {}
        failed = [p for p in (ns.get('failed') or [])
                  if not (os.path.basename(p) == os.path.basename(rel) and p.endswith(rel))]
        ns['failed'] = failed
        attempts = ns.get('failed_attempts') or {}
        for k in list(attempts):
            if k == full or k.endswith(rel):
                attempts.pop(k, None)
        ns['failed_attempts'] = attempts
        ru.write_json(STATE, ns)

        import doc_pipeline
        res = doc_pipeline.ingest_file(full, keep_original=False, allow_ocr=True)
        if not res.get('ok'):
            err = res.get('error') or '解析失败'
            ns = ru.read_json(STATE, {}) or {}
            if full not in (ns.get('failed') or []):
                ns.setdefault('failed', []).append(full)
            ns.setdefault('failed_attempts', {})[full] = 3
            ru.write_json(STATE, ns)
            set_state(rel, status='error', error=str(err)[:200], finished=time.strftime('%Y-%m-%d %H:%M:%S'))
            print(f'[reprocess] 失败: {err}', flush=True)
            return 1

        ns = ru.read_json(STATE, {}) or {}
        if full not in (ns.get('compiled') or []):
            ns.setdefault('compiled', []).append(full)
        ns['compiled'] = list(dict.fromkeys(ns.get('compiled') or []))
        ru.write_json(STATE, ns)

        kpage_result = None
        try:
            import knot
            page = knot.gen_page(full)
            out = os.path.join(config.KPAGE_DIR, page['id'] + '.json')
            ru.write_json(out, page)
            kpage_result = {'id': page['id'], 'title': page.get('title'),
                            'score': (page.get('quality') or {}).get('score')}
        except Exception as e:
            ru.log.warning('重新处理生成知识页失败: %s', e)
            kpage_result = {'error': str(e)[:120]}

        set_state(rel, status='done', result=res, kpage=kpage_result,
                  finished=time.strftime('%Y-%m-%d %H:%M:%S'), error=None)
        print(f'[reprocess] 完成: {rel} chunks={res.get("chunks")}', flush=True)
        return 0
    finally:
        if lock:
            try:
                lock.release()
            except Exception:
                pass


if __name__ == '__main__':
    sys.exit(main())
