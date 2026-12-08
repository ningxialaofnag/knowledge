#!/usr/bin/env python3
"""数据一致性审计 / 修复工具

用法:
    ./venv/bin/python audit_consistency.py            # 输出一致性报告 JSON
    ./venv/bin/python audit_consistency.py --fix      # 修复可安全自动修复的问题
    ./venv/bin/python audit_consistency.py --clean-tests  # 清理测试文档的向量记录
"""
import os, sys, json, glob, time, shutil, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')

import config
import rag_utils as ru

REPORT_CACHE = {'ts': 0, 'data': None}
CACHE_TTL = 60
TEST_SOURCES = ['test_doc.docx', 'test_pdf.pdf', 'test_upload.txt', '技术方案示例.md']
CANDIDATE_EXTS = ('.docx', '.doc', '.pdf', '.xlsx', '.pptx', '.wps')


def _workdocs_info():
    names = collections.Counter()
    total = 0
    empty = 0
    for _dp, dns, fns in os.walk(config.WORKDOCS_DIR):
        dns[:] = [d for d in dns if not d.startswith('_')]
        for fn in fns:
            if fn.startswith('~$') or fn.startswith('.'):
                continue
            if fn.lower().endswith(CANDIDATE_EXTS):
                p = os.path.join(_dp, fn)
                try:
                    if os.path.getsize(p) == 0:
                        empty += 1
                        continue
                except OSError:
                    continue
                total += 1
                names[fn] += 1
    return total, names, empty


def report(include_conv_db=False):
    now = time.time()
    if REPORT_CACHE['data'] is not None and now - REPORT_CACHE['ts'] < CACHE_TTL:
        return REPORT_CACHE['data']

    import wiki_engine as wiki
    import wiki_compiler as wc

    st = wiki.stats(fresh=True)
    sources = wiki.all_sources()
    g = wc.load_graph()
    nodes = g['nodes']
    edges = g['edges']
    node_ids = set(nodes)
    wd_total, wd_names, wd_empty = _workdocs_info()

    type_counts = collections.Counter(n.get('type', 'unknown') for n in nodes.values())
    self_loops = [e for e in edges if e.get('from') == e.get('to')]
    dangling = [e for e in edges if e.get('from') not in node_ids or e.get('to') not in node_ids]
    src_nodes = {n.get('label') for n in nodes.values() if n.get('type') == 'source'}
    orphan_src = sorted(x for x in src_nodes if x not in wd_names)
    vector_names = {os.path.basename(s) for s in sources if not str(s).startswith('对话/')}
    graph_only = sorted(src_nodes - vector_names)
    vector_only = sorted(vector_names - src_nodes)

    kpages = []
    for f in glob.glob(os.path.join(config.KPAGE_DIR, '*.json')):
        d = ru.read_json(f, None)
        if isinstance(d, dict):
            kpages.append(d)
    missing_kpage_src = []
    try:
        from kpage_quality import source_text_for_page
        for p in kpages:
            if not source_text_for_page(p):
                missing_kpage_src.append(p.get('source_name') or p.get('id'))
    except Exception as e:
        missing_kpage_src.append(f'检查失败: {e}')

    conv_days = []
    for f in sorted(glob.glob(os.path.join(config.CONV_DIR, '*.json'))):
        msgs = ru.read_json(f, []) or []
        conv_days.append({'day': os.path.basename(f)[:-5], 'count': len(msgs)})

    warnings = []
    if self_loops:
        warnings.append(f'图谱存在 {len(self_loops)} 条自环边')
    if dangling:
        warnings.append(f'图谱存在 {len(dangling)} 条悬空边')
    if orphan_src:
        warnings.append(f'图谱存在 {len(orphan_src)} 个无对应文件的来源节点')
    if vector_only:
        warnings.append(f'向量库存在 {len(vector_only)} 个图谱未覆盖的文档')
    if missing_kpage_src:
        warnings.append(f'{len(missing_kpage_src)} 个知识页找不到原文')

    data = {
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'vector': {'docs': st.get('sources', 0), 'chunks': st.get('chunks', 0),
                   'sources_total': len(sources)},
        'workdocs': {'candidate_total': wd_total, 'unique_basenames': len(wd_names), 'zero_byte': wd_empty},
        'graph': {'nodes': len(nodes), 'edges': len(edges), 'types': dict(type_counts),
                  'self_loops': len(self_loops), 'dangling_edges': len(dangling),
                  'orphan_source_nodes': len(orphan_src)},
        'reconcile': {'graph_only_sources': len(graph_only),
                      'vector_only_docs': len(vector_only),
                      'graph_only_sample': graph_only[:10],
                      'vector_only_sample': vector_only[:10]},
        'kpages': {'total': len(kpages), 'missing_source': missing_kpage_src},
        'conversations': {'days': len(conv_days), 'messages': sum(d['count'] for d in conv_days),
                          'detail': conv_days},
        'warnings': warnings,
    }
    REPORT_CACHE.update({'ts': now, 'data': data})
    try:
        ru.write_json(os.path.join(config.DATA_DIR, 'consistency_report.json'), data, indent=1)
    except OSError:
        pass
    return data


