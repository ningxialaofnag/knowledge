#!/usr/bin/env python3
"""kb_search.py - OpenClaw 知识库命令行检索工具

用法:
    python kb_search.py "数据贯通技术要求" 5
    python kb_search.py --json "数据贯通技术要求" 5
    python kb_search.py --json --url http://127.0.0.1:<端口> "接口规范" 3

特性:
    * 走 /api/search 混合检索(向量 + BM25);
    * 输出来源文件、原文片段、相似度/BM25, 便于写作溯源;
    * 同一文档的多个 chunk 自动合并为一条;
    * 默认 15 秒超时保护;
    * 无结果时明确提示"知识库中未找到相关内容"。

退出码:
    0 成功(包括无结果)
    3 服务不可用/HTTP 错误/超时
    4 返回内容不是合法 JSON
"""
import argparse
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import kb_env  # 与 env.sh 同一套配置口径（端口/数据目录）

DEFAULT_URL = (os.environ.get('KB_SEARCH_URL')
               or os.environ.get('RAG_API_URL')
               or kb_env.web_base())
NO_RESULT_MSG = '知识库中未找到相关内容'
DEFAULT_MIN_SIM = 0.20
DEFAULT_MIN_BM25 = 8.0


def _norm_text(text):
    return re.sub(r'\s+', ' ', (text or '')).strip()


def _vec_sim(item):
    v = item.get('vec_score')
    if v is not None:
        try:
            return float(v)
        except (TypeError, ValueError):
            pass
    try:
        return 1.0 - float(item.get('score') or 0)
    except (TypeError, ValueError):
        return 0.0


def _kw_score(item):
    try:
        return float(item.get('kw_score') or 0)
    except (TypeError, ValueError):
        return 0.0


def _relevant(item, min_sim, min_bm25):
    """与服务端一致的兜底相关性过滤, 兼容旧版服务端。"""
    vs = _vec_sim(item)
    ks = _kw_score(item)
    if vs >= min_sim:
        return True
    if ks >= min_bm25 and vs >= 0.0:
        return True
    return False


def build_endpoint(base):
    base = (base or DEFAULT_URL).strip().rstrip('/')
    if base.endswith('/api/search'):
        return base
    return base + '/api/search'


def fetch(query, count, url, timeout, snippet, min_sim, min_bm25, use_cache=True):
    endpoint = build_endpoint(url)
    fetch_k = min(50, max(int(count) * 3, 10))
    params = {'q': query, 'k': fetch_k, 'slim': 1, 'max_text': max(100, snippet)}
    if min_sim is not None:
        params['min_sim'] = min_sim
    if min_bm25 is not None:
        params['min_bm25'] = min_bm25
    if not use_cache:
        params['nocache'] = 1
    full = endpoint + '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(full, headers={
        'Accept': 'application/json',
        'User-Agent': 'openclaw-kb-search/1.0',
    })
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            status = resp.status
    except socket.timeout:
        raise RuntimeError(f'检索超时(>{timeout:g}s): {endpoint}')
    except urllib.error.HTTPError as e:
        body = ''
        try:
            body = e.read().decode('utf-8', 'replace')[:300]
        except Exception:
            pass
        raise RuntimeError(f'检索接口返回 HTTP {e.code}: {body or e.reason}')
    except urllib.error.URLError as e:
        reason = getattr(e, 'reason', e)
        raise RuntimeError(f'无法连接知识库服务 {endpoint}: {reason}')
    total_ms = (time.perf_counter() - t0) * 1000.0

    text = raw.decode('utf-8', 'replace')
    try:
        data = json.loads(text)
    except ValueError:
        raise RuntimeError('检索接口返回的不是合法 JSON: ' + text[:200])
    if not isinstance(data, dict):
        raise RuntimeError('检索接口返回格式异常(不是 JSON 对象)')
    if data.get('ok') is False:
        raise RuntimeError('检索接口报错: ' + str(data.get('error') or data)[:300])
    results = data.get('results')
    if not isinstance(results, list):
        raise RuntimeError('检索接口返回缺少 results 列表')
    return {
        'endpoint': endpoint,
        'data': data,
        'results': results,
        'total_ms': total_ms,
        'status': status,
    }


