#!/usr/bin/env python3
"""夜间知识编译器 - 自动编译文档并优化知识图谱"""
import os, sys, json, time, hashlib, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
import llm_client
import wiki_compiler as wc
import rag_utils as ru



BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(config.DATA_DIR, 'night_state.json')
LOGF = os.path.join(config.LOG_DIR, 'night.log')
LOCK = os.path.join(config.DATA_DIR, '.night_worker.lock')
MAX_ATTEMPTS = int(os.environ.get('RAG_MAX_COMPILE_ATTEMPTS', '3'))
# 连续多少篇「大模型调不通」就判定为服务故障、中止本批；中止后歇多久再把锁交还 night_run.sh。
LLM_STREAK_MAX = int(os.environ.get('RAG_LLM_STREAK_MAX', '3'))
LLM_BACKOFF_S = int(os.environ.get('RAG_LLM_BACKOFF_S', '300'))
# 知识页「搁置」多久再复查一次。2026-12-12 审计：搁置原来是永久的（同一份文件失败满 2 次
# 就再也不看），可是 84 篇搁置里有一批当时只是 OCR/模型临时故障 —— 复查当天就能生成，
# 「专家签字页.pdf」「专家评审意见.pdf」实测都在复查时一次成功。永久判死等于这些文档
# 永远没有类别标签、图谱里点进去是空的。
PAGE_RETRY_S = int(os.environ.get('RAG_PAGE_RETRY_DAYS', '7')) * 86400
# 白天模式（night_run.sh 在夜间窗口之外用）：不跑 OCR，所以不占 CPU；
# 没有文字层的扫描件不记失败，留给夜里。2026-12-07 审计：此前只有夜里才编译，
# 白天新进来的文档要等到 18:00 才进图谱 —— 用户要的是「有更新就更新」。
DAY_MODE = os.environ.get('RAG_COMPILE_MODE', '') == 'day'
HEARTBEAT = os.path.join(config.DATA_DIR, '.night.heartbeat')


class CompileSkip(Exception):
    """按原因分类的失败：convert / short / json / llm / other。

    2026-12-07 加：以前所有异常都只存一句文本，190 条死信里谁该重试、谁是真该死
    分不清，只能一直挂着。
    """

    def __init__(self, reason, msg=''):
        super().__init__(msg or reason)
        self.reason = reason


def _now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def _sha(path):
    """内容指纹：用来判断「放弃过的文档正文是不是已经变了」。"""
    h = hashlib.sha256()
    try:
        with open(path, 'rb') as f:
            for blk in iter(lambda: f.read(1 << 20), b''):
                h.update(blk)
        return h.hexdigest()
    except OSError:
        return ''


def beat(msg=''):
    """写一份便宜的存活心跳，体检直接读它，不用去翻日志。"""
    try:
        os.makedirs(config.DATA_DIR, exist_ok=True)
        with open(HEARTBEAT, 'w', encoding='utf-8') as f:
            f.write(f'{int(time.time())} {msg}\n')
    except OSError:
        pass

EXTRACT_PROMPT = '''你是知识图谱专家。阅读文档，抽取结构化知识。

输出严格JSON（不要其他文字）：
{
  "entities":[{"name":"实体名","type":"组织/项目/系统/标准/文件","desc":"一句话说明"}],
  "concepts":[{"name":"概念名","desc":"一句话解释"}],
  "relations":[{"from":"名称","to":"名称","type":"属于/引用/包含/负责/实施/依据"}]
}

要求：
- 实体最多10个，必须是文档中明确出现的具体名称
- 概念最多8个，技术或管理类抽象名词
- 关系最多12条，desc不超过20字
- 全部中文，简洁准确，不编造
'''


def _stdout_is_log():
    try:
        a = os.fstat(1)
        b = os.stat(LOGF)
        return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)
    except OSError:
        return False


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    os.makedirs(os.path.dirname(LOGF), exist_ok=True)
    if not _stdout_is_log():
        with open(LOGF, 'a', encoding='utf-8') as f:
            f.write(line + '\n')


def load_state():
    s = ru.read_json(STATE, None)
    if not isinstance(s, dict):
        s = {'compiled': [], 'failed': [], 'runs': 0}
    s.setdefault('compiled', [])
    s.setdefault('failed', [])
    s.setdefault('failed_attempts', {})
    s['compiled'] = list(dict.fromkeys(s['compiled']))
    s['failed'] = list(dict.fromkeys(s['failed']))
    # 失败名单自愈：文件没了、或其实已经进了向量库的，都不该继续占着名单（S-24）。
    try:
        # 2026-12-23 B-05：已经向量入库但还没编成图谱的文档（如正文过短的 short 失败）
        # 不能因为「已入库」就从失败名单清掉，否则 attempts 每轮被重置成 1，
        # 12 篇永远不会到 MAX_ATTEMPTS，常驻循环每 ~20 秒空跑一轮。只按 compiled 判定成功。
        kept, dropped = prune_failed_set(s['failed'], _ingested_rel(), compiled=set(s.get('compiled') or []))
        if dropped:
            s['failed'] = kept
            for k in ('failed_attempts', 'failed_sha', 'fail_reason'):
                m = s.get(k)
                if isinstance(m, dict):
                    for p in dropped:
                        m.pop(p, None)
            log(f'[PRUNE] 失败名单清掉 {len(dropped)} 条死记录（文件消失或已入库），余 {len(kept)}')
    except Exception as e:            # 向量库读不到也不能拖垮入库
        log(f'[WARN] 失败名单自愈跳过: {e}')
    # 2026-12-23：正文过短是「不进知识图谱」，不是「文档坏了」。试满 MAX_ATTEMPTS 后
    # 转入 short_skipped 永久跳过（源文件与向量检索都保留）；文件内容变了才会重新尝试。
    try:
        moved = migrate_short_dead(s)
        if moved:
            log(f'[SKIP] {len(moved)} 篇正文过短文档转入永久跳过（不再计入死信）')
    except Exception as e:
        log(f'[WARN] 短文档跳过迁移失败: {e}')
    return s


