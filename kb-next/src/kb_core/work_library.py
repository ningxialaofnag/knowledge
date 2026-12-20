# 由 scripts/extract_kb_core.py 从 rag-stack/work_library.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""work_library.py — 「素材与成稿」库：你给的资料 + 它写的稿子，一起进知识库。

用户口径（2026-12-06 夜）：「我当然希望他进到文档、进到知识库里边自成一类，
因为这样可以检索，知识会越积越多——提供的这些资料也是知识。最后生成的文档
要和这些资料建立一个强的关联关系，存到文档里边，可以查询、可以找出来。」

所以这里做三件事：
  1. **自成一类**：库名「素材与成稿」。上传的材料进「素材/」，成稿进「成稿/」，
     都和私有文档库一样被切块、向量化、可被问答检索；
  2. **强关联**：一次写作 = 一个 work_id。同一 work 下的材料与成稿互相挂在
     `related` 上（材料页能看到「用于哪几份成稿」，成稿页能看到「依据哪几份材料」）；
  3. **可追溯**：材料保留原始文件名与来源会话，成稿保留 run_id 与任务原文。

为什么不直接塞进私有文档库：私有库是「正式文档」，混进半成品草稿后，
问答里的 [1][2] 会引到用户自己昨天写的草稿上，「每条结论都有出处」就废了。
单独一类既能检索，又能在引用时一眼看出「这条依据来自我的材料」。
"""
from __future__ import annotations

import hashlib
import os
import re
import time

from kb_core import config
from kb_core import rag_utils as ru

LIB = '素材与成稿'
DIR = os.path.join(config.KB_DATA_ROOT, 'worklib')
INDEX = os.path.join(DIR, 'index.json')
SRC_MAT = LIB + '/素材/'
SRC_OUT = LIB + '/成稿/'
MAX_INDEX = 2000

# 入库口径（用户 2026-12-08 定）：成稿库**只收定稿正文**。
# 审稿意见、合规差异核查表、疑点清单、素材索引这类过程产物一律不收：
# 它们一旦进来，下一轮写作会被当 Tier1「过往定稿」召回，
# 机器开始引用自己的过程输出——2026-12-08 就出过这种事故：
# 审稿建议里的笔误「GB/T22239—2239」被当定稿入库，下一轮照抄进正文。
ARTIFACT_WORDS = ('审稿', '复核', '核查表', '疑点', '素材索引', '运行报表',
                  '自检报告', '流水线', '打分', '评审意见')


def is_artifact(title: str, text: str = '') -> bool:
    """判断这是不是过程产物（而不是定稿正文）。"""
    if any(w in str(title or '') for w in ARTIFACT_WORDS):
        return True
    head = re.sub(r'^#+\s*', '', str(text or '').strip()[:200])
    return head.startswith(('审稿意见', '合规差异核查表', '疑点清单', '素材索引',
                            '复核报告', '自检报告', '运行报表'))


def _load() -> dict:
    d = ru.read_json(INDEX, None)
    if not isinstance(d, dict) or 'docs' not in d:
        d = {'docs': [], 'works': {}}
    d.setdefault('docs', [])
    d.setdefault('works', {})
    return d


def _save(d: dict) -> None:
    ru.write_json(INDEX, d)


def enabled() -> bool:
    """测试/压测时可以整体关掉（关掉就不写向量库，避免污染真实知识库）。"""
    if os.environ.get('WORKLIB_DISABLE') == '1':
        return False
    return True


def _safe(s: str, n: int = 40) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', '_', str(s or '').strip())[:n] or '未命名'


def _slug(name: str) -> str:
    return hashlib.sha1(('%s|%s' % (name, time.time())).encode()).hexdigest()[:8]


def new_work(title: str = '', sid: str = '') -> str:
    d = _load()
    wid = 'w' + str(int(time.time() * 1000))[-9:] + _slug(sid)[:3]
    d['works'][wid] = {'id': wid, 'title': (title or '未命名写作')[:80], 'sid': sid,
                       'created': time.strftime('%Y-%m-%d %H:%M:%S'),
                       'materials': [], 'outputs': []}
    _save(d)
    return wid


def work_id_of(sid: str, create: bool = True, title: str = '') -> str:
    """会话 → work_id（一次对话算一次写作工作）。"""
    d = _load()
    for wid, w in d['works'].items():
        if w.get('sid') and w.get('sid') == sid:
            return wid
    return new_work(title, sid) if create else ''


def _write_src(rel_dir: str, name: str, text: str) -> str:
    """把正文写到 WORKDOCS_DIR 下，返回相对路径（kpage.source 要能对上真实文件）。"""
    rel = rel_dir + _safe(name, 40) + '_' + _slug(name) + '.md'
    path = os.path.join(config.KB_WORKDOCS_DIR, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    return rel


def _ingest(rel: str, text: str, meta: dict) -> int:
    """切块 + 向量化入库。失败不抛（材料照样留在档案里）。"""
    try:
        from kb_core import wiki_engine as wiki_engine
        r = wiki_engine.ingest(text, rel, doc_type='md', meta=meta)
        return int(r.get('chunks') or 0)
    except Exception as e:                       # noqa: BLE001
        ru.log.warning('素材入库失败 %s: %s', rel, e)
        return 0


def _kpage(pid: str, title: str, summary: str, points: list, tags: list,
           source: str, source_name: str, chars: int, extra: dict) -> None:
    d = {
        'id': pid, 'title': title[:80], 'summary': summary[:400],
        'points': points[:8], 'tags': tags[:8], 'category': LIB,
        'source': source, 'source_name': source_name, 'chars': chars,
        'created': time.strftime('%Y-%m-%dT%H:%M:%S'),
        'quality': {'ok': True, 'score': 100, 'issues': [],
                    'checked_at': time.strftime('%Y-%m-%dT%H:%M:%S')},
    }
    d.update(extra)
    try:
        os.makedirs(config.KB_KPAGE_DIR, exist_ok=True)
        ru.write_json(os.path.join(config.KB_KPAGE_DIR, pid + '.json'), d)
    except Exception as e:                       # noqa: BLE001
        ru.log.warning('素材知识页写入失败 %s: %s', pid, e)


def _points_of(text: str, limit: int = 5) -> list:
    out = []
    for line in str(text or '').split('\n'):
        s = line.strip().lstrip('#-*·• ').strip()
        if len(s) < 8:
            continue
        out.append({'text': s[:160], 'evidence': s[:160]})
        if len(out) >= limit:
            break
    return out


def add_material(name: str, text: str, *, work_id: str = '', sid: str = '',
                 ext: str = 'md', origin: str = '') -> dict:
    """上传/粘贴的材料 → 素材与成稿/素材/。返回 {id, source, chunks, work_id}。"""
    text = str(text or '').strip()
    if not text:
        raise ValueError('内容为空')
    wid = work_id or work_id_of(sid, True, name)
    pid = 'work-mat-' + time.strftime('%Y%m%d%H%M%S') + '-' + _slug(name)
    rel = _write_src(SRC_MAT, name, text)
    doc_id = 'm' + _slug(pid)
    meta = {'lib': LIB, 'kind': 'material', 'work_id': wid, 'doc_id': doc_id,
            'source_name': name, 'sid': sid, 'origin': origin}
    chunks = _ingest(rel, text, meta) if enabled() else 0
    _kpage(pid, name, text[:200].replace('\n', ' '), _points_of(text),
           ['素材', '上传资料'], rel, name, len(text),
           {'kind': 'material', 'work_id': wid, 'doc_id': doc_id,
            'related': {'outputs': []}})
    d = _load()
    rec = {'id': doc_id, 'kind': 'material', 'title': name, 'source': rel,
           'chars': len(text), 'chunks': chunks, 'work_id': wid, 'sid': sid,
           'created': time.strftime('%Y-%m-%d %H:%M:%S'), 'kpage': pid,
           'related': []}
    d['docs'].insert(0, rec)
    d['docs'] = d['docs'][:MAX_INDEX]
    if wid in d['works']:
        d['works'][wid].setdefault('materials', []).insert(0, doc_id)
    _save(d)
    return {'id': doc_id, 'source': rel, 'chunks': chunks, 'work_id': wid,
            'kpage': pid}


def add_output(title: str, text: str, *, work_id: str = '', task: str = '',
               run_id: str = '', material_names: list[str] | None = None) -> dict:
    """成稿 → 素材与成稿/成稿/，并与本次用到的材料互相挂关联。"""
    title = str(title or '').strip()
    text = str(text or '').strip()
    if not text:
        raise ValueError('正文为空')
    if is_artifact(title, text):
        raise ValueError('过程产物不入成稿库（只收定稿正文）：%s' % title[:40])
    wid = work_id or work_id_of('', True, title)
    pid = 'work-out-' + time.strftime('%Y%m%d%H%M%S') + '-' + _slug(title)
    doc_id = 'o' + _slug(pid)
    rel = _write_src(SRC_OUT, title, text)
    meta = {'lib': LIB, 'kind': 'output', 'work_id': wid, 'doc_id': doc_id,
            'run_id': run_id, 'task': task[:200]}
    chunks = _ingest(rel, text, meta) if enabled() else 0
    d = _load()
    # 找到本次用到的材料（同一 work 下，按名字或按全量）
    mats = [x for x in d['docs'] if x.get('kind') == 'material'
            and (not wid or x.get('work_id') == wid)]
    if material_names:
        keyed = [x for x in mats if any(str(n)[:20] in (x.get('title') or '')
                                        for n in material_names)]
        mats = keyed or mats
    mats = mats[:20]
    rel_list = [{'id': m['id'], 'title': m['title'], 'kpage': m.get('kpage'),
                 'source': m.get('source')} for m in mats]
    _kpage(pid, title, text[:200].replace('\n', ' '), _points_of(text),
           ['成稿', '生成文档'], rel, title, len(text),
           {'kind': 'output', 'work_id': wid, 'doc_id': doc_id, 'run_id': run_id,
            'related': {'materials': rel_list}})
    # 反向关联：材料的页面里也记上「用于哪份成稿」
    for m in mats:
        mp = os.path.join(config.KB_KPAGE_DIR, str(m.get('kpage') or '') + '.json')
        kp = ru.read_json(mp, None)
        if isinstance(kp, dict):
            relo = (kp.get('related') or {})
            outs = [x for x in (relo.get('outputs') or []) if x.get('id') != doc_id]
            outs.insert(0, {'id': doc_id, 'title': title, 'kpage': pid})
            relo['outputs'] = outs[:10]
            kp['related'] = relo
            ru.write_json(mp, kp)
    rec = {'id': doc_id, 'kind': 'output', 'title': title, 'source': rel,
           'chars': len(text), 'chunks': chunks, 'work_id': wid, 'run_id': run_id,
           'task': task[:200], 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
           'kpage': pid, 'related': rel_list}
    d['docs'].insert(0, rec)
    d['docs'] = d['docs'][:MAX_INDEX]
    if wid in d['works']:
        d['works'][wid].setdefault('outputs', []).insert(0, doc_id)
    _save(d)
    return {'id': doc_id, 'source': rel, 'chunks': chunks, 'work_id': wid,
            'kpage': pid, 'materials': len(rel_list)}


def docs(kind: str = '', limit: int = 300) -> list:
    d = _load()
    rows = [x for x in d['docs'] if not kind or x.get('kind') == kind]
    return rows[:max(1, int(limit))]


def get(doc_id: str) -> dict | None:
    for x in _load()['docs']:
        if x.get('id') == doc_id:
            return x
    return None


def forget(doc_id: str) -> dict:
    """按 id 从库里彻底删掉一条：索引 + 落盘 md + 向量块 + 知识页。

    只用于清理污染条目（例如被修订环节写坏、又被当定稿收进来的稿子）。
    返回删掉了什么，便于留证据。
    """
    d = _load()
    rec = next((x for x in d['docs'] if x.get('id') == doc_id), None)
    if not rec:
        raise KeyError('库里没有这条记录: %s' % doc_id)
    out = {'id': doc_id, 'title': rec.get('title'), 'source': rec.get('source'),
           'kpage': rec.get('kpage'), 'removed': []}

    d['docs'] = [x for x in d['docs'] if x.get('id') != doc_id]
    for w in (d.get('works') or {}).values():
        for k in ('materials', 'outputs'):
            if isinstance(w.get(k), list) and doc_id in w[k]:
                w[k] = [x for x in w[k] if x != doc_id]
    _save(d)
    out['removed'].append('index')

    rel = str(rec.get('source') or '')
    if rel:
        path = os.path.join(config.KB_WORKDOCS_DIR, rel)
        try:
            if os.path.isfile(path):
                os.remove(path)
                out['removed'].append('file')
        except OSError as e:
            out['error_file'] = str(e)[:120]
        try:
            from kb_core import wiki_engine as wiki_engine
            wiki_engine.delete_source(rel)
            out['removed'].append('chunks')
        except Exception as e:                   # noqa: BLE001
            out['error_chunks'] = str(e)[:120]

    pid = str(rec.get('kpage') or '')
    if pid:
        kp = os.path.join(config.KB_KPAGE_DIR, pid + '.json')
        try:
            if os.path.isfile(kp):
                os.remove(kp)
                out['removed'].append('kpage')
        except OSError as e:
            out['error_kpage'] = str(e)[:120]
    return out


def work(work_id: str) -> dict | None:
    return _load()['works'].get(work_id)


def stats() -> dict:
    d = _load()
    mats = [x for x in d['docs'] if x.get('kind') == 'material']
    outs = [x for x in d['docs'] if x.get('kind') == 'output']
    return {
        'lib': LIB,
        'materials': len(mats), 'outputs': len(outs),
        'docs': len(d['docs']),
        'chunks': sum(int(x.get('chunks') or 0) for x in d['docs']),
        'chars': sum(int(x.get('chars') or 0) for x in d['docs']),
        'works': len(d['works']),
        'last': max([str(x.get('created') or '') for x in d['docs']] or ['']),
    }