def dedup(results, limit, snippet, preview=2):
    """同一来源的多个 chunk 合并; 保留 API 排序中的最佳片段。"""
    groups = {}
    order = []
    for r in results:
        source = (r.get('source') or '').strip()
        if not source:
            continue
        if source not in groups:
            groups[source] = {
                'source': source,
                'text': (r.get('text') or '')[:snippet],
                'similarity': round(_vec_sim(r), 4),
                'bm25': round(_kw_score(r), 2),
                'matched': r.get('matched') or '',
                'score': round(float(r.get('score') or 0), 6),
                'chunks': 0,
                'other_snippets': [],
            }
            order.append(source)
        g = groups[source]
        g['chunks'] += 1
        # 只保留少量同文档片段预览, 证明"合并"但不撑大输出
        if g['chunks'] > 1 and len(g['other_snippets']) < preview:
            t = (r.get('text') or '')[:240]
            if t and all(t != x['text'] for x in g['other_snippets']):
                g['other_snippets'].append({
                    'text': t,
                    'similarity': round(_vec_sim(r), 4),
                    'bm25': round(_kw_score(r), 2),
                })
        # 最佳片段写回(通常第一条就是最佳)
        if _vec_sim(r) > g['similarity'] + 1e-9:
            g['text'] = (r.get('text') or '')[:snippet]
            g['similarity'] = round(_vec_sim(r), 4)
            g['bm25'] = round(_kw_score(r), 2)
            g['matched'] = r.get('matched') or ''
            g['score'] = round(float(r.get('score') or 0), 6)
    return [groups[s] for s in order][:limit]


def no_dedup(results, limit, snippet):
    out = []
    for r in results[:limit]:
        out.append({
            'source': (r.get('source') or '').strip(),
            'text': (r.get('text') or '')[:snippet],
            'similarity': round(_vec_sim(r), 4),
            'bm25': round(_kw_score(r), 2),
            'matched': r.get('matched') or '',
            'score': round(float(r.get('score') or 0), 6),
            'chunks': 1,
            'other_snippets': [],
        })
    return out