def _ingested_rel():
    """向量库里的来源 -> 相对 workdocs 的路径集合（含 'workdocs/' 前缀的写法）。"""
    import wiki_engine
    out = set()
    for s in wiki_engine.all_sources():
        s = str(s)
        out.add(s)
        if s.startswith('workdocs/'):
            out.add(s[len('workdocs/'):])
    return out


def prune_failed_set(failed, ingested, exists=None, compiled=None):
    """把失败名单收敛到「文件还在、且确实还没成功编译」的条目。

    2026-12-10 实测：night_state.failed 266 条里，262 份早在向量库里、2 份文件已删，
    真正失败的只有 2 份。名单只增不减 —— 首页「失败」数字虚高，每日补跑白排一轮。
    2026-12-23 B-05：调用方传入 compiled（state['compiled']）时，只按「已编译进图谱」
    判定成功；已入库但未编译（short 等）必须保留失败次数，才能累计到上限进死信。
    不传 compiled 时保留旧语义，供旧单测兼容。
    返回 (kept, dropped)。
    """
    exists = exists or os.path.exists
    kept, dropped = [], []
    compiled_set = compiled if compiled is not None else ingested
    for p in failed:
        if not exists(p):
            dropped.append(p)                       # 文件没了
            continue
        try:
            rel = os.path.relpath(p, config.WORKDOCS_DIR) if os.path.isabs(p) else p
        except ValueError:      # Windows 跨盘符：退回绝对路径后按绝对路径比对
            rel = p
        if compiled is not None:
            hit = p in compiled_set or rel in compiled_set or ('workdocs/' + rel) in compiled_set
        else:
            hit = p in ingested or rel in ingested
        if hit:
            dropped.append(p)                       # 已经编译成功（或旧语义：已入库）
            continue
        kept.append(p)
    return kept, dropped


def migrate_short_dead(s):
    """把「正文过短」的死信从失败名单移到 short_skipped。

    2026-12-23：short 不是解析故障，而是内容不够编知识图谱；这些文档通常已经进了
    向量库，检索仍然可用。留在 failed / dead 里只会让体检和死信清单一直报警，
    每轮还要重新扫描。移到 short_skipped 后不再计入 dead，也不再来回重试；
    记录内容指纹，文件改过才会重新进入候选。返回被移出的路径列表。
    """
    attempts = s.get('failed_attempts')
    if not isinstance(attempts, dict):
        return []
    reasons = s.get('fail_reason') or {}
    shas = s.get('failed_sha') or {}
    skipped = s.setdefault('short_skipped', {})
    moved = []
    for p, n in list(attempts.items()):
        if int(n or 0) < MAX_ATTEMPTS or reasons.get(p) != 'short':
            continue
        if not os.path.exists(p):
            continue
        skipped[p] = shas.get(p) or _sha(p)
        attempts.pop(p, None)
        if isinstance(s.get('failed_sha'), dict):
            s['failed_sha'].pop(p, None)
        if isinstance(s.get('fail_reason'), dict):
            s['fail_reason'].pop(p, None)
        moved.append(p)
    if moved:
        gone = set(moved)
        s['failed'] = [p for p in (s.get('failed') or []) if p not in gone]
    for p in [p for p in skipped if not os.path.exists(p)]:
        skipped.pop(p, None)
    return moved


def save_state(s):
    s['compiled'] = list(dict.fromkeys(s.get('compiled', [])))
    s['failed'] = list(dict.fromkeys(s.get('failed', [])))
    ru.write_json(STATE, s)


def parse_json(resp):
    if not resp:
        return None
    resp = resp.strip()
    # LLM 常把 JSON 包在 ```json ... ``` 里，或前面先来一句「好的，以下是抽取结果」。
    # 2026-12-07 修：以前直接在原文里找 {，正文里出现花括号就切错位置。
    for fence in ('```json', '```JSON', '```'):
        if fence in resp:
            seg = resp.split(fence, 1)[1]
            if '```' in seg:
                seg = seg.split('```', 1)[0]
            resp = seg
            break
    start = resp.find('{')
    if start < 0:
        return None
    depth = 0
    end = -1
    instr = False
    esc = False
    for i in range(start, len(resp)):
        ch = resp[i]
        if esc:
            esc = False
            continue
        if ch == '\\':
            esc = True
            continue
        if ch == '"':
            instr = not instr
            continue
        if instr:
            continue
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end > 0:
        try:
            return json.loads(resp[start:end])
        except json.JSONDecodeError:
            return None
    # 截断修复
    frag = resp[start:]
    for trim in range(0, 500, 15):
        cand = (frag[:len(frag) - trim] if trim else frag).rstrip().rstrip(',')
        for close in ['}', ']}', '}]}']:
            try:
                return json.loads(cand + close)
            except json.JSONDecodeError:
                continue
    return None