def fix_graph():
    """清理自环边和悬空边(先备份)。"""
    import wiki_compiler as wc
    g = wc.load_graph()
    ts = time.strftime('%Y%m%d_%H%M%S')
    backup = os.path.join(config.DATA_DIR, f'graph.json.bak.{ts}')
    try:
        shutil.copy2(os.path.join(config.DATA_DIR, 'graph.json'), backup)
    except OSError:
        backup = None
    ids = set(g['nodes'])
    before = len(g['edges'])
    g['edges'] = [e for e in g['edges']
                  if e.get('from') != e.get('to') and e.get('from') in ids and e.get('to') in ids]
    removed = before - len(g['edges'])
    if removed:
        wc.save_graph(g)
    return {'removed_edges': removed, 'backup': backup}


def fix_night_state():
    """去重编译状态并清理已不存在的路径。"""
    p = os.path.join(config.DATA_DIR, 'night_state.json')
    s = ru.read_json(p, None)
    if not isinstance(s, dict):
        return {'ok': False, 'error': 'state 不存在'}
    ts = time.strftime('%Y%m%d_%H%M%S')
    try:
        shutil.copy2(p, p + f'.bak.{ts}')
    except OSError:
        pass
    before = (len(s.get('compiled', [])), len(s.get('failed', [])))
    s['compiled'] = [x for x in dict.fromkeys(s.get('compiled', [])) if os.path.exists(x)]
    s['failed'] = [x for x in dict.fromkeys(s.get('failed', [])) if os.path.exists(x)]
    attempts = s.get('failed_attempts', {}) or {}
    s['failed_attempts'] = {k: v for k, v in attempts.items() if os.path.exists(k)}
    ru.write_json(p, s)
    return {'ok': True, 'compiled': [before[0], len(s['compiled'])],
            'failed': [before[1], len(s['failed'])]}


def clean_test_sources():
    """删除测试文档对应的向量记录, 并把测试文件移出 workdocs。"""
    import wiki_engine as wiki
    removed = []
    for src in wiki.all_sources():
        base = os.path.basename(src)
        if base in TEST_SOURCES:
            wiki.delete_source(src)
            removed.append(src)
    moved = []
    excluded = os.path.join(config.SOURCES_DIR, '_excluded')
    os.makedirs(excluded, exist_ok=True)
    for name in TEST_SOURCES:
        p = os.path.join(config.WORKDOCS_DIR, name)
        if os.path.isfile(p):
            dst = os.path.join(excluded, name)
            if os.path.exists(dst):
                dst = dst + '.dup.' + time.strftime('%H%M%S')
            shutil.move(p, dst)
            moved.append(dst)
    return {'removed_vector_sources': removed, 'moved_files': moved}


def main():
    if '--clean-tests' in sys.argv:
        print(json.dumps(clean_test_sources(), ensure_ascii=False, indent=2))
    if '--fix' in sys.argv:
        print(json.dumps({'graph': fix_graph(), 'night_state': fix_night_state()},
                         ensure_ascii=False, indent=2))
    if not any(x in sys.argv for x in ('--fix', '--clean-tests')):
        print(json.dumps(report(), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
