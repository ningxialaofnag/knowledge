#!/usr/bin/env python3
"""workflow_config.py — 可配置的工作流（用户在页面上改，运行时就按它跑）。

用户口径（2026-12-06 夜）：「多智能体在这个对话框里意义不大，用工作流解决。
这个工作流最好能做成可配置的——针对什么样形式的写文章是什么流程、问问题是什么流程、
写标准是什么流程，都可以规定一下。」

设计取舍：
  * 能配的是「流程长什么样」：有哪些阶段、阶段叫什么、目标是什么、开不开、
    门禁阈值（最少篇幅 / 无依据比例上限 / 最多打回几轮 / 证据条数 / 要不要改写和重排）；
  * 不能配的是「阶段内部怎么实现」：起草必须只用素材、审稿必须出问题清单、
    终审只判定不改稿——这三条是防乱写的底线，开放改就等于把这套东西废了。
    所以 UI 上这些显示为「门禁（只读）」。

配置文件：data/agent_workflows.json；没配过就用 DEFAULT_FLOWS，改坏了可一键恢复默认。
"""
from __future__ import annotations

import json
import os
import time

import config
import rag_utils as ru

CONF = os.path.join(config.DATA_DIR, 'agent_workflows.json')

ASK_STAGES = [
    {'key': 'rewrite', 'name': '问题理解', 'agent': '理解智能体', 'enabled': True,
     'goal': '多轮时把「这个项目」补全成可独立检索的查询；单轮直接放行',
     'gate': '改写失败就退回原句（只读）'},
    {'key': 'retrieve', 'name': '多库检索', 'agent': '检索智能体', 'enabled': True,
     'goal': '向量 + BM25 双路检索后融合，按类型/路径过滤',
     'gate': '选中类型查不到时退回不限类型并说明（只读）'},
    {'key': 'rerank', 'name': '重排精选', 'agent': '重排智能体', 'enabled': True,
     'goal': '按相关性重排，只留最相关的若干条',
     'gate': '重排失败保持原顺序，不丢结果（只读）'},
    {'key': 'assemble', 'name': '证据装配', 'agent': '证据智能体', 'enabled': True,
     'goal': '你提供的资料排最前，长段落按问句取窗口',
     'gate': '证据不足直接说查不到（只读）'},
    {'key': 'generate', 'name': '生成回答', 'agent': '回答智能体', 'enabled': True,
     'goal': '只依据证据作答，每条结论标 [n]',
     'gate': '模型失败降级原文抽取（只读）'},
    {'key': 'verify', 'name': '引用核对', 'agent': '核对智能体', 'enabled': True,
     'goal': '校验每个 [n] 是否在证据范围内',
     'gate': '越界编号当场标出（只读）'},
]


def _write_flow(pid: str, name: str, doc: str, genres: list[str], keywords: list[str],
                sections: list[str], min_chars: int, must: list[list[str]],
                draft_extra: str, review_focus: list[str], final_checks: list[str],
                when: str = '') -> dict:
    return {
        'id': 'write:' + pid, 'kind': 'write', 'name': name, 'doc': doc,
        'when': when,
        'match': {'genres': genres, 'keywords': keywords},
        'enabled': True,
        'sections': sections, 'min_chars': min_chars, 'must': must,
        'max_rounds': 2, 'max_marked_ratio': 0.35,
        'draft_extra': draft_extra,
        'review_focus': review_focus, 'final_checks': final_checks,
        'stages': [
            {'key': 'draft', 'name': '起草', 'agent': '起草智能体', 'enabled': True,
             'goal': '按骨架一次写全；素材没有的内容必须打标',
             'gate': '章节齐 / 无占位符 / 篇幅≥%d / 要素齐全 → 不过就打回补写' % min_chars},
            {'key': 'review', 'name': '审核修改润色', 'agent': '审稿智能体', 'enabled': True,
             'goal': '先出问题清单（对照素材与文种规范），再逐条改，改动留痕',
             'gate': '高风险问题必须闭环 / 不许把章节改丢（只读）'},
            {'key': 'final', 'name': '终审校核审计', 'agent': '终审智能体', 'enabled': True,
             'goal': '逐项判定要素、可执行性、数据一致、标准时效、引用可核',
             'gate': '任一项判不合规 → 打回审稿，最多 %d 轮' % 2},
        ],
    }


