#!/usr/bin/env python3
"""extlib.zh — 外文条目的中英对照（中文译述 + 原文保留）。

为什么需要这一层：学术文献库抓的多是 arXiv 等英文源，向量模型是中文 BGE，
中文提问命中英文原文的概率很低；页面上也只有英文，用户看不懂。做法是给每条
外文条目再写一份「中文译述」，作为额外切片追加到同一 doc_id（meta.kind='zh'），
原文一行不动——既让中文提问能命中，也保住「原文可核对」这条底线。

关键决定：
- 判定用「中文字符占比 < 8% 且拉丁字母占比 > 30%」而不是「有没有中文」：
  中文论文里夹一堆英文术语很常见，按「有英文就算外文」会误翻大量中文文档。
  短文本（<200 字）不判：样本太小时占比噪声大，标题/摘要短句不值得调模型。
- 只做译述，不做逐句翻译：逐句翻译又贵又容易失真，而检索/阅读需要的是
  「这篇讲什么、结论是什么、术语怎么对」。
- 术语必须保留英文原文（如 energy storage（储能））：读者要拿英文关键词回去
  查原文；术语条目里的英文还必须能在原文中找到，找不到就丢掉（防编造）。
- 任何失败都返回 ok=False 并带原因，调用方（采集器）只记 meta.zh_error，
  不让翻译拖垮入库。
"""
from __future__ import annotations

import os
import re
import sys
import time
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

# 语言判定的两个阈值：写死成常量而不是配置项——它们只影响「要不要花一次 LLM」，
# 调参收益很低，但被页面改成脏值会让整库误判。
MIN_LEN = 200
MAX_CJK_RATIO = 0.08
MIN_LATIN_RATIO = 0.30
MAX_CHARS = 9000

_CJK_RE = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]')
_LATIN_RE = re.compile(r'[A-Za-z]')

SYSTEM_PROMPT = '''你是电力/能源领域的技术翻译。把外文文献或标准读一遍，输出中英对照的译述。
只输出严格 JSON（不要 markdown 代码块、不要任何解释），结构如下：
{
  "zh_title": "中文标题（30 字内，准确，不夸大）",
  "zh_summary": "中文译述（300-600 字：这份文件研究/规定了什么问题、用了什么方法或依据、结论或要求是什么）",
  "zh_points": ["关键结论或条款的中文意译（每条 40-80 字）"],
  "terms": [{"en": "energy storage", "zh": "储能"}]
}
要求：
- 术语第一次出现时保留英文原文并加中文，例如 energy storage（储能）；
- 不要编造原文没有的数字、单位、结论；原文没写清楚的地方就写「原文未说明」，不要猜；
- zh_points 3-6 条，按重要性排序，不要重复摘要里的句子；
- terms 取 3-10 个对理解本文最重要的术语；
- 只做翻译与结构化，不要写推荐、评价或与本文件无关的背景。'''

# 译述最少多少字：模型偶尔只回一句「本文研究了储能」，这种译文放到页面上
# 反而误导读者，按失败处理让用户重试。
MIN_SUMMARY = 60


def _now() -> str:
    return datetime.now().isoformat(timespec='seconds')


# --------------------------------------------------------------------------
# 语言判定
# --------------------------------------------------------------------------
def is_foreign(text: str) -> bool:
    """是否外文（需要中英对照）。

    判定口径：中文字符占比 < 8% 且拉丁字母占比 > 30%，且样本长度 >= 200。
    两个条件同时成立才算外文——只满足「中文少」的可能是纯符号/公式表，
    只满足「英文多」的可能是中文文档里的英文附录。
    """
    text = str(text or '')
    if len(text) < MIN_LEN:
        return False
    total = len(text)
    cjk = len(_CJK_RE.findall(text))
    latin = len(_LATIN_RE.findall(text))
    return (cjk / total) < MAX_CJK_RATIO and (latin / total) > MIN_LATIN_RATIO


# --------------------------------------------------------------------------
# 翻译
# --------------------------------------------------------------------------
def _str_value(value, limit: int = 2000) -> str:
    if value is None:
        return ''
    return str(value).strip()[:limit]


def _points(value, limit: int = 6) -> list[str]:
    """要点归一：接受字符串或 {"text": ...}，去空去重限条数。"""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    out, seen = [], set()
    for item in value:
        if isinstance(item, dict):
            item = item.get('text') or item.get('zh') or item.get('point') or ''
        s = _str_value(item, 300)
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def _terms(value, source_text: str, limit: int = 12) -> list[dict]:
    """术语表归一：en/zh 都要有，且 en 必须能在原文里找到（不区分大小写）。

    丢掉原文找不到的术语是刻意的：模型很爱把「相关领域常见术语」也塞进来，
    这些词读者拿回原文根本搜不到，等于编造出处。
    """
    if not isinstance(value, (list, tuple)):
        return []
    haystack = source_text.lower()
    out, seen = [], set()
    for item in value:
        if not isinstance(item, dict):
            continue
        en = _str_value(item.get('en'), 120)
        zh = _str_value(item.get('zh'), 120)
        if not en or not zh:
            continue
        if en.lower() not in haystack:
            continue
        key = en.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({'en': en, 'zh': zh})
        if len(out) >= limit:
            break
    return out


