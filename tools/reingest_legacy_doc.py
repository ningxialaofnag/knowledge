#!/usr/bin/env python3
"""把 .doc/.wps 老格式资料按新解析器(catdoc/antiword)重新入库。

背景: 早期只装了 olefile 兜底, 解析出来的每篇开头都夹着 OLE 二进制垃圾
(如 "ꗬÁ袉Љ倔"), 写进了向量库第一个 chunk。装好 catdoc/antiword 后重跑一遍,
把这批来源整个替换成干净文本。

用法:
  ./venv/bin/python tools/reingest_legacy_doc.py [--limit N] [--dry-run]

状态存在 data/reingest_doc_state.json, 可中断续跑; 已处理过的不会重复。
"""
import os
import sys
import json
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)
sys.path.insert(0, BASE)

# 直接跑 `python tools/xxx.py` 时，sys.path[0] 是 tools/ —— 而 tools/profile.py
# 会顶掉标准库的 profile，导致 torch 加载 cProfile 时报
# `AttributeError: module 'profile' has no attribute 'run'`，
# 外层只看到 "Could not import module 'PreTrainedModel'"。
# 把脚本目录从 sys.path 摘掉，只留仓库根（tools 包仍可 `import tools.xxx`）。
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path
               if os.path.abspath(p or os.getcwd()) != _HERE]

import config
import doc_pipeline
import wiki_engine as wiki

STATE = os.path.join(config.DATA_DIR, 'reingest_doc_state.json')
LEGACY = ('.doc', '.wps')
MIN_TEXT = 120


def load_state():
    if os.path.exists(STATE):
        try:
            with open(STATE, encoding='utf-8') as f:
                d = json.load(f)
            d.setdefault('done', [])
            d.setdefault('failed', {})
            return d
        except Exception:
            pass
    return {'done': [], 'failed': {}}


def save_state(st):
    st['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def resolve_source(rel, meta):
    """相对 source 名 -> 磁盘绝对路径"""
    cand = []
    if isinstance(meta, dict):
        o = meta.get('original')
        if o:
            cand.append(o)
    cand.append(os.path.join(config.WORKDOCS_DIR, rel))
    for c in cand:
        if c and os.path.isfile(c):
            return c
    return None


def main():
    limit = 0
    dry = False
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == '--limit' and i + 1 < len(args):
            limit = int(args[i + 1])
        if a == '--dry-run':
            dry = True

    st = load_state()
    done = set(st['done'])

    # 预热编码器：transformers 的懒加载在本机首次「边查库边加载」时偶发
    # `Could not import module 'PreTrainedModel'`，预热一次后本进程内不再复现。
    try:
        wiki.get_model().encode(['预热'], show_progress_bar=False)
    except Exception as e:                      # noqa: BLE001
        print('[reingest] 编码器预热失败: %s' % str(e)[:120], flush=True)

    t = wiki.get_db().open_table(wiki.table_name())
    rows = t.search().where("source LIKE '%.doc' OR source LIKE '%.wps'").to_pandas()
    sources = {}
    for _, r in rows.iterrows():
        s = str(r['source'])
        if s not in sources:
            try:
                meta = json.loads(r['meta']) if isinstance(r['meta'], str) else (r['meta'] or {})
            except Exception:
                meta = {}
            sources[s] = meta
    todo = [s for s in sorted(sources) if s not in done]
    print('[reingest] 库内 .doc/.wps 来源 %d 个, 已完成 %d, 本轮待处理 %d'
          % (len(sources), len(done), len(todo)), flush=True)

    ok = fail = 0
    for i, rel in enumerate(todo, 1):
        path = resolve_source(rel, sources[rel])
        if not path:
            st['failed'][rel] = '文件不存在'
            continue
        try:
            text = doc_pipeline.convert_to_md(path, allow_ocr=False) or ''
            if len(text.strip()) < MIN_TEXT:
                st['failed'][rel] = '文本过短(%d)' % len(text.strip())
                continue
            if dry:
                print('[dry] %s -> %d 字 | %s' % (os.path.basename(rel), len(text),
                                                  text[:60].replace('\n', ' ')), flush=True)
                ok += 1
                if limit and i >= limit:
                    break
                continue
            ext = os.path.splitext(rel)[1].lstrip('.').lower()
            meta = dict(sources[rel] or {})
            meta['original'] = path
            meta['filename'] = os.path.basename(path)
            # 注意：绝不能先 delete_source 再 ingest。
            # wiki.ingest() 内部已经在写锁里做了「删旧版本 + 写新版本」的原子覆盖，
            # 外面再删一次，一旦 ingest 抛异常（模型加载失败/显存不足/磁盘满），
            # 旧数据已经被删、新数据没写进去 —— 文档会从检索结果里直接消失。
            # 2026-12-07 就是这么丢了 18 篇（见 docs/ISSUES.md）。
            wiki.ingest(text, rel, ext, meta)
            st['done'].append(rel)
            st['failed'].pop(rel, None)
            ok += 1
            print('[%d/%d] ✓ %s (%d 字)' % (i, len(todo), os.path.basename(rel)[:46], len(text)), flush=True)
        except Exception as e:
            fail += 1
            st['failed'][rel] = str(e)[:200]
            print('[%d/%d] ✗ %s %s' % (i, len(todo), os.path.basename(rel)[:40], str(e)[:80]), flush=True)
        if i % 20 == 0:
            save_state(st)
        if limit and i >= limit:
            print('[reingest] 达到本轮上限 %d, 先停' % limit, flush=True)
            break
    save_state(st)
    print('[reingest] 结束 成功%d 失败%d 累计完成%d' % (ok, fail, len(st['done'])), flush=True)


if __name__ == '__main__':
    main()