def default_flows() -> list[dict]:
    from writing_v2 import workflows as W
    out = [{
        'id': 'ask:default', 'kind': 'ask', 'name': '问答流程', 'doc': '问答',
        'when': '提问、查资料、问数据、问规范要求',
        'match': {'genres': [], 'keywords': []},
        'enabled': True,
        'opts': {'rewrite': True, 'rerank': True, 'max_evidence': 8, 'min_evidence': 1},
        'stages': [dict(s) for s in ASK_STAGES],
    }]
    for pid, p in W.PRESETS.items():
        out.append(_write_flow(
            pid, p['name'], p['doc'], list(p.get('genre') or []),
            list(p.get('detect') or []), list(p.get('sections') or []),
            int(p.get('min_chars') or 0), [list(g) for g in (p.get('must') or [])],
            str(p.get('draft_extra') or ''), list(p.get('review_focus') or []),
            list(p.get('final_checks') or []), str(p.get('when') or '')))
    return out


def load() -> dict:
    d = ru.read_json(CONF, None)
    if not isinstance(d, dict) or not isinstance(d.get('flows'), list) or not d['flows']:
        d = {'version': 1, 'flows': default_flows(),
             'updated': time.strftime('%Y-%m-%d %H:%M:%S'), 'source': 'default'}
    d.setdefault('version', 1)
    # 新版本加了新文种流程（比如标准编写）时，老配置里没有它 —— 自动补上，
    # 但用户主动删掉的默认流程（removed_defaults）不复活。
    have = {f.get('id') for f in d['flows'] if isinstance(f, dict)}
    removed = set(d.get('removed_defaults') or [])
    added = [f for f in default_flows() if f['id'] not in have and f['id'] not in removed]
    if added:
        d['flows'] = d['flows'] + added
    order = {f['id']: i for i, f in enumerate(default_flows())}
    d['flows'].sort(key=lambda f: order.get((f or {}).get('id'), 999))
    return d


