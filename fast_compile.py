#!/usr/bin/env python3
"""快速文档编译: 并行解析文本型文档 -> LLM抽取 -> 合并图谱。

与 night_worker 的区别:
- 跳过 .doc/.wps 与默认 OCR, 避免单个扫描件阻塞整批
- 3 线程并行解析 + LLM 调用, 主线程串行合并图谱, 保证一致性
- 适合在有限时间内扩大编译覆盖
"""
import os
import sys
import json
import time
import concurrent.futures

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')
os.environ.setdefault('OMP_NUM_THREADS', '4')

import config
import docroots
import rag_utils as ru
import wiki_compiler as wc
import llm_client
import night_worker as nw

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(config.DATA_DIR, 'night_state.json')
LOCK = os.path.join(config.DATA_DIR, '.night_worker.lock')
LOG = os.path.join(config.LOG_DIR, 'fast_compile.log')
EXTS = ('.docx', '.doc', '.pdf', '.xlsx', '.xls', '.pptx', '.ppt', '.wps',
        '.md', '.markdown', '.txt', '.csv', '.html', '.htm')
WORKERS = int(os.environ.get('RAG_COMPILE_WORKERS', '3'))
MAX_ATTEMPTS = 3


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    try:
        a = os.fstat(1)
        b = os.stat(LOG)
        same = (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)
    except OSError:
        same = False
    if not same:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(line + '\n')


def read_text(path):
    ext = os.path.splitext(path)[1].lower()
    # S-700：上传白名单/批量入库支持这些文本格式；此前只走 doc_pipeline 的
    # markitdown（最小依赖里没有），txt/md 又不在候选里，导致快编任务报 0 篇。
    if ext in ('.md', '.markdown', '.txt', '.csv'):
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read()
        except OSError:
            return ''
    if ext in ('.html', '.htm'):
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                raw = f.read()
            import re as _re
            raw = _re.sub(r'(?is)<(script|style).*?</\1>', ' ', raw)
            return _re.sub(r'(?s)<[^>]+>', ' ', raw)
        except OSError:
            return ''
    if ext == '.pdf':
        try:
            import pymupdf
            doc = pymupdf.open(path)
            pages = min(len(doc), 80)
            text = '\n'.join(doc.load_page(i).get_text('text') for i in range(pages))
            doc.close()
            if len(text.strip()) >= 100:
                return text
        except Exception:
            pass
    # S-631：文档管线走「无 OCR」解析。旧实现只试 markitdown，但运行环境没有装它
    # （不在最小依赖里），docx/xlsx/pptx 全被当成空文本 → 内容过短。
    # convert_to_md 在 markitdown 缺失/为空时会直读 OOXML 部件；allow_ocr=False
    # 保持 fast_compile「跳过扫描件 OCR」的原意，不引入额外耗时。
    try:
        import doc_pipeline
        return doc_pipeline.convert_to_md(path, allow_ocr=False) or ''
    except Exception as e:
        ru.log.info('fast parse fail %s: %s', os.path.basename(path), str(e)[:100])
        return ''


def extract(path):
    content = read_text(path)
    if not content or len(content.strip()) < 100:
        raise ValueError('内容过短')
    name = os.path.basename(path)
    resp = llm_client.chat(
        [{'role': 'system', 'content': nw.EXTRACT_PROMPT},
         {'role': 'user', 'content': f'文档名：{name}\n\n内容：\n{content[:4000]}'}],
        model='deepseek-flash', temperature=0.2, max_tokens=3000)
    data = nw.parse_json(resp)
    if not data:
        raise ValueError('JSON解析失败')
    return path, name, content, data


def apply_one(graph, path, name, content, data):
    src_id = nw.source_node_id(graph, path)
    try:
        src_rel = docroots.rel_of(path) or os.path.relpath(path, config.WORKDOCS_DIR)
    except ValueError:          # Windows 跨盘符：图节点退回绝对路径
        src_rel = path
    wc.add_node(graph, src_id, 'source', name, {'path': src_rel})
    ent = con = rel = 0
    for e in (data.get('entities') or [])[:10]:
        if not isinstance(e, dict):
            continue
        n = (e.get('name') or '').strip()
        if not n:
            continue
        nid = 'ent:' + wc.slug(n)
        wc.add_node(graph, nid, 'entity', n, {'desc': e.get('desc', '')})
        wc.add_edge(graph, src_id, nid, 'mentions')
        ent += 1
    for c in (data.get('concepts') or [])[:8]:
        if not isinstance(c, dict):
            continue
        n = (c.get('name') or '').strip()
        if not n:
            continue
        nid = 'con:' + wc.slug(n)
        wc.add_node(graph, nid, 'concept', n, {'desc': c.get('desc', '')})
        wc.add_edge(graph, src_id, nid, 'mentions')
        con += 1
    name2id = {}
    for nd in graph['nodes'].values():
        name2id.setdefault(nd['label'], nd['id'])
    for r in (data.get('relations') or [])[:12]:
        if not isinstance(r, dict):
            continue
        a = name2id.get((r.get('from') or '').strip())
        b = name2id.get((r.get('to') or '').strip())
        if a and b and a != b:
            wc.add_edge(graph, a, b, r.get('type') or 'related')
            rel += 1
    return ent, con, rel


