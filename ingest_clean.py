#!/usr/bin/env python3
"""干净的增量入库: 用向量库真实来源做去重, 处理一份打印一份"""
import os, sys, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE','1')

BASE=os.path.dirname(os.path.abspath(__file__))
SRC=os.path.join(BASE,'sources/workdocs')
EXTS=('.docx','.doc','.pdf','.pptx','.xlsx','.wps')

import doc_pipeline
import wiki_engine as wiki

def real_sources():
    """从向量库取真实已入库来源(相对路径集合)"""
    try:
        srcs = wiki.all_sources()
    except Exception:
        srcs = []
    return set(os.path.basename(s) for s in srcs)

def collect():
    out=[]
    for dp,dns,fns in os.walk(SRC):
        dns[:]=[d for d in dns if not d.startswith('_')]
        for fn in fns:
            if fn.lower().endswith(EXTS) and not fn.startswith('~$'):
                out.append(os.path.join(dp,fn))
    out.sort()
    return out

def main(limit=20):
    have = real_sources()
    allfiles = collect()
    todo = [f for f in allfiles if os.path.basename(f) not in have]
    print(f'[start] 总文件={len(allfiles)} 已入库={len(have)} 待处理={len(todo)}', flush=True)
    todo = todo[:limit]
    ok=fail=0
    for i,f in enumerate(todo,1):
        name=os.path.basename(f)
        t0=time.time()
        try:
            r = doc_pipeline.ingest_file(f, keep_original=False, allow_ocr=True)
            if r.get('ok'):
                ok+=1
                print(f'[{i}/{len(todo)}] ✓ {name[:50]} | {r.get("chunks")}块 {time.time()-t0:.0f}s', flush=True)
            else:
                fail+=1
                print(f'[{i}/{len(todo)}] ✗ {name[:50]} | {r.get("error","")[:40]}', flush=True)
        except Exception as e:
            fail+=1
            print(f'[{i}/{len(todo)}] ✗ {name[:50]} | {str(e)[:40]}', flush=True)
    print(f'[done] 成功={ok} 失败={fail}', flush=True)
    # 打印真实总量
    try:
        print(f'[total] 向量库现有文档={len(real_sources())}', flush=True)
    except Exception:
        pass

if __name__=='__main__':
    main(int(sys.argv[1]) if len(sys.argv)>1 else 20)
