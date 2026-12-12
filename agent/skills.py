#!/usr/bin/env python3
"""agent/skills.py — 技能库（相当于 DSH 的 skill）。

一个技能 = 一个 .md 文件，开头是 frontmatter：

    ---
    id: zhidu
    name: 制度起草
    kind: writing          # writing / office / delivery / any（只用于排序和提示）
    triggers: 制度, 办法, 细则, 规定
    summary: 章条体例、职责到部门、条款可执行
    tools: doc_long_write, doc_rules      # 可选，只是提示
    ---
    # 正文…

发现目录（后者覆盖前者，同 id 以后者为准）：
    1) skills/*.md                随程序发布的技能（进 git，改它要提交）
    2) data/agent/skills/*.md     用户自建的技能（不进 git，界面里可增删改）

三条加载路径，都走这一个模块：
    - 常驻索引：每轮把「有哪几个技能、各管什么」一行一个塞进系统提示（渐进披露，
      不塞全文），模型才知道该去读哪个。
    - 自动注入：用户这句话命中触发词，直接把这一个技能的全文拼进本轮系统提示，
      不指望模型自己想起来调工具（2026-12-12 实测：只给工具不给索引，模型压根不读）。
    - 主动读取：模型调 skill_load(sid) / skill_list() 取全文或目录。

开关状态存在 data/agent/skills_state.json：关掉的技能不出现在索引里，也不能被自动注入，
但文件不动（用户可能只是暂时不想让它插手）。
"""
from __future__ import annotations

import json
import os
import re
import time

import config

# 注入上限：一个技能正文最多带这么多字。技能是「打法」，8000 字足够，再多是塞资料。
BODY_INJECT_LIMIT = 8000
# 索引上限：技能多了不能把系统提示撑爆，超出就截断并提示用 skill_list 看全。
INDEX_LIMIT_CHARS = 1600
INDEX_LIMIT_SKILLS = 60

_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,47}$')
_FM_RE = re.compile(r'^---\s*\n(.*?)\n---\s*\n', re.S)
_STATE_LOCK = None


def _state_path() -> str:
    return os.path.join(config.AGENT_HOME, 'skills_state.json')


def _log(msg: str) -> None:
    """加载轨迹记一行：排查「为什么这轮没用技能」时靠它。"""
    try:
        d = os.path.join(config.BASE, 'logs')
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'agent_skills.log'), 'a', encoding='utf-8') as f:
            f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg))
    except OSError:
        pass


def log(msg: str) -> None:
    """对外记一行轨迹（runtime / 接口用）。"""
    _log(msg)


def skill_dirs() -> list[tuple[str, str]]:
    """返回 [(目录, 来源标记)]，先内置后用户目录（用户覆盖内置）。"""
    out: list[tuple[str, str]] = []
    for d in (os.path.join(config.BASE, 'skills'),
              os.path.join(config.AGENT_HOME, 'skills')):
        if os.path.isdir(d):
            out.append((d, 'builtin' if d.startswith(config.BASE) else 'user'))
    return out


def _split_list(v: str) -> list[str]:
    return [x.strip() for x in re.split(r'[,，、;；]', v or '') if x.strip()]


def _parse_meta(text: str) -> dict:
    m = _FM_RE.match(text or '')
    if not m:
        return {}
    meta: dict = {}
    for line in m.group(1).splitlines():
        if ':' not in line:
            continue
        k, v = line.split(':', 1)
        k, v = k.strip(), v.strip()
        if not k:
            continue
        if k in ('triggers', 'tools'):
            meta[k] = _split_list(v)
        else:
            meta[k] = v
    return meta


def _read(path: str) -> tuple[dict, str]:
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            text = f.read()
    except OSError:
        return {}, ''
    meta = _parse_meta(text)
    body = _FM_RE.sub('', text, count=1).strip()
    return meta, body


def _record(path: str, source: str) -> dict | None:
    meta, body = _read(path)
    sid = (meta.get('id') or os.path.splitext(os.path.basename(path))[0]).strip()
    if not sid:
        return None
    name = (meta.get('name') or sid).strip()
    return {
        'id': sid,
        'name': name,
        'kind': (meta.get('kind') or 'writing').strip(),
        'doctype': (meta.get('doctype') or '').strip(),
        'summary': (meta.get('summary') or meta.get('description') or '').strip(),
        'triggers': meta.get('triggers') or [],
        'tools': meta.get('tools') or [],
        'when': (meta.get('when') or '').strip(),
        'body': body,
        'chars': len(body),
        'path': path,
        'source': source,
        'default_enabled': meta.get('enabled', '').lower() not in ('false', '0', 'no'),
    }