def source_node_id(graph, path):
    """这份文件在图谱里的文档节点 id：按路径复用现成节点（改名/并档后 id 不变，不会再长出重名节点）。
    算法在 graph_tools.source_id_for。"""
    import graph_tools as gt
    return gt.source_id_for(graph, path)


def _llm_chat(messages, **kw):
    """调模型；调不通统一抛 CompileSkip('llm')。

    2026-12-07 审计：以前模型连不上（tunnel 403 / 超时 / 没配 Key）抛的是普通异常，
    被记成 reason=other 并给「这一份文档」记一次失败，试满 3 次永久拉黑。
    服务故障时换哪份文档结果都一样，等于一次故障把积压逐批判死、backlog 归零、体检打绿
    （隔离复现：4 个批次 12 篇全死）。main 里对 reason == 'llm' 不记失败次数。
    """
    try:
        return llm_client.chat(messages, **kw)
    except Exception as e:
        raise CompileSkip('llm', f'调用大模型失败: {str(e)[:70]}')


def compile_one(path, graph):
    import config_manager as cm
    import doc_pipeline
    ext = os.path.splitext(path)[1].lower()
    allow_ocr = os.environ.get('RAG_DISABLE_OCR', '0') != '1'
    try:
        if ext in ('.md', '.markdown', '.txt', '.csv'):
            content = ru.read_text(path)
        elif ext == '.html':
            raw = ru.read_text(path)
            import re as _re
            raw = _re.sub(r'(?is)<(script|style).*?</\1>', ' ', raw)
            content = _re.sub(r'(?s)<[^>]+>', ' ', raw)
        else:
            content = doc_pipeline.convert_to_md(path, allow_ocr=allow_ocr)
    except Exception as e:
        raise CompileSkip('convert', f'转换失败: {e}')
    if not content or len(content.strip()) < 100:
        if not allow_ocr and ext not in ('.md', '.txt'):
            # 白天模式没开 OCR：没文字层的扫描件不是「这份文档不行」，不能记失败次数
            raise CompileSkip('need_ocr', '无文字层，留给夜间 OCR')
        raise CompileSkip('short', '内容过短(含OCR后)')
    text = content[:4000]
    name = os.path.basename(path)
    # 同名且正文指纹相同的副本（去重前各处各存了一份）：不必再调模型抽一遍，登记到现成节点上即可。
    # 夜里几百份同名副本各抽一次，既慢，图谱里还会长出一簇同名的点。
    _sha = _twin = None
    try:
        import graph_tools as gt
        _sha = hashlib.md5(gt._squash(text).encode('utf-8')).hexdigest()
        _twin = gt.text_twin(graph, name, _sha)
        if _twin:
            gt.add_copy(graph, _twin, _rel(path))
            return -1, -1, -1
    except Exception:
        _sha = None
    resp = _llm_chat(
        [{'role': 'system', 'content': EXTRACT_PROMPT},
         {'role': 'user', 'content': f'文档名：{name}\n\n内容：\n{text}'}],
        model=cm.get('ai.model', 'deepseek-flash'),
        temperature=cm.get('ai.temperature', 0.2),
        max_tokens=cm.get('ai.max_tokens', 6000))
    data = parse_json(resp)
    if not data:
        # 2026-12-07：以前解析失败直接判死，攒出的死信里一大半是这一类。
        # 先兜底重试一次：正文砍短、温度 0、把「只输出 JSON」再说一遍。
        no_text = not str(resp or '').strip()      # 第一次连正文都没有：更像服务端没给东西
        retry_err = None
        try:
            resp2 = _llm_chat(
                [{'role': 'system',
                  'content': EXTRACT_PROMPT + '\n\n只输出一个 JSON 对象，第一个字符必须是 {，'
                                             '最后一个字符必须是 }。不要解释、不要 Markdown 围栏。'},
                 {'role': 'user', 'content': f'文档名：{name}\n\n内容：\n{content[:2200]}'}],
                model=cm.get('ai.model', 'deepseek-flash'),
                temperature=0,
                max_tokens=cm.get('ai.max_tokens', 6000))
            data = parse_json(resp2)
            if not data:
                no_text = no_text and not str(resp2 or '').strip()
        except CompileSkip as e:
            if e.reason != 'llm':
                raise
            retry_err = e
        if not data:
            # 重试那次是「调不通」，或两次都没有正文：算服务故障，不算这份文档解析失败。
            if retry_err is not None:
                raise CompileSkip('llm', f'重试仍调不通: {str(retry_err)[:60]}')
            if no_text:
                raise CompileSkip('llm', '大模型两次都没有返回正文')
            raise CompileSkip('json', 'JSON解析失败(已重试)')
    if not isinstance(data, dict):
        raise CompileSkip('json', '返回的不是 JSON 对象')

    src_id = source_node_id(graph, path)
    _prev = (graph['nodes'].get(src_id) or {}).get('meta', {}).get('path')      # 这个节点原来指着哪份副本
    wc.add_node(graph, src_id, 'source', name, {'path': _rel(path), **({'txt_sha': _sha} if _sha else {})})
    try:
        import graph_tools as gt
        gt.keep_copies(graph, src_id, _prev)     # 同一份文档的几个副本共用一个节点，副本都记下来
    except Exception:
        pass
    ent = con = rel = 0
    for e in data.get('entities', [])[:10]:
        if not isinstance(e, dict):
            continue
        n = (e.get('name') or '').strip()
        if not n:
            continue
        nid = 'ent:' + wc.slug(n)
        wc.add_node(graph, nid, 'entity', n, {'desc': e.get('desc', '')})
        wc.add_edge(graph, src_id, nid, 'mentions')
        ent += 1
    for c in data.get('concepts', [])[:8]:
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
    for r in data.get('relations', [])[:12]:
        if not isinstance(r, dict):
            continue
        a = name2id.get((r.get('from') or '').strip())
        b = name2id.get((r.get('to') or '').strip())
        if a and b and a != b:
            wc.add_edge(graph, a, b, r.get('type') or 'related')
            rel += 1
    return ent, con, rel


