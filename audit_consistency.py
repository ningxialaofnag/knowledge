#!/usr/bin/env python3
"""数据一致性审计 / 修复工具

用法:
    ./venv/bin/python audit_consistency.py            # 输出一致性报告 JSON
    ./venv/bin/python audit_consistency.py --fix      # 修复可安全自动修复的问题
    ./venv/bin/python audit_consistency.py --fix-orphans  # 下架文件已不存在的旧向量来源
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


def _workdocs_info():
    """按 docroots 扫有效资料（和 insights.inventory 同一套扩展名/多目录）。"""
    import insights
    import docroots
    names = collections.Counter()
    total = 0
    empty = 0
    for p, rel in docroots.walk():
        fn = os.path.basename(p)
        if fn.startswith('~$') or fn.startswith('.'):
            continue
        if not insights.is_document_path(rel):
            continue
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
    import insights

    st = wiki.stats(fresh=True)
    sources = [str(x) for x in wiki.all_sources()]
    inv = insights.inventory(force=True)
    g = wc.load_graph()
    nodes = g['nodes']
    edges = g['edges']
    node_ids = set(nodes)
    wd_total, wd_names, wd_empty = _workdocs_info()

    type_counts = collections.Counter(n.get('type', 'unknown') for n in nodes.values())
    self_loops = [e for e in edges if e.get('from') == e.get('to')]
    dangling = [e for e in edges if e.get('from') not in node_ids or e.get('to') not in node_ids]
    src_nodes = {n.get('label') for n in nodes.values() if n.get('type') == 'source'}
    vector_names = {os.path.basename(s) for s in sources}
    orphan_src = sorted(x for x in src_nodes if x not in vector_names)
    graph_only = sorted(src_nodes - vector_names)
    vector_not_graph = sorted({os.path.basename(s) for s in sources
                               if not s.startswith('对话/')} - src_nodes)
    # 文档清单 vs 向量来源：按相对路径对，不按 basename（同名文件会误判）。
    doc_paths = {str(d.get('path') or '') for d in (inv.get('docs') or [])}
    vector_extra = sorted(set(sources) - doc_paths)
    conv_sources = [s for s in vector_extra if s.startswith('对话/')]
    work_sources = [s for s in vector_extra if s.startswith('素材与成稿/')]
    other_sources = [s for s in vector_extra
                     if not s.startswith(('对话/', '素材与成稿/'))]
    import docroots
    missing_sources = [s for s in other_sources
                       if not os.path.isfile(docroots.abs_of(s))]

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
    if other_sources:
        warnings.append(f'向量库存在 {len(other_sources)} 个非对话/素材来源不在文档清单'
                        f'（缺文件 {len(missing_sources)} 个）')
    if missing_kpage_src:
        warnings.append(f'{len(missing_kpage_src)} 个知识页找不到原文')

    data = {
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'vector': {'docs': int(inv.get('total') or 0),
                   'index_sources': st.get('sources', 0),
                   'chunks': st.get('chunks', 0),
                   'sources_total': len(sources)},
        'workdocs': {'candidate_total': wd_total, 'unique_basenames': len(wd_names),
                     'zero_byte': wd_empty, 'inventory_total': inv.get('total', 0)},
        'graph': {'nodes': len(nodes), 'edges': len(edges), 'types': dict(type_counts),
                  'self_loops': len(self_loops), 'dangling_edges': len(dangling),
                  'orphan_source_nodes': len(orphan_src)},
        'reconcile': {'graph_only_sources': len(graph_only),
                      'vector_only_docs': len(other_sources),
                      'graph_only_sample': graph_only[:10],
                      'vector_only_sample': other_sources[:10],
                      'missing_files': len(missing_sources),
                      'missing_sample': missing_sources[:10],
                      'conversation_sources': len(conv_sources),
                      'work_sources': len(work_sources),
                      'vector_not_in_graph': len(vector_not_graph),
                      'vector_not_in_graph_sample': vector_not_graph[:10]},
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
    """去重编译状态，并按「当前文档清单」清理旧路径。

    旧版按 os.path.exists 判断，会把 sources/2026-12/xxx.docx 这类已经不在
    知识库目录里的历史路径留着（设置显示异常 0，night_state 里却还有 2 条）。
    现在统一用 insights.inventory() 的相对路径判，只保留当前有效资料。
    """
    p = os.path.join(config.DATA_DIR, 'night_state.json')
    s = ru.read_json(p, None)
    if not isinstance(s, dict):
        return {'ok': False, 'error': 'state 不存在'}
    import insights
    import docroots
    doc_paths = {str(d.get('path') or '') for d in (insights.inventory(force=True).get('docs') or [])}

    def _norm(x):
        if not isinstance(x, str):
            return None
        if os.path.isabs(x):
            r = docroots.rel_of(x)
            if r is None:
                try:
                    r = os.path.relpath(x, config.WORKDOCS_DIR).replace(os.sep, '/')
                except ValueError:
                    return None
        else:
            r = x.replace('\\', '/')
        return r

    ts = time.strftime('%Y%m%d_%H%M%S')
    try:
        shutil.copy2(p, p + f'.bak.{ts}')
    except OSError:
        pass
    before = (len(s.get('compiled', [])), len(s.get('failed', [])))
    s['compiled'] = [x for x in dict.fromkeys(s.get('compiled', [])) if _norm(x) in doc_paths]
    s['failed'] = [x for x in dict.fromkeys(s.get('failed', [])) if _norm(x) in doc_paths]
    attempts = s.get('failed_attempts', {}) or {}
    s['failed_attempts'] = {k: v for k, v in attempts.items() if _norm(k) in doc_paths}
    ru.write_json(p, s)
    return {'ok': True, 'compiled': [before[0], len(s['compiled'])],
            'failed': [before[1], len(s['failed'])]}


def fix_orphan_sources():
    """下架「向量库有、文档清单没有、文件也不在盘上」的旧来源。

    只处理非对话/非素材来源；文件还在盘上的一律保留（可能只是扩展名未纳入
    文档清单）。知识页先搬到 data/knowledge_pages/_orphan_<ts>/，向量记录删除；
    同时把清单写进 data/reconcile_orphans_<ts>.json，便于复查。返回摘要。
    """
    import wiki_engine as wiki
    import insights
    import docroots

    inv = insights.inventory(force=True)
    doc_paths = {str(d.get('path') or '') for d in (inv.get('docs') or [])}
    sources = [str(x) for x in wiki.all_sources()]
    extra = [x for x in sources
             if x not in doc_paths and not x.startswith(('对话/', '素材与成稿/'))]
    removable = [x for x in extra if not os.path.isfile(docroots.abs_of(x))]
    kept = [x for x in extra if os.path.isfile(docroots.abs_of(x))]
    ts = time.strftime('%Y%m%d_%H%M%S')

    kpage_files = []
    for f in glob.glob(os.path.join(config.KPAGE_DIR, '*.json')):
        d = ru.read_json(f, None)
        if isinstance(d, dict) and str(d.get('source') or '') in removable:
            kpage_files.append((f, d))
    orphan_dir = os.path.join(config.KPAGE_DIR, '_orphan_' + ts)
    archived = []
    for f, d in kpage_files:
        try:
            os.makedirs(orphan_dir, exist_ok=True)
            dst = os.path.join(orphan_dir, os.path.basename(f))
            shutil.move(f, dst)
            archived.append({'file': os.path.basename(f), 'source': d.get('source')})
        except OSError as e:
            archived.append({'file': os.path.basename(f), 'error': str(e)})

    removed = []
    failed = []
    for src in removable:
        try:
            wiki.delete_source(src)
            removed.append(src)
        except Exception as e:  # noqa: BLE001
            failed.append({'source': src, 'error': str(e)[:120]})

    backup = os.path.join(config.DATA_DIR, 'reconcile_orphans_%s.json' % ts)
    try:
        ru.write_json(backup, {
            'created': time.strftime('%Y-%m-%d %H:%M:%S'),
            'removed_sources': removed, 'kept_sources': kept,
            'failed_sources': failed, 'archived_kpages': archived,
            'kept_note': '文件仍在盘上，未删除；请检查是否应纳入 insights.CANDIDATE_EXTS',
        }, indent=1)
    except OSError:
        backup = ''
    REPORT_CACHE['ts'] = 0
    return {'removed': removed, 'kept': kept, 'failed': failed,
            'archived_kpages': archived, 'backup': backup,
            'kpage_dir': orphan_dir if archived else ''}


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
    if '--fix-orphans' in sys.argv:
        print(json.dumps(fix_orphan_sources(), ensure_ascii=False, indent=2))
    if not any(x in sys.argv for x in ('--fix', '--clean-tests', '--fix-orphans')):
        print(json.dumps(report(), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