def _load_state() -> dict:
    try:
        with open(_state_path(), encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(state: dict) -> None:
    os.makedirs(config.AGENT_HOME, exist_ok=True)
    tmp = _state_path() + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, _state_path())


def set_enabled(sid: str, on: bool) -> dict:
    rec = get(sid)
    if rec is None:
        raise KeyError(f'没有「{sid}」这个技能')
    state = _load_state()
    state[sid] = bool(on)
    _save_state(state)
    _log(f'toggle {sid} -> {bool(on)}')
    return get(sid) or rec


def all_skills(*, include_disabled: bool = False) -> dict[str, dict]:
    """id -> 记录。同名 id 用户目录覆盖内置。"""
    state = _load_state()
    out: dict[str, dict] = {}
    for d, source in skill_dirs():
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            if not n.endswith('.md') or n.startswith('.'):
                continue
            rec = _record(os.path.join(d, n), source)
            if not rec:
                continue
            sid = rec['id']
            rec['enabled'] = bool(state.get(sid, rec['default_enabled']))
            out[sid] = rec
    if not include_disabled:
        out = {k: v for k, v in out.items() if v['enabled']}
    return out


def get(sid: str, *, include_disabled: bool = True) -> dict | None:
    sid = (sid or '').strip()
    if not sid:
        return None
    alls = all_skills(include_disabled=include_disabled)
    if sid in alls:
        return alls[sid]
    low = sid.lower()
    for k, v in alls.items():
        if k.lower() == low or v['name'] == sid:
            return v
    for k, v in alls.items():
        if low and (low in v['name'].lower() or sid in v['triggers']):
            return v
    return None


def resolve(sid: str) -> dict | None:
    """取一个技能（含已关闭的），用于工具读取；关闭的技能要给出明确提示。"""
    return get(sid, include_disabled=True)


def index_lines(*, max_skills: int = INDEX_LIMIT_SKILLS) -> list[str]:
    lines = []
    for s in sorted(all_skills().values(), key=lambda x: (x['kind'], x['id'])):
        trig = '、'.join(s['triggers'][:6])
        line = f"- {s['id']}｜{s['name']}：{s['summary']}"
        if trig:
            line += f"（触发：{trig}）"
        lines.append(line)
        if len(lines) >= max_skills:
            break
    return lines


def index_text(*, limit: int = INDEX_LIMIT_CHARS) -> str:
    """系统提示里的技能索引。技能多了按字数截断，并说明还有多少。"""
    alls = all_skills()
    lines = index_lines()
    if not lines:
        return ''
    text = ''
    for i, line in enumerate(lines):
        if text and len(text) + len(line) + 1 > limit:
            left = len(alls) - i
            text += f'\n…（还有 {left} 个技能，用 skill_list 查看）'
            break
        text += ('\n' if text else '') + line
    return text


def match(text: str, *, limit: int = 3) -> list[dict]:
    """按触发词/名称/摘要给技能打分，返回命中的前几个（score 高到低）。

    评分口径：id/名称整串命中 3 分，触发词命中 3+词长 分（越长越具体），
    摘要里的词命中 1 分。阈值 3 就是「至少命中一个触发词或名称」——
    宁可少注入，也不要每轮都塞错技能。
    """
    text = (text or '').strip()
    if not text:
        return []
    low = text.lower()
    scored: list[dict] = []
    for s in all_skills().values():
        score = 0
        # 名称/ID 整串命中
        if s['id'] and s['id'].lower() in low:
            score += 3
        if s['name'] and s['name'] in text:
            score += 3
        for t in s['triggers']:
            if t and t.lower() in low:
                # 触发词越长越具体：「有没有问题」比「报告」更能说明用户在干什么
                score += 3 + min(len(t), 8)
        for w in re.split(r'[\s，。、；：！？,.;:!?（）()\[\]【】]+', s['summary']):
            if len(w) >= 2 and w in text:
                score += 1
        if score >= 3:
            scored.append({'id': s['id'], 'name': s['name'], 'kind': s['kind'],
                           'score': score, 'summary': s['summary']})
    scored.sort(key=lambda x: (-x['score'], x['id']))
    return scored[:limit]


