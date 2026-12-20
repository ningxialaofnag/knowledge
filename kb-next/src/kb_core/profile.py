# 由 scripts/extract_kb_core.py 从 rag-stack/agent/profile.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""agent/profile.py — 单位长期记忆：这些事只该说一次（Q-13）。

问题不是「记不住」，而是**每次都要重说一遍**：
「我们单位叫××」「落款用××」「文号是××〔2026〕××号」「我们习惯叫『智能巡检
机器人』不是『巡检机器人』」。这些话每轮都要用户重打，模型每次都可能写错。

这里存两类东西：
  1. 事实（单位全称/简称/常用文号/默认落款/联系人）——写文件时直接填，不让模型猜；
  2. 约定（文风、标准用语、禁用词、常用引用标准）——注入到写作提示里。

存 `data/agent/profile.json`，原子写（临时文件 + os.replace），
任何一步失败都不影响对话，只是这次不生效。
"""
from __future__ import annotations

import json
import os
import tempfile

from kb_core import config

DATA = config.KB_AGENT_HOME
PATH = os.path.join(DATA, 'profile.json')

# 字段说明：键 -> (中文名, 一句话用途)。键名会直接被模型用，所以用英文，
# 但 profile_set 同时认中文名（aliases 里那张表）。
FIELDS: dict[str, tuple[str, str]] = {
    'org_full': ('单位全称', '文件封面、落款、正文提到的本单位全称'),
    'org_short': ('单位简称', '正文里第二次及以后怎么称呼本单位'),
    'doc_prefix': ('发文字号前缀', '如「国电电力〔2026〕」，生成公文时自动接序号'),
    'author': ('默认落款', 'doc_write / doc_long_write 没给 author 时用它'),
    'department': ('主责部门', '归口管理部门，条款主语优先用它'),
    'contact': ('联系人', '文末联系人姓名'),
    'phone': ('联系电话', '文末联系电话'),
    'style': ('文风偏好', '如「简洁、少套话」「偏严谨、条款化」'),
    'terms': ('标准用语', '「旧叫法=统一叫法」或写「统一用××，不要用××」'),
    'standards': ('常用引用标准', '本单位常引的 GB/DL/T 号，写作时优先引用'),
    'banned': ('禁用词', '明确不想出现的词，如「高度重视」「进一步加强」'),
}

ALIASES = {cn: k for k, (cn, _) in FIELDS.items()}
ALIASES.update({
    '单位': 'org_full', '全称': 'org_full', '公司': 'org_full',
    '简称': 'org_short', '文号': 'doc_prefix', '发文字号': 'doc_prefix',
    '落款': 'author', '部门': 'department', '电话': 'phone',
    '文风': 'style', '用语': 'terms', '术语': 'terms',
    '标准': 'standards', '禁用': 'banned',
})


def _atomic_write(data: dict) -> None:
    os.makedirs(DATA, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA, prefix='.profile-', suffix='.json')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, PATH)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def load() -> dict:
    try:
        with open(PATH, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001 没有/损坏都当空，不影响对话
        return {}


def canon(key: str) -> str:
    k = str(key or '').strip()
    if k in FIELDS:
        return k
    return ALIASES.get(k, k)


def save(patch: dict, *, replace: bool = False) -> dict:
    """写入若干字段。空值 '' 表示删掉这个字段（不是记一条空话）。"""
    cur = {} if replace else load()
    for k, v in (patch or {}).items():
        k = canon(k)
        if not k:
            continue
        if v in (None, '', [], {}):
            cur.pop(k, None)
        else:
            cur[k] = v if isinstance(v, (list, dict)) else str(v).strip()
    cur['updated_at'] = _now()
    _atomic_write(cur)
    return cur


def _now() -> str:
    import datetime
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M')


# --- 给提示词用 -----------------------------------------------------------

def prompt_block() -> str:
    """注入系统提示的紧凑块。没配置就返回空串，绝不占地方。"""
    p = load()
    lines = []
    for k, (cn, use) in FIELDS.items():
        v = p.get(k)
        if not v:
            continue
        if isinstance(v, list):
            v = '、'.join(str(x) for x in v if str(x).strip())
        v = str(v).strip()
        if v:
            lines.append(f'- {cn}：{v}')
    if not lines:
        return ''
    return ('## 本单位固定信息（长期记忆，直接照用，不要再问用户）\n'
            '以下是用户已经交代过的单位信息和写作约定。写文件时**直接用**，'
            '不要反问、不要写「××公司」占位：\n' + '\n'.join(lines)
            + '\n\n如果需要补充或修改，用 `profile_set` 记下来，下次自动生效。')


def writing_hint() -> str:
    """给长文档内部写作提示用的一句话约定（不回灌整段）。"""
    p = load()
    bits = []
    if p.get('org_short'):
        bits.append(f'本单位简称统一用「{p["org_short"]}」')
    if p.get('org_full') and p.get('org_short'):
        bits.append(f'首次出现写全称「{p["org_full"]}」并括注简称')
    if p.get('department'):
        bits.append(f'归口部门写「{p["department"]}」')
    if p.get('style'):
        bits.append(f'文风：{p["style"]}')
    if p.get('terms'):
        bits.append(f'用语：{p["terms"]}')
    if p.get('banned'):
        bits.append(f'不要出现：{p["banned"]}')
    if p.get('standards'):
        bits.append(f'常用标准：{p["standards"]}')
    return ('本单位约定：' + '；'.join(bits)) if bits else ''


def defaults(author: str = '', date_text: str = '', doc_no: str = '') -> dict:
    """缺省值补位：用户/模型没给落款、日期、文号时用 profile 里的。"""
    p = load()
    out = {'author': author, 'date_text': date_text, 'doc_no': doc_no}
    if not (author or '').strip() and p.get('author'):
        out['author'] = p['author']
    if not (doc_no or '').strip() and p.get('doc_prefix'):
        out['doc_no'] = p['doc_prefix']
    if not (date_text or '').strip():
        import datetime
        out['date_text'] = _cn_date(datetime.date.today())
    return out


def _cn_date(d) -> str:
    return f'{d.year}年{d.month}月{d.day}日'


def apply_terms(text: str) -> str:
    """把「旧叫法=统一叫法」的约定落到正文上（保守：只替换明确写了的）。"""
    p = load()
    terms = p.get('terms')
    if not terms or not isinstance(terms, str):
        return text
    for seg in terms.replace('；', ';').split(';'):
        if '=' not in seg:
            continue
        old, new = [x.strip() for x in seg.split('=', 1)]
        if old and new and old != new and len(old) >= 2:
            text = text.replace(old, new)
    return text


def summary() -> str:
    """一行摘要，给工具返回用。"""
    p = load()
    if not p:
        return '还没有记录任何单位信息（用 profile_set 设置单位全称、落款、文号前缀等）'
    bits = []
    for k, (cn, _) in FIELDS.items():
        v = p.get(k)
        if v:
            bits.append(f'{cn}={v}')
    return '；'.join(bits)