def _rel(p):
    try:
        return os.path.relpath(p, config.WORKDOCS_DIR).replace(os.sep, '/')
    except ValueError:
        return p


def _unlisted():
    """下架名单（相对 workdocs 的路径）。读不到就当空的：最坏是多编了一份已下架的文档，
    不该因此整批不跑。"""
    try:
        import unlisted
        import graph_tools as gt
        # 名单里的键本来就是「相对 workdocs」的路径，只能规范化写法，不能再做一次相对路径换算
        return {gt.norm_rel(k) for k in (unlisted.load() or {})}
    except Exception:
        return set()


def collect_docs(limit):
    root = config.WORKDOCS_DIR
    # S-700：与上传白名单/compile_one 的支持范围对齐；此前 md/txt/csv/html
    # 已能上传也能被 bulk_ingest 入库，却永远进不了编译候选。
    exts = ('.docx', '.doc', '.pdf', '.xlsx', '.xls', '.pptx', '.ppt', '.wps',
            '.md', '.markdown', '.txt', '.csv', '.html', '.htm')
    out = []
    # 2026-12-07 审计：下架名单以前只挡入库、不挡编译 —— 网页上删掉的文档，夜里又会被编回图谱。
    skip = _unlisted()
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not d.startswith('_')]
        for fn in fns:
            if fn.lower().endswith(exts) and not fn.startswith('~$') and not fn.startswith('.'):
                p = os.path.join(dp, fn)
                if _rel(p) in skip:
                    continue
                try:
                    if os.path.getsize(p) == 0:
                        continue
                except OSError:
                    continue
                out.append(p)
    out.sort()
    return out[:limit] if limit else out


def graph_housekeeping(graph, docs):
    """每批开始先让图谱跟盘上对一遍账，再往上加新东西。

    去重/改名/移动之后，图谱里的文档节点会指向已经不存在的文件；12-04 还灌过一批只有点、
    没有边的占位节点（用户看到的就是「一堆没名字的点」）。这里每批顺手收拾干净，
    所以文件一有增删改，图谱最晚在下一批开始时就跟上。失败只记日志，不影响编译。
    """
    try:
        import graph_tools as gt
        # 网页上的下架/改名：编译进程不在时网页直接改了图；正忙时记了待办，这里先办掉。
        # 必须排在对账前面 —— 改名后旧路径已不存在，先对账会把节点当成「文件没了」。
        pending = gt.apply_pending(graph)
        st = gt.reconcile_sources(graph, docs,
                                  resolve_budget_s=float(os.environ.get('RAG_GRAPH_RESOLVE_S', '40')),
                                  unlisted=gt.unlisted_set(), tried=gt._load_tried())
        alias = gt.link_aliases(graph)
        parts = []
        if pending:
            parts.append(f"办了网页递来的下架/改名 {pending} 项")
        if st.get('removed_unlisted'):
            parts.append(f"摘掉已下架文档的节点 {st['removed_unlisted']} 个")
        if st.get('removed_empty'):
            parts.append(f"清掉没有抽取结果的空点 {st['removed_empty']} 个")
        if st.get('repointed'):
            parts.append(f"{st['repointed']} 个节点改指到现存的文件")
        if st.get('merged_same_path') or st.get('merged_into_twin'):
            parts.append(f"{st.get('merged_same_path', 0) + st.get('merged_into_twin', 0)} 个节点并入了留存的那一份")
        if st.get('resolved_by_content'):
            parts.append(f"{st['resolved_by_content']} 个按实体命中率认回了文件")
        if st.get('merged_same_label'):
            parts.append(f"{st['merged_same_label']} 个并回了同一文档的现存副本")
        if alias:
            parts.append(f"同名实体关联边 {alias} 条")
        left = []
        if st.get('ambiguous'):
            left.append(f"{st['ambiguous']} 个同名多处、还没定")
        if st.get('no_file'):
            left.append(f"{st['no_file']} 个盘上已无同名文件")
        if parts or left:
            log('图谱对账：' + '；'.join(parts + left))
        st['alias'] = alias
        if pending:
            st['changed'] = st.get('changed', 0) + pending
        return st
    except Exception as e:
        log(f'!! 图谱对账失败（不影响编译）: {e}')
        return {}


