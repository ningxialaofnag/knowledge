# 由 scripts/extract_kb_core.py 从 rag-stack/wiki_compiler.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""LLM Wiki 编译器: 读源文档 -> LLM抽取实体/概念 -> 生成Wiki页 + 关系图"""
import glob
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kb_core import config
from kb_core import rag_utils as ru

VAULT = config.KB_VAULT_DIR
GRAPH_FILE = os.path.join(config.KB_DATA_ROOT, 'graph.json')
GRAPH_LOCK = os.path.join(config.KB_DATA_ROOT, '.graph.write.lock')


def _valid_graph(g):
    return isinstance(g, dict) and isinstance(g.get('nodes'), dict) and isinstance(g.get('edges'), list)


def load_graph():
    """读取图谱; 主文件损坏时自动回退到最近备份。"""
    g = ru.read_json(GRAPH_FILE, None)
    if _valid_graph(g):
        return g
    backups = sorted(glob.glob(GRAPH_FILE + '.bak.*'), reverse=True)
    for p in backups[:3]:
        b = ru.read_json(p, None)
        if _valid_graph(b):
            ru.log.warning('主图谱损坏, 已回退备份 %s', p)
            return b
    return {'nodes': {}, 'edges': []}


def save_graph(g):
    if not _valid_graph(g):
        raise ValueError('图谱结构非法')
    os.makedirs(os.path.dirname(GRAPH_FILE), exist_ok=True)
    with ru.FileLock(GRAPH_LOCK, timeout=120):
        ru.write_json(GRAPH_FILE, g, indent=1)
    # 让星图下一轮轮询就重算（旧图先照发，后台重算完 sig 变了再更新）。
    try:
        import nebula_data
        nebula_data.invalidate()
    except Exception:
        pass
    return GRAPH_FILE


def add_node(g, nid, ntype, label, meta=None):
    if nid not in g['nodes']:
        g['nodes'][nid] = {'id': nid, 'type': ntype, 'label': label,
                           'meta': meta or {}, 'created': time.strftime('%Y-%m-%dT%H:%M:%S')}
    else:
        if meta:
            g['nodes'][nid].setdefault('meta', {}).update(meta)
    return g['nodes'][nid]


def add_edge(g, src, dst, etype, weight=1):
    if not src or not dst or src == dst:
        return
    now = time.strftime('%Y-%m-%dT%H:%M:%S')
    for e in g['edges']:
        if e['from'] == src and e['to'] == dst and e['type'] == etype:
            e['weight'] = e.get('weight', 1) + 1
            e['updated'] = now
            return
    # created/updated 是给 nebula_data 的「最近变化」抽样用的：LLM 新加或修正的
    # 逻辑关系（权重常常只有 1）只有带时间戳，才会被画进星图并亮出来。
    g['edges'].append({'from': src, 'to': dst, 'type': etype,
                       'weight': weight, 'created': now, 'updated': now})


def slug(s):
    s = re.sub(r'[^\w\u4e00-\u9fff]+', '-', s).strip('-')
    return s[:80] or 'page'


def write_page(subdir, name, title, frontmatter, body):
    d = ru.ensure_under(os.path.join(VAULT, subdir), VAULT)
    os.makedirs(d, exist_ok=True)
    path = ru.ensure_under(os.path.join(d, slug(name) + '.md'), VAULT)
    fm = ['---', f'title: "{title}"']
    for k, v in frontmatter.items():
        fm.append(f'{k}: {json.dumps(v, ensure_ascii=False)}')
    fm += ['---', '']
    ru.write_text(path, '\n'.join(fm) + body)
    return path


if __name__ == '__main__':
    g = load_graph()
    print(json.dumps({'nodes': len(g['nodes']), 'edges': len(g['edges'])}, ensure_ascii=False))
