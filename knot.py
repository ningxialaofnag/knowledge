#!/usr/bin/env python3
"""知识页生成器: 文档 -> 结构化知识页(要点+来源证据)"""
import os, sys, json, time, hashlib, re, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')

import config
import llm_client
import rag_utils as ru

BASE = os.path.dirname(os.path.abspath(__file__))
PAGES_DIR = config.KPAGE_DIR
STATE = os.path.join(config.DATA_DIR, 'kpage_state.json')
SRC_ROOT = config.WORKDOCS_DIR

PROMPT = '''你是知识工程师。阅读文档，提炼成结构化知识页。输出严格JSON：

{
  "title": "知识页标题（10字内概括主题）",
  "summary": "一句话摘要（40字内）",
  "points": [
    {"text":"知识要点（25字内，陈述事实，不臆造）","evidence":"原文中支撑这句话的片段（30字内，必须是原文摘录）"}
  ],
  "tags": ["主题标签1","主题标签2"],
  "category": "制度/技术方案/项目/汇报/规范/其他"
}

要求：
- points 3-6条，必须是文档中明确写到的内容
- evidence 必须逐字来自原文，不得改写
- 不确定的内容不写
- 全部中文'''


def load_state():
    s = ru.read_json(STATE, None)
    if isinstance(s, dict):
        s.setdefault('done', [])
        s.setdefault('failed', [])
        s['done'] = list(dict.fromkeys(s['done']))
        s['failed'] = list(dict.fromkeys(s['failed']))
        return s
    return {'done': [], 'failed': []}