def _save(d: dict) -> None:
    d['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
    ru.write_json(CONF, d)


def all_flows() -> list[dict]:
    return load()['flows']


def get(flow_id: str) -> dict | None:
    for f in all_flows():
        if f.get('id') == flow_id:
            return f
    return None


def ask_opts() -> dict:
    for f in all_flows():
        if f.get('kind') == 'ask' and f.get('enabled', True):
            o = dict(f.get('opts') or {})
            o.setdefault('rewrite', True)
            o.setdefault('rerank', True)
            o.setdefault('max_evidence', 8)
            o.setdefault('min_evidence', 1)
            return o
    return {'rewrite': True, 'rerank': True, 'max_evidence': 8, 'min_evidence': 1}


def flow_for_write(spec: dict, task_text: str = '') -> dict:
    """按「文种 → 关键词」挑一个启用中的写作流程；都没命中就用 default。"""
    flows = [f for f in all_flows() if f.get('kind') == 'write' and f.get('enabled', True)]
    genre = str((spec or {}).get('genre') or '')
    text = '%s %s' % (task_text or '', (spec or {}).get('task_text') or '')
    task_type = str((spec or {}).get('task_type') or '')
    for f in flows:
        if genre and genre in ((f.get('match') or {}).get('genres') or []):
            return f
    for f in flows:
        if any(k and k in text for k in ((f.get('match') or {}).get('keywords') or [])):
            return f
    if task_type in ('修改', '校对', '润色'):
        hit = get('write:polish')
        if hit:
            return hit
    return get('write:default') or flows[0]


def save_flow(flow: dict) -> dict:
    """新建或更新一个流程（UI 保存按钮）。返回落盘后的配置。"""
    if not isinstance(flow, dict):
        raise ValueError('流程不是一个对象')
    fid = str(flow.get('id') or '').strip()
    if not fid:
        raise ValueError('缺少流程 id')
    kind = str(flow.get('kind') or 'write')
    if kind not in ('ask', 'write'):
        raise ValueError('流程类型只能是 ask / write')
    name = str(flow.get('name') or '').strip()
    if not name:
        raise ValueError('流程名称不能为空')
    stages = flow.get('stages') or []
    if not isinstance(stages, list) or not stages:
        raise ValueError('至少要有一个阶段')
    clean = []
    for i, s in enumerate(stages, 1):
        if not isinstance(s, dict):
            continue
        key = str(s.get('key') or 'stage%d' % i)[:20]
        clean.append({
            'key': key,
            'name': str(s.get('name') or key)[:20],
            'agent': str(s.get('agent') or '')[:20],
            'enabled': bool(s.get('enabled', True)),
            'goal': str(s.get('goal') or '')[:200],
            'gate': str(s.get('gate') or '')[:200],
        })
    if not clean:
        raise ValueError('阶段列表是空的')
    d = load()
    item = dict(flow)
    item['id'] = fid
    item['kind'] = kind
    item['name'] = name[:30]
    item['stages'] = clean
    if kind == 'write':
        item['min_chars'] = max(0, int(flow.get('min_chars') or 0))
        item['max_rounds'] = min(3, max(0, int(flow.get('max_rounds') or 2)))
        item['max_marked_ratio'] = min(1.0, max(0.0, float(flow.get('max_marked_ratio') or 0.35)))
        m = item.get('match') or {}
        item['match'] = {
            'genres': [str(x)[:20] for x in (m.get('genres') or []) if str(x).strip()][:12],
            'keywords': [str(x)[:20] for x in (m.get('keywords') or []) if str(x).strip()][:20],
        }
    else:
        o = item.get('opts') or {}
        item['opts'] = {
            'rewrite': bool(o.get('rewrite', True)),
            'rerank': bool(o.get('rerank', True)),
            'max_evidence': min(20, max(1, int(o.get('max_evidence') or 8))),
            'min_evidence': min(10, max(0, int(o.get('min_evidence') or 1))),
        }
    flows = [f for f in d['flows'] if f.get('id') != fid]
    flows.append(item)
    d['flows'] = flows
    _save(d)
    return d


def delete_flow(flow_id: str) -> dict:
    d = load()
    keep = [f for f in d['flows'] if f.get('id') != flow_id]
    if len(keep) == len(d['flows']):
        raise ValueError('没有这个流程')
    if not [f for f in keep if f.get('kind') == 'ask']:
        raise ValueError('问答流程不能删（至少要留一条问答链）')
    if flow_id in {f['id'] for f in default_flows()}:
        d['removed_defaults'] = list(dict.fromkeys(list(d.get('removed_defaults') or []) + [flow_id]))
    d['flows'] = keep
    _save(d)
    return d


def reset(flow_id: str = '') -> dict:
    d = load()
    defs = {f['id']: f for f in default_flows()}
    if flow_id:
        if flow_id not in defs:
            raise ValueError('默认里没有这个流程')
        d['flows'] = [f for f in d['flows'] if f.get('id') != flow_id] + [defs[flow_id]]
        d['removed_defaults'] = [x for x in (d.get('removed_defaults') or []) if x != flow_id]
    else:
        d['flows'] = default_flows()
        d['removed_defaults'] = []
    d['source'] = 'default'
    _save(d)
    return d


def public() -> dict:
    d = load()
    return {'ok': True, 'flows': d['flows'], 'updated': d.get('updated'),
            'source': d.get('source') or 'custom',
            'defaults': [f['id'] for f in default_flows()]}