def translate_doc(title: str, text: str, max_chars: int = MAX_CHARS) -> dict:
    """把外文条目译成中文译述，返回 ``{ok, zh_title, zh_summary, zh_points, terms, ms}``。

    失败时 ok=False 且带 error；调用方据此记 meta.zh_error，不阻塞入库。
    """
    started = time.monotonic()
    out = {'ok': False, 'zh_title': '', 'zh_summary': '', 'zh_points': [],
           'terms': [], 'ms': 0, 'error': ''}
    body = str(text or '').strip()
    if not body:
        out['error'] = '正文为空'
        return out
    try:
        limit = max(1, int(max_chars))
    except (TypeError, ValueError):
        limit = MAX_CHARS

    # 延迟导入：本模块的 is_foreign 是纯函数，语言判定测试不该被迫加载
    # LanceDB/向量模型那一整条依赖链（extlib.kpage → extlib.store）。
    from extlib.kpage import chat_json

    user_text = '文件标题：%s\n\n原文（可能截断）：\n%s' % (
        str(title or '').strip(), body[:limit])
    try:
        data = chat_json(SYSTEM_PROMPT, user_text, max_tokens=2600, temperature=0.2)
    except RuntimeError as e:
        out['error'] = str(e)
        out['ms'] = int((time.monotonic() - started) * 1000)
        return out

    zh_title = _str_value(data.get('zh_title'), 120)
    zh_summary = _str_value(data.get('zh_summary'), 2000)
    points = _points(data.get('zh_points'))
    terms = _terms(data.get('terms'), body)
    if not zh_title:
        error = 'LLM 未给出中文标题'
    elif len(zh_summary) < MIN_SUMMARY:
        error = 'LLM 译述过短（%d 字）' % len(zh_summary)
    elif not points:
        error = 'LLM 未给出关键要点'
    else:
        error = ''
    if error:
        out['error'] = error
        out['ms'] = int((time.monotonic() - started) * 1000)
        return out

    out.update(ok=True, zh_title=zh_title, zh_summary=zh_summary,
               zh_points=points, terms=terms,
               ms=int((time.monotonic() - started) * 1000))
    return out


def apply_to_meta(result: dict, lang: str = 'en') -> dict:
    """把翻译结果变成可并入 meta 的 dict：``{'lang','zh','zh_at'}``。

    失败时返回 ``{'lang','zh_error','zh_at'}``：采集器要靠 zh_error 让用户在
    详情页看到「未译述 + 原因」，而不是静默什么都没有。
    """
    meta = {'lang': lang or 'en', 'zh_at': _now()}
    if not isinstance(result, dict) or not result.get('ok'):
        error = ''
        if isinstance(result, dict):
            error = str(result.get('error') or '')
        meta['zh_error'] = error or '译述失败'
        return meta
    meta['zh'] = {
        'zh_title': result.get('zh_title') or '',
        'zh_summary': result.get('zh_summary') or '',
        'zh_points': list(result.get('zh_points') or []),
        'terms': list(result.get('terms') or []),
    }
    return meta


def to_chunk_texts(result: dict) -> list[str]:
    """把译述压成可检索的中文切片（1 段，由 store.add_chunks 再切块）。

    为什么拼成「标题 + 摘要 + 要点 + 术语」：向量检索命中的是字面语义，
    中文标题/摘要覆盖整体主题，要点覆盖细节，术语表让「energy storage」这类
    英文关键词也能和中文「储能」对齐到同一段文字上。
    """
    if not isinstance(result, dict) or not result.get('ok'):
        return []
    parts = []
    title = str(result.get('zh_title') or '').strip()
    summary = str(result.get('zh_summary') or '').strip()
    points = [str(p).strip() for p in (result.get('zh_points') or []) if str(p or '').strip()]
    terms = result.get('terms') or []
    if title:
        parts.append('中文标题：' + title)
    if summary:
        parts.append('中文译述：' + summary)
    if points:
        parts.append('关键要点：\n' + '\n'.join(
            '%d. %s' % (i + 1, p) for i, p in enumerate(points)))
    term_texts = []
    for item in terms:
        if not isinstance(item, dict):
            continue
        en = str(item.get('en') or '').strip()
        zh = str(item.get('zh') or '').strip()
        if en and zh:
            term_texts.append('%s（%s）' % (en, zh))
    if term_texts:
        parts.append('术语对照：' + '；'.join(term_texts))
    text = '\n\n'.join(parts).strip()
    return [text] if text else []