def save_state(s):
    s['done'] = list(dict.fromkeys(s.get('done', [])))
    s['failed'] = list(dict.fromkeys(s.get('failed', [])))
    s['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
    ru.write_json(STATE, s)


def slug(s):
    return re.sub(r'[^\w\u4e00-\u9fff]+', '-', s).strip('-')[:70] or 'page'


def to_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.md', '.txt', '.markdown', '.csv'):
        return ru.read_text(path)
    if ext == '.html':
        raw = ru.read_text(path)
        import re as _re
        raw = _re.sub(r'(?is)<(script|style).*?</\1>', ' ', raw)
        return _re.sub(r'(?s)<[^>]+>', ' ', raw)
    text = ''
    try:
        from markitdown import MarkItDown
        text = MarkItDown().convert(path).text_content or ''
    except Exception as e:
        ru.log.info('知识页解析失败 %s: %s', os.path.basename(path), str(e)[:120])
    if len(text.strip()) < 100:
        try:
            import doc_pipeline
            alt = doc_pipeline.convert_to_md(path, allow_ocr=True)
            if alt and len(alt.strip()) > len(text.strip()):
                text = alt
        except Exception as e:
            ru.log.warning('知识页 OCR 兜底失败: %s', e)
    return text or ''


def gen_page(path):
    import config_manager as cm
    content = to_text(path)
    if not content or len(content.strip()) < 80:
        raise ValueError('内容不足')
    text = content[:4500]
    name = os.path.basename(path)
    resp = llm_client.chat(
        [{'role': 'system', 'content': PROMPT},
         {'role': 'user', 'content': f'文档：{name}\n\n{text}'}],
        model=cm.get('ai.model', 'deepseek-flash'),
        temperature=cm.get('ai.temperature', 0.2),
        max_tokens=cm.get('ai.max_tokens', 4000))
    # 括号配对解析
    d = None
    s = resp.find('{')
    if s >= 0:
        depth = 0
        e = -1
        ins = False
        esc = False
        for k in range(s, len(resp)):
            ch = resp[k]
            if esc:
                esc = False
                continue
            if ch == '\\':
                esc = True
                continue
            if ch == '"':
                ins = not ins
                continue
            if ins:
                continue
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    e = k + 1
                    break
        if e > 0:
            try:
                d = json.loads(resp[s:e])
            except json.JSONDecodeError:
                d = None
    if not d:
        raise ValueError('解析失败')
    pts = d.get('points') or []
    if len(pts) < 2:
        raise ValueError('要点不足')
    try:
        rel = os.path.relpath(os.path.abspath(path), SRC_ROOT)
        if rel.startswith('..'):
            rel = name
    except ValueError:
        rel = name
    # 用相对路径哈希避免不同目录同名文档互相覆盖
    uid = slug(os.path.splitext(name)[0]) + '-' + hashlib.md5(rel.encode('utf-8')).hexdigest()[:8]
    page = {
        'id': uid,
        'title': (d.get('title') or name)[:60],
        'summary': (d.get('summary') or '')[:120],
        'points': [{'text': (p.get('text') or '')[:80],
                    'evidence': (p.get('evidence') or '')[:120]}
                   for p in pts[:8] if isinstance(p, dict) and p.get('text')],
        'tags': (d.get('tags') or [])[:5],
        'category': d.get('category') or '其他',
        'source': rel,
        'source_name': name,
        'chars': len(content),
        'created': time.strftime('%Y-%m-%dT%H:%M:%S'),
    }
    max_points = cm.get('ai.points_per_page', 6)
    page['points'] = page['points'][:max_points]
    # 证据质量校验(不丢弃结果, 但记录分数与问题, 供 /api/eval 使用)
    try:
        from kpage_quality import validate_page
        ok, score, issues = validate_page(page, content)
        page['quality'] = {'ok': ok, 'score': score, 'issues': issues[:10],
                           'checked_at': time.strftime('%Y-%m-%dT%H:%M:%S')}
    except Exception as e:
        ru.log.warning('知识页质量校验失败: %s', e)
        page['quality'] = {'ok': None, 'score': 0, 'issues': [str(e)[:100]]}
    return page


def main(limit=0):
    os.makedirs(PAGES_DIR, exist_ok=True)
    state = load_state()
    # 失败次数上限: 旧版没有这个上限, 每次都重试同一批解析不了的 .doc,
    # 造成"每轮 15 个全失败", 知识页永远不再增长。
    MAX_ATTEMPTS = 2
    attempts = state.setdefault('failed_attempts', {})
    # 历史失败过的直接按"已用满次数"处理, 避免第一轮又把整批坏文件重试一遍
    for _f in set(state.get('failed') or []):
        attempts.setdefault(_f, MAX_ATTEMPTS)
    done = set(state['done'])
    # S-701：与 fast_compile/night_worker 的 S-700 文本格式范围一致；
    # 否则上传的 .markdown/.csv/.html 已入库可检索，却永远不会生成知识页。
    exts = ('.docx', '.doc', '.pdf', '.pptx', '.xlsx',
            '.md', '.markdown', '.txt', '.csv', '.html')
    files = []
    # 2026-12-07 审计：网页「下架」只挡入库、不挡这里 —— 用户删掉的知识页会被重新生成出来。
    try:
        import unlisted as _unl
        _skip = {str(k).replace(os.sep, '/') for k in (_unl.load() or {})}
    except Exception:
        _skip = set()
    for dp, dns, fns in os.walk(SRC_ROOT):
        dns[:] = [d for d in dns if not d.startswith('_')]
        for fn in fns:
            if fn.lower().endswith(exts) and not fn.startswith('~$') and not fn.startswith('.'):
                p = os.path.join(dp, fn)
                if os.path.relpath(p, SRC_ROOT).replace(os.sep, '/') in _skip:
                    continue
                try:
                    # S-632：0 字节文件没有可读正文，不能让空文件占掉本轮 limit 名额。
                    if os.path.getsize(p) == 0:
                        continue
                except OSError:
                    continue
                files.append(p)
    files.sort()
    # 若 state 丢失, 已有知识页对应的原文也不再重复生成, 避免同名文档产生重复页
    have_page = set()
    for pf in glob.glob(os.path.join(PAGES_DIR, '*.json')):
        d = ru.read_json(pf, None)
        if isinstance(d, dict) and d.get('source'):
            have_page.add(os.path.normpath(os.path.join(SRC_ROOT, d['source'])))
    todo = [f for f in files if f not in done and os.path.normpath(f) not in have_page
            and attempts.get(f, 0) < MAX_ATTEMPTS]
    if limit and limit > 0:
        todo = todo[:limit]
    print(f'[kpage] 总{len(files)} 已完成{len(done)} 本轮{len(todo)}', flush=True)

    ok = fail = 0
    for i, f in enumerate(todo, 1):
        try:
            p = gen_page(f)
            out = os.path.join(PAGES_DIR, p['id'] + '.json')
            ru.write_json(out, p)
            state['done'].append(f)
            ok += 1
            q = (p.get('quality') or {}).get('score')
            print(f'[{i}/{len(todo)}] ✓ {p["title"][:26]} ({len(p["points"])}要点,质量{q})', flush=True)
        except Exception as ex:
            state['failed'].append(f)
            attempts[f] = attempts.get(f, 0) + 1
            fail += 1
            print(f'[{i}/{len(todo)}] ✗ {os.path.basename(f)[:34]} {str(ex)[:60]}', flush=True)
        if i % 10 == 0:
            save_state(state)
    save_state(state)
    print(f'[kpage] 完成 成功{ok} 失败{fail}', flush=True)


if __name__ == '__main__':
    limit = 0
    if len(sys.argv) > 1:
        try:
            limit = int(sys.argv[1])
        except ValueError:
            limit = 0
    main(limit)