def human_report(query, payload, results, endpoint):
    lines = []
    data = payload.get('data') or {}
    server_ms = data.get('elapsed_ms')
    mode = data.get('mode') or '?'
    cache = 'HIT' if data.get('cached') else 'MISS'
    raw_n = payload.get('raw_count', len(payload.get('results') or []))
    lines.append(f'查询: {query}')
    if not results:
        lines.append(NO_RESULT_MSG)
        lines.append(f'（接口: {endpoint} | 模式: {mode} | 服务端 {server_ms} ms / '
                     f'总耗时 {payload["total_ms"]:.1f} ms）')
        lines.append('建议: 换用同义词/更短的关键词, 或确认文档是否已入库。')
        return '\n'.join(lines)
    lines.append(f'命中 {len(results)} 篇文档（原始 {raw_n} 个片段，已按文档去重合并）'
                 f' | 模式 {mode} | 缓存 {cache}')
    lines.append(f'服务端 {server_ms} ms / 总耗时 {payload["total_ms"]:.1f} ms'
                 f'（总耗时含 HTTP 与本地进程开销）')
    lines.append('─' * 72)
    for i, r in enumerate(results, 1):
        sim = r.get('similarity')
        bm = r.get('bm25')
        if r.get('matched'):
            tag = r['matched']
        elif sim and sim > 0:
            tag = '向量'
        else:
            tag = '关键词'
        if sim and sim > 0:
            score_txt = f'相似度 {sim:.3f}'
        elif bm:
            score_txt = f'相似度 -（仅关键词 BM25 {bm:.2f}）'
        else:
            score_txt = f'相似度 {sim or 0:.3f}'
        lines.append(f'[{i}] {score_txt} | {tag}')
        lines.append(f'    来源: {r.get("source") or "（未知来源）"}')
        if bm:
            lines.append(f'    BM25: {bm:.2f}    匹配: {tag}')
        text = _norm_text(r.get('text'))
        if len(text) > 800:
            text = text[:800] + '…'
        lines.append(f'    片段: {text}')
        if r.get('chunks', 1) > 1:
            lines.append(f'    └ 同文档另有 {r["chunks"] - 1} 段命中，已合并为一条')
        lines.append('')
    return '\n'.join(lines).rstrip()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='OpenClaw 知识库检索工具（混合检索，带溯源）')
    parser.add_argument('query', help='查询词')
    parser.add_argument('count', nargs='?', type=int, default=5,
                        help='返回文档数，默认 5，范围 1~50')
    parser.add_argument('--json', action='store_true', dest='as_json',
                        help='输出 JSON（便于 agent 解析）')
    parser.add_argument('--url', default=DEFAULT_URL,
                        help=f'知识库服务地址，默认 {DEFAULT_URL}')
    parser.add_argument('--timeout', type=float, default=15.0,
                        help='超时秒数，默认 15')
    parser.add_argument('--snippet', type=int, default=800,
                        help='每段原文最大字符数，默认 800')
    parser.add_argument('--min-sim', type=float, default=None,
                        help=f'向量相似度阈值，默认服务端 {DEFAULT_MIN_SIM}')
    parser.add_argument('--min-bm25', type=float, default=None,
                        help=f'纯关键词结果 BM25 阈值，默认服务端 {DEFAULT_MIN_BM25}')
    parser.add_argument('--no-dedup', action='store_true',
                        help='不合并同一文档的多个 chunk（调试用）')
    parser.add_argument('--no-cache', action='store_true',
                        help='跳过服务端 60 秒查询缓存')
    args = parser.parse_args(argv)

    if not (1 <= args.count <= 50):
        parser.error('数量需在 1~50 之间')
    if args.timeout <= 0:
        parser.error('--timeout 必须大于 0')
    if args.snippet < 100:
        parser.error('--snippet 不能小于 100')

    min_sim = DEFAULT_MIN_SIM if args.min_sim is None else args.min_sim
    min_bm25 = DEFAULT_MIN_BM25 if args.min_bm25 is None else args.min_bm25

    try:
        payload = fetch(args.query, args.count, args.url, args.timeout,
                        args.snippet, args.min_sim, args.min_bm25,
                        use_cache=not args.no_cache)
    except Exception as e:
        msg = str(e)
        if args.as_json:
            print(json.dumps({'ok': False, 'query': args.query, 'error': msg},
                             ensure_ascii=False, indent=2))
        else:
            print(f'错误: {msg}', file=sys.stderr)
        return 3

    raw = payload['results']
    # 双重保险: 即使服务端未过滤, 客户端也过滤低相关结果
    filtered = [r for r in raw if _relevant(r, min_sim, min_bm25)]
    if args.no_dedup:
        merged = no_dedup(filtered, args.count, args.snippet)
    else:
        merged = dedup(filtered, args.count, args.snippet)

    data = payload['data']
    result = {
        'query': args.query,
        'count': len(merged),
        'raw_count': len(raw),
        'results': merged,
        'mode': data.get('mode'),
        'cached': bool(data.get('cached')),
        'bm25_ready': bool(data.get('bm25_ready')),
        'server_elapsed_ms': data.get('elapsed_ms'),
        'total_elapsed_ms': round(payload['total_ms'], 1),
        'endpoint': payload['endpoint'],
    }
    if not merged:
        result['message'] = NO_RESULT_MSG

    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(human_report(args.query, {**payload, 'raw_count': len(raw)},
                           merged, payload['endpoint']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
