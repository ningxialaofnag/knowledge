#!/usr/bin/env python3
"""批量入库 - 后台跑，进度可查"""
import os, sys, json, time, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SKIP_DIRS = {'_excluded'}
EXTS = ('.docx','.doc','.pdf','.xlsx','.pptx','.wps')

def collect(root):
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith('_')]
        for fn in filenames:
            if fn.lower().endswith(EXTS) and not fn.startswith('~$') and not fn.startswith('.'):
                files.append(os.path.join(dirpath, fn))
    return sorted(files)

def main():
    root = sys.argv[1] if len(sys.argv) > 1 else 'sources/workdocs'
    prog_file = 'data/batch_progress.json'
    os.makedirs('data', exist_ok=True)

    # 断点续跑
    done = set()
    if os.path.exists(prog_file):
        try:
            done = set(json.load(open(prog_file, encoding='utf-8')).get('done', []))
        except Exception: pass

    files = collect(root)
    todo = [f for f in files if f not in done]
    print(f"[batch] total={len(files)} done={len(done)} todo={len(todo)}", flush=True)

    import doc_pipeline
    ok = fail = 0
    t0 = time.time()
    for i, f in enumerate(todo, 1):
        try:
            r = doc_pipeline.ingest_file(f, keep_original=False)
            if r.get('ok'):
                ok += 1
            else:
                fail += 1
            done.add(f)
        except Exception as e:
            fail += 1
            done.add(f)
        # 每10个保存进度
        if i % 10 == 0 or i == len(todo):
            el = time.time() - t0
            rate = i / el if el > 0 else 0
            eta = (len(todo) - i) / rate / 60 if rate > 0 else 0
            json.dump({'done': sorted(done), 'ok': ok, 'fail': fail,
                       'last': f, 'updated': time.strftime('%Y-%m-%d %H:%M:%S')},
                      open(prog_file, 'w', encoding='utf-8'), ensure_ascii=False)
            print(f"[batch] {i}/{len(todo)} ok={ok} fail={fail} "
                  f"rate={rate:.2f}/s eta={eta:.0f}min", flush=True)

    print(f"[batch] COMPLETE ok={ok} fail={fail} elapsed={time.time()-t0:.0f}s", flush=True)

if __name__ == '__main__':
    main()