def candidates(state):
    done = set(state.get('compiled', []))
    attempts = state.get('failed_attempts', {}) or {}
    out = []
    for p, _rel in docroots.walk():
        if not p.lower().endswith(EXTS):
            continue
        try:
            if os.path.getsize(p) == 0:
                continue
        except OSError:
            continue
        if p in done or attempts.get(p, 0) >= MAX_ATTEMPTS:
            continue
        out.append(p)
    # 优先较小的文本型文档, 快速扩大覆盖面
    out.sort(key=lambda p: os.path.getsize(p))
    return out


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    deadline = float(sys.argv[2]) if len(sys.argv) > 2 else 45
    try:
        lock = ru.FileLock(LOCK, timeout=0)
        lock.acquire()
    except TimeoutError:
        log('已有编译任务在运行, 退出')
        return
    try:
        t0 = time.time()
        state = nw.load_state()
        graph = wc.load_graph()
        all_candidates = candidates(state)
        todo = all_candidates[:limit]
        # 首页「进图谱（知识编译）N / total」用 night_state 的 compiled+backlog+dead。
        # fast_compile 以前只补 compiled，不写 backlog：第一次跑完后 UI 就显示
        # 7/7（100%）「已全部编完」，但其实还有 222 篇没编（2026-12-27 审计 S-641）。
        # 与 night_worker 同口径先写一次，结束时再按真实剩余量刷新。
        state['backlog'] = len(all_candidates)
        nw.save_state(state)
        log(f'=== 快速编译 === 待处理={len(todo)} 已编译={len(state.get("compiled", []))} '
            f'并发={WORKERS}')
        ok = fail = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futs = {ex.submit(extract, p): p for p in todo}
            for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
                path = futs[fut]
                if (time.time() - t0) / 60 > deadline:
                    log(f'达到时间上限 {deadline}min, 停止提交新任务')
                    for f in futs:
                        f.cancel()
                    break
                try:
                    p, name, content, data = fut.result()
                    e, c, r = apply_one(graph, p, name, content, data)
                    state.setdefault('compiled', []).append(p)
                    state['compiled'] = list(dict.fromkeys(state['compiled']))
                    state.get('failed', []).remove(p) if p in state.get('failed', []) else None
                    state.setdefault('failed_attempts', {}).pop(p, None)
                    ok += 1
                    log(f'[{i}/{len(todo)}] ✓ {name[:44]} 实体{e} 概念{c} 关系{r}')
                except Exception as e:
                    state.setdefault('failed', []).append(path)
                    state['failed'] = list(dict.fromkeys(state['failed']))
                    att = state.setdefault('failed_attempts', {})
                    att[path] = att.get(path, 0) + 1
                    fail += 1
                    log(f'[{i}/{len(todo)}] ✗ {os.path.basename(path)[:40]} {str(e)[:70]}')
                if i % 15 == 0:
                    wc.save_graph(graph)
                    state['failed_attempts'] = state.get('failed_attempts', {})
                    state['backlog'] = len(candidates(state))
                    state['runs'] = state.get('runs', 0) + 1
                    nw.save_state(state)
                    log(f'进度 {i}/{len(todo)} 成功{ok} 失败{fail} 节点{len(graph["nodes"])}')
        wc.save_graph(graph)
        state['failed_attempts'] = state.get('failed_attempts', {})
        state['backlog'] = len(candidates(state))
        state['dead'] = sum(
            1 for a in (state.get('failed_attempts') or {}).values()
            if int(a or 0) >= MAX_ATTEMPTS)
        state['runs'] = state.get('runs', 0) + 1
        nw.save_state(state)
        log(f'=== 完成 === 成功{ok} 失败{fail} 节点{len(graph["nodes"])} '
            f'边{len(graph["edges"])} 耗时{(time.time() - t0) / 60:.1f}min')
    finally:
        try:
            lock.release()
        except Exception:
            pass


if __name__ == '__main__':
    main()