# 「这句话是在让我干活」的信号词。只命中名词（比如一句「报告」）不算，
# 否则用户问「这个报告写了什么」也会被塞一份《公文写作》，反而误导。
_INTENT_RE = re.compile(
    r'(写|起草|拟(定|制)?|编制|生成|制作|做(一|个|份|张|套)|出(一|个|份|张)|'
    r'来(一|个|份|张)|修订|改稿|改一改|改(一|个|下)|润色|整理|汇总|'
    r'列(一|个|份)|质检|检查|审核|审一|校核|把把关|'
    r'有没有.{0,4}(问题|毛病|错)|有(什么|啥)问题)')


def select(text: str, *, kind: str = '', explicit: str = '') -> dict | None:
    """挑本轮要注入的技能。

    优先级：用户/前端点名 > 触发词命中（写文稿时优先 writing 类）。
    返回 {id, name, body, reason, score} 或 None。
    """
    if explicit:
        s = get(explicit, include_disabled=False)
        if s:
            return {'id': s['id'], 'name': s['name'], 'body': s['body'],
                    'reason': 'explicit', 'score': 99}
        _log(f'miss explicit={explicit!r}')
    hits = [h for h in match(text) if get(h['id'], include_disabled=False)]
    if not hits:
        return None
    # 打招呼/纯提问不注入：「这个报告讲了啥」不该被塞一份《公文写作》。
    if kind != 'docx' and not _INTENT_RE.search(text):
        return None
    if kind == 'docx':
        writing = [h for h in hits if get(h['id'], include_disabled=False)['kind'] == 'writing']
        if writing:
            hits = writing
    top = hits[0]
    s = get(top['id'], include_disabled=False)
    if not s:
        return None
    return {'id': s['id'], 'name': s['name'], 'body': s['body'],
            'reason': 'auto', 'score': top['score']}


def injection_block(sel: dict, *, limit: int = BODY_INJECT_LIMIT) -> str:
    """把选中的技能拼成系统提示里的一段。"""
    body = (sel.get('body') or '').strip()
    if not body:
        return ''
    if len(body) > limit:
        body = body[:limit] + '\n…（技能过长已截断，剩余部分用 skill_load 读）'
    how = '用户指定' if sel.get('reason') == 'explicit' else '按你这句话命中'
    return (f"【本轮已加载技能：{sel['name']}（{sel['id']}），{how}】\n"
            f'下面的骨架、条款写法、禁令和自检清单是硬要求，照它做，不要自己发明结构。\n\n'
            f'{body}')


# --- 用户自建技能的写接口（界面「新建 / 编辑技能」用） --------------------

def _user_dir() -> str:
    d = os.path.join(config.AGENT_HOME, 'skills')
    os.makedirs(d, exist_ok=True)
    return d


def path_for(sid: str) -> str | None:
    s = get(sid)
    return s['path'] if s else None


def save_skill(sid: str, *, name: str, summary: str = '', triggers: str = '',
               kind: str = 'any', body: str = '', enabled: bool = True) -> dict:
    """写一个用户技能到 data/agent/skills/<id>.md（不碰内置技能文件）。"""
    sid = (sid or '').strip()
    if not _ID_RE.match(sid):
        raise ValueError('技能 id 只能用字母、数字、点、下划线、连字符，2-48 位，字母或数字开头')
    if not (name or '').strip():
        raise ValueError('技能名不能为空')
    if len(body or '') > 200000:
        raise ValueError('技能正文超过 20 万字符')
    d = _user_dir()
    tg = _split_list(triggers)
    lines = ['---', f'id: {sid}', f'name: {name.strip()}',
             f'kind: {(kind or "any").strip()}', f'summary: {(summary or "").strip()}',
             'triggers: ' + ', '.join(tg), '---', '', (body or '').strip(), '']
    path = os.path.join(d, sid + '.md')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    state = _load_state()
    state[sid] = bool(enabled)
    _save_state(state)
    _log(f'save {sid} by=user chars={len(body or "")}')
    return get(sid) or {}


def delete_skill(sid: str) -> bool:
    """只删用户目录里的技能；内置技能要删就改代码，不给界面开口子。"""
    d = os.path.realpath(_user_dir())
    path = os.path.join(d, (sid or '').strip() + '.md')
    real = os.path.realpath(path)
    if os.path.dirname(real) != d or not os.path.isfile(real):
        return False
    os.remove(real)
    state = _load_state()
    state.pop(sid, None)
    _save_state(state)
    _log(f'delete {sid} by=user')
    return True