def _stamp_categories(graph):
    """把知识页的类别、标签盖到文档节点上（meta.cat / meta.tags）。返回图有没有被改。"""
    try:
        import graph_tools as gt
        n = gt.stamp_categories(graph)
        if n:
            log(f'文档分类：{n} 个节点的类别/标签按知识页更新')
        return n > 0
    except Exception as e:
        log(f'!! 文档分类这一步失败（不影响编译）: {e}')
        return False


# ---- 温度保护 --------------------------------------------------------------------------
# bulk_ingest 有「75°C 暂停、72°C 恢复」，编译进程以前没有。它也会跑 OCR，和每小时的 knot.py
# 撞在一起时实测到 78–82°C（2026-12-08 05:11）。这里补上同一套口径：每编一篇之前看一眼温度，
# 偏高就等，降下来再继续；一批里累计最多等 15 分钟，还降不下来就收了这一批（night_run.sh 隔十分钟再起）。
def _env_default(name, default):
    """阈值优先级：当前环境变量 > env.sh 里的默认值 > 兜底数。"""
    v = os.environ.get(name)
    if v:
        try:
            return float(v)
        except ValueError:
            pass
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'env.sh'), encoding='utf-8') as f:
            m = re.search(re.escape(name) + r':-\s*([0-9.]+)', f.read())
        if m:
            return float(m.group(1))
    except Exception:
        pass
    return float(default)


COOL_TEMP = _env_default('KB_COOL_TEMP', 75)                      # 到这个温度先停
RESUME_TEMP = min(COOL_TEMP, _env_default('KB_RESUME_TEMP', 72))   # 降回这个温度再继续
COOL_WAIT_S = float(os.environ.get('KB_COOL_WAIT_S') or 900)       # 一批里累计最多等多久


def cpu_temp():
    """CPU 温度（°C）。读不到返回 None —— 不拦。"""
    try:
        with open('/sys/class/thermal/thermal_zone1/temp', encoding='utf-8') as f:
            return int(f.read().strip()) / 1000.0
    except Exception:
        return None


def wait_cool(budget_s, tick_s=15.0, _sleep=time.sleep, _now=time.time):
    """温度 ≥ COOL_TEMP 就等，连续两次读到 ≤ RESUME_TEMP 才算降下来。

    → (实际等了的秒数, 现在能不能继续)。温度本来就不高：直接 (0, True)。
    budget_s 是还能等多久；等满了还热 → (等了的秒数, False)，由调用方决定这一批怎么办。
    """
    t = cpu_temp()
    if t is None or t < COOL_TEMP:
        return 0.0, True
    t1 = _now()
    log(f'[COOL] 温度 {t:.0f}°C 偏高，先等一等（降到 {RESUME_TEMP:.0f}°C 再继续）')
    low, ok = 0, False
    while _now() - t1 < budget_s:
        _sleep(tick_s)
        t = cpu_temp()
        if t is None:
            ok = True
            break
        low = low + 1 if t <= RESUME_TEMP else 0
        if low >= 2:
            ok = True
            break
    waited = _now() - t1
    t = cpu_temp()
    log(f'[COOL] 等了 {waited / 60:.1f} 分钟，'
        + ('继续' if ok else (f'温度还没降下来（{t:.0f}°C）' if t is not None else '读不到温度，继续')))
    return waited, ok

def main():
    max_docs = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    deadline_min = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    # 支持多进程并行: 第3参数为 worker_id, 第4参数为总worker数
    worker_id = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    n_workers = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    # 单worker时用文件锁防重复; 多worker时各自用独立锁
    lock_file = LOCK if n_workers <= 1 else LOCK + f'.w{worker_id}'
    try:
        lock = ru.FileLock(lock_file, timeout=0)
        lock.acquire()
    except TimeoutError:
        log(f'worker{worker_id} 已在运行, 跳过')
        return

    t0 = time.time()
    ok = fail = llm_fail = 0
    todo = []
    reset = set()
    state = None
    graph = None
    stop_reason = ''      # llm = 大模型连续调不通；cool = 温度降不下来 —— 都中止本批
    try:
        state = load_state()
        graph = wc.load_graph()
        done = set(state.get('compiled', []))
        attempts = state.get('failed_attempts', {})
        failed_sha = state.setdefault('failed_sha', {})
        fail_reason = state.setdefault('fail_reason', {})
        short_skipped = state.setdefault('short_skipped', {})

        docs = collect_docs(0)
        hk = graph_housekeeping(graph, docs)     # 先跟盘上对账，再往上加新东西
        graph_dirty = bool(hk and (hk.get('changed') or hk.get('alias')))

        # 已放弃（试满 MAX_ATTEMPTS）的默认不再碰；只有正文真的变过才复活。
        candidates, reset = [], set()
        for d in docs:
            if d in done:
                continue
            if d in short_skipped:
                old = short_skipped.get(d)
                if not old or old == _sha(d):
                    continue
                short_skipped.pop(d, None)
                log(f'[RETRY] {os.path.basename(d)} 正文已变，解除正文过短跳过')
            if int(attempts.get(d, 0) or 0) < MAX_ATTEMPTS:
                candidates.append(d)
                continue
            old = failed_sha.get(d)
            if old and _sha(d) != old:
                reset.add(d)
                candidates.append(d)
        # 新进来的文档排最前：以前只按路径字母序，一篇新上传的文档会排在几千篇积压后面，
        # 几小时甚至几天才进图谱（2026-12-07 实测：测试文档传上去 20 分钟没排到）。
        # 上一批见过的按原顺序走；这一批才出现的，下一批先编。
        _seen = set(state.get('seen') or [])
        fresh = {p for p in candidates if _seen and p not in _seen}
        state['seen'] = docs
        candidates.sort(key=lambda p: (p not in reset, p not in fresh, p))
        if n_workers > 1:
            candidates = [d for i, d in enumerate(candidates) if i % n_workers == worker_id]
        # 白天模式不跑 OCR：试过「没文字层」的文档记进 need_ocr，白天不再重复转换，留给夜里。
        # 夜间模式也读这份名单：编完的要摘掉，名单里已经不用再管的也要清掉。
        need_ocr = state.setdefault('need_ocr', {})
        cand_set = set(candidates)
        for p in [p for p in need_ocr if p not in cand_set]:
            need_ocr.pop(p, None)            # 已经编译完或不再待编译的，从名单里摘掉
        pool = [d for d in candidates if d not in need_ocr] if DAY_MODE else candidates
        todo = pool[:max_docs]

        dead = sum(1 for d in docs if int(attempts.get(d, 0) or 0) >= MAX_ATTEMPTS)
        state['backlog'] = len(candidates)
        state['dead'] = dead
        if not todo:
            # 空转轮（night_run.sh 空闲时每 2 分钟来问一次）：一行日志，不记批次
            # 没有文档要编，知识页也可能是 knot 刚补的：分类照样盖一遍
            graph_dirty = _stamp_categories(graph) or graph_dirty
            if graph_dirty:
                wc.save_graph(graph)
            save_state(state)
            beat('idle')
            if DAY_MODE and candidates:
                log(f'[WAIT] 剩余 {len(candidates)} 篇都要 OCR，白天不跑，等夜间窗口')
                return 3
            log(f'[IDLE] 没有待编译的文档' + (f'（已放弃 {dead} 篇）' if dead else ''))
            return 0
        beat(f'start todo={len(todo)} backlog={len(candidates)}')
        log(f'=== {"白天" if DAY_MODE else "夜间"}编译开始 W{worker_id}/{n_workers} === 待编译={len(todo)} '
            f'已编译={len(done)} 已放弃={dead} 可复活={len(reset)} 图节点={len(graph["nodes"])}'
            + (f' 新到={len([p for p in todo if p in fresh])}' if fresh else ''))

        llm_streak = skipped_ocr = 0
        compiled_now = []
        cool_budget = COOL_WAIT_S      # 这一批为降温累计还能等多少秒
        try:
            for i, path in enumerate(todo, 1):
                now = time.time()
                if (now - t0) / 60 > deadline_min:
                    log(f'达到时间上限 {deadline_min}min，暂停')
                    break
                if cool_budget > 0:
                    _w, _cool_ok = wait_cool(cool_budget)
                    cool_budget -= _w
                    if not _cool_ok:
                        # 等满了还热：这一批先收。已编好的都落了盘，night_run.sh 收到 3 会隔十分钟再起一批。
                        stop_reason = 'cool'
                        log('!! 温度降不下来，这一批先收（隔十分钟再继续）')
                        break
                name = os.path.basename(path)[:45]
                if path in reset:
                    attempts.pop(path, None)
                    failed_sha.pop(path, None)
                    log(f'[{i}/{len(todo)}] ↺ 正文已变，复活重试 {name}')
                try:
                    e, c, r = compile_one(path, graph)
                    state['compiled'].append(path)
                    # S-655：编译成功一篇就实时把 backlog 减 1；否则首页显示
                    # compiled / (compiled+backlog) 会随着 compiled 增长而越算越大
                    # （实测 2.0.44 升级后 8/238→25/255，等下一批重算才恢复）。
                    state['backlog'] = max(0, int(state.get('backlog') or 0) - 1)
                    attempts.pop(path, None)
                    failed_sha.pop(path, None)
                    fail_reason.pop(path, None)
                    short_skipped.pop(path, None)
                    state['last_ok_at'] = _now()
                    ok += 1
                    llm_streak = 0
                    graph_dirty = True
                    compiled_now.append(source_node_id(graph, path))
                    need_ocr.pop(path, None)       # 夜里 OCR 后编完了，从「等 OCR」名单里摘掉
                    _day = state.setdefault('day', {})
                    _td = time.strftime('%Y-%m-%d')
                    _day[_td] = int(_day.get(_td, 0)) + 1
                    log(f'[{i}/{len(todo)}] ✓ ' + (f'{name} 是已入库文档的另一份副本，已并到同一节点' if e < 0
                                                   else f'{name} 实体{e} 概念{c} 关系{r}'))
                except Exception as ex:
                    reason = getattr(ex, 'reason', None) or 'other'
                    if reason == 'need_ocr':
                        # 白天模式碰到的扫描件：不算失败，记进名单等夜里，下一批直接跳过
                        skipped_ocr += 1
                        need_ocr[path] = _now()
                        log(f'[{i}/{len(todo)}] … {name} 没有文字层，留给夜间 OCR')
                    elif reason == 'llm':
                        # 服务故障不是这份文档的错：不记失败次数、不进失败清单，否则试满 3 次
                        # 就被永久拉黑（2026-12-07 审计隔离复现：一次模型故障 = 积压全被判死）。
                        llm_fail += 1
                        fail += 1
                        llm_streak += 1
                        log(f'[{i}/{len(todo)}] ✗ {name} [llm] {str(ex)[:60]}')
                        if llm_streak >= LLM_STREAK_MAX:
                            stop_reason = 'llm'
                            log(f'!! 大模型连续 {llm_streak} 篇调不通，判定为服务故障，中止本批'
                                f'（这 {llm_fail} 篇不记失败次数）')
                            break
                    else:
                        llm_streak = 0
                        fail += 1
                        state['failed'].append(path)
                        attempts[path] = int(attempts.get(path, 0) or 0) + 1
                        if attempts[path] >= MAX_ATTEMPTS:
                            state['backlog'] = max(0, int(state.get('backlog') or 0) - 1)
                        failed_sha[path] = _sha(path)
                        fail_reason[path] = reason
                        log(f'[{i}/{len(todo)}] ✗ {name} [{reason}] {str(ex)[:60]}')
                        if reason == 'short' and int(attempts.get(path, 0) or 0) >= MAX_ATTEMPTS:
                            short_skipped[path] = failed_sha.get(path) or _sha(path)
                            state['failed'] = [x for x in state['failed'] if x != path]
                            attempts.pop(path, None)
                            failed_sha.pop(path, None)
                            fail_reason.pop(path, None)
                            log(f'[{i}/{len(todo)}] … {name} 正文过短，转入永久跳过（内容变化时才重试）')
                beat(f'{i}/{len(todo)} ok={ok} fail={fail}')
                # 每篇立刻落盘。以前是 i % 5 才写一次，被 SIGTERM 打断时整批进度全丢，
                # 下一轮从同一批头重啃（2026-12-07 实测：同一份 doc 在 18:45 和 18:46
                # 各编译了一遍）。图先写、状态后写，避免"已标编译却没落实体"的永久缺口。
                # 图没变（这篇失败/跳过）就不写：整份图 10MB，写一次半秒。
                if graph_dirty:
                    wc.save_graph(graph)
                    graph_dirty = False
                state['failed_attempts'] = attempts
                save_state(state)
        except Exception as ex:
            # 循环本身炸了（磁盘满、图写坏）也要把已完成的落盘，别整批白跑。
            log(f'!! 批量中断: {ex}')

        # 批尾：给这一批新编译的文档算「相关文档」边（第一次运行时把存量全部算一遍）
        try:
            import graph_tools as gt
            full = not gt.related_full_done()
            rel = gt.link_related_docs(graph, None if full else compiled_now)
            if full:
                gt.mark_related_full()
            if rel or full:
                graph_dirty = True
                log(f'文档相关边：{"全量" if full else "本批新增"} {rel} 条')
        except Exception as e:
            log(f'!! 文档相关边计算失败（不影响编译）: {e}')
        # 实体共现边：全量算一遍只要一秒左右，每批都刷，图谱随文档增多自己长密
        try:
            import graph_tools as gt
            co = gt.link_cooccurrence(graph)
            if co['added'] or co['updated']:
                graph_dirty = True
                log(f"实体共现边：新增 {co['added']} 条（更新 {co['updated']} 条）")
        except Exception as e:
            log(f'!! 实体共现边计算失败（不影响编译）: {e}')
        # 知识页（类别 + 标签）是图谱分「星系」的依据（用户定的四级：宇宙 → 大分类 → 细分类 → 文章）。
        # 文档刚进图谱还没有知识页的，这里补上（本批刚编译的先补，再补以前欠的，有时限）；
        # 然后把类别、标签盖到文档节点上 —— 大模型修正了分类，图谱最晚这一批就跟着变。
        try:
            import graph_tools as gt
            if stop_reason not in ('llm', 'cool'):
                # 解析不了、生成不出知识页的文档记一下次数：满两次先搁置（2026-12-08 实测：这类失败每次要耗一两分钟，
                # 不搁置的话每批都在同样的几篇上白耗时间）
                page_fail = state.setdefault('page_fail', {})
                # 搁置不是永久：满 2 次先等 PAGE_RETRY_S（默认一周），到点降回 1 次再试。
                # 试成功就把记录清掉，失败会重新记满 2 次、再等一周 —— 既不白耗时间，
                # 也不把「当时环境坏了」当成「这份文档永远不行」。
                _fail_at = state.setdefault('page_fail_at', {})
                _now_ts = time.time()
                shelved = set()
                for _p, _c in list(page_fail.items()):
                    if int(_c or 0) < 2:
                        continue
                    if _now_ts - float(_fail_at.get(_p) or 0) < PAGE_RETRY_S:
                        shelved.add(_p)
                    else:
                        page_fail[_p] = 1            # 到点了：当「复查」再试一次
                want = gt.docs_missing_pages(graph, limit=max_docs, first=todo, skip=shelved)
                if want:
                    _failed_now = set()

                    def _page_failed(path, _pf=page_fail, _at=_fail_at, _fn=_failed_now):
                        _pf[path] = int(_pf.get(path, 0) or 0) + 1
                        _at[path] = time.time()
                        _fn.add(path)
                    # 补知识页也可能跑 OCR：温度偏高先等（最多 5 分钟），等不下来这一批先不补
                    _w, _cool_ok = wait_cool(300)
                    made = pfail = stopped = 0
                    if _cool_ok:
                        made, pfail, stopped = gt.ensure_pages(
                            want, allow_ocr=not DAY_MODE, limit_s=(600 if DAY_MODE else 1200), on_fail=_page_failed)
                    else:
                        log('温度偏高，这一批先不补知识页（下一批再补）')
                    # 本轮试过且没报失败的，就是补成功了：把搁置记录清掉，
                    # 否则下次还会被当「试满两次」再等一周。
                    for _p in list(want):
                        if _p not in _failed_now:
                            page_fail.pop(_p, None)
                            _fail_at.pop(_p, None)
                    if made or pfail:
                        log(f'补知识页：{made} 篇' + (f'，失败 {pfail} 篇' if pfail else '')
                            + ('，连续失败已中止' if stopped else '')
                            + (f'；另搁置 {len(shelved)} 篇（{PAGE_RETRY_S // 86400} 天后复查）'
                               if shelved else ''))
        except Exception as e:
            log(f'!! 补知识页失败（不影响编译）: {e}')
        graph_dirty = _stamp_categories(graph) or graph_dirty

        state['failed_attempts'] = attempts
        state['runs'] = state.get('runs', 0) + 1
        state['last_run_at'] = _now()
        state['last_batch'] = {'at': _now(), 'ok': ok, 'fail': fail, 'llm_fail': llm_fail,
                               'need_ocr': skipped_ocr, 'day_mode': DAY_MODE}
        state['dead'] = sum(1 for d in docs if int(attempts.get(d, 0) or 0) >= MAX_ATTEMPTS)
        # 今日成功数在循环里每篇 +1 并即时落盘，这里只裁剪两天前的旧日期。
        # 2026-12-07 审计：这里原来还有一句 day[today] += ok，是「每 5 篇才落盘」年代的批尾补记；
        # 上一轮改成逐篇累加时它没删，今日成功数被记成两倍（隔离实测 12 篇 → 24）。
        day = state.setdefault('day', {})
        old_day = time.strftime('%Y-%m-%d', time.localtime(time.time() - 2 * 86400))
        for k in [k for k in day if k < old_day]:
            day.pop(k, None)
        if graph_dirty:
            wc.save_graph(graph)
        save_state(state)
        beat('done')
        log(f'=== 完成 === 成功={ok} 失败={fail} 图节点={len(graph["nodes"])} '
            f'边={len(graph["edges"])} 耗时={(time.time() - t0) / 60:.1f}min'
            + (f'（其中大模型调不通 {llm_fail} 篇，未记失败次数）' if llm_fail else '')
            + (f'（白天跳过 {skipped_ocr} 篇待 OCR 的扫描件）' if skipped_ocr else '')
            + ('（温度降不下来，提前收批）' if stop_reason == 'cool' else ''))
    except Exception as ex:
        log(f'!! 夜间编译异常退出: {ex}')
        # 尽量保住进度，别把同一批重跑一遍
        try:
            if state is not None and graph is not None:
                wc.save_graph(graph)
                save_state(state)
        except Exception as e2:
            # 这一步失败意味着「已编译」没落盘，下一轮会把本批重跑一遍 —— 不能不出声。
            log(f'!! 应急落盘也失败，下一轮可能重跑本批: {e2}')
        raise
    finally:
        beat(f'exit ok={ok} fail={fail}')
        lock.release()
    if stop_reason == 'llm':
        # 歇一会儿再返回：night_run.sh 的循环会立刻起下一批，不歇就是拿同一批文档连续去撞模型。
        log(f'大模型服务故障，{LLM_BACKOFF_S} 秒后再试')
        time.sleep(LLM_BACKOFF_S)
    if DAY_MODE and not ok and not fail and skipped_ocr:
        return 3        # 这一批全是「等 OCR」的扫描件：告诉 night_run.sh 隔十分钟再来
    if stop_reason == 'cool':
        return 3        # 温度降不下来：同样是隔十分钟再来
    return 0


if __name__ == '__main__':
    if '--prune' in sys.argv:
        # 只收敛失败名单并落盘，不跑编译（S-24 的一次性修复/巡检入口）
        try:
            _lk = ru.FileLock(LOCK, timeout=5)
            _lk.acquire()
        except TimeoutError:
            print('分片正在运行，稍后再试')
            sys.exit(2)
        try:
            s = load_state()
            save_state(s)
            print('failed=%d dead=%s compiled=%d' % (len(s.get('failed') or []),
                                                     s.get('dead'), len(s.get('compiled') or [])))
        finally:
            _lk.release()
        sys.exit(0)
    sys.exit(main())
