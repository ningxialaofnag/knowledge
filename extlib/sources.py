#!/usr/bin/env python3
"""extlib.sources — 5 个预置外部采集源。

每个源一个 fetch_<key>(limit) 函数，返回候选文档字典列表：
    {'title','source_url','publisher','text','std_no','pub_date','impl_date',
     'doc_type','source_name'}

抓取纪律（契约要求，也是这个模块唯一重要的事）：
- 任何异常都在函数内部 try/except 吞掉并写 rag_utils.log，返回 []（或已抓到的
  部分结果），绝不中断整轮采集；
- 抓不到正文就丢掉该候选，绝不编造标题/摘要/正文凑条数；
- 一律 https；列表页解析失败按「本轮到此为止」处理，不去猜页面结构。
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import rag_utils as ru
import extlib.fetcher as fetcher

# 中文标准号：GB / GB/T / DL / DL/T / NB / NB/T / Q/GDW / GB/Z ...
STD_NO_RE = re.compile(
    r'\b((?:Q/GDW|GB/Z|GB/T|GB|DL/T|DL|NB/T|NB|JB/T|JJG|YD/T|YD)\s*\d+(?:[.\-]\d+)*\s*[-—]\s*\d{4})'
)
# 只在正文里出现这些词，才算「电力/能源/安全」相关的候选，避免抓到导航垃圾
KEYWORDS = ('电力', '能源', '电网', '标准', '规范', '导则', '安全', '新能源',
            '光伏', '风电', '储能', '数字化', '网络安全', '工控', '监控系统')

# 政府站首页混着大量「宣讲/调研/会见」类新闻，它们也会命中 KEYWORDS（能源、安全），
# 但作为规范依据没有价值。没有标准号时按这个表剔掉，避免采集库被新闻灌满。
NEWS_NOISE = ('宣讲', '调研', '会见', '座谈', '召开', '会议', '活动', '培训',
              '招聘', '干部', '学习', '签署', '走访', '慰问', '论坛', '展览',
              '访谈', '专题', '视频', '图片', '直播', '招聘', '公示名单')

_ANCHOR_RE = re.compile(r'(?is)<a\b[^>]*href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>')
_META_DATE_RE = re.compile(r'(20\d{2})\s*[-年/.]\s*(\d{1,2})\s*[-月/.]\s*(\d{1,2})')


# --------------------------------------------------------------------------
# 公共小工具
# --------------------------------------------------------------------------
def _cand(*, title, source_url, publisher, text, std_no='', pub_date='',
          impl_date='', doc_type='html', source_name='') -> dict:
    """统一候选结构（键名与契约一致，缺的字段给空串而不是 None）。"""
    return {
        'title': (title or '').strip(),
        'source_url': (source_url or '').strip(),
        'publisher': (publisher or '').strip(),
        'text': (text or '').strip(),
        'std_no': (std_no or '').strip(),
        'pub_date': (pub_date or '').strip(),
        'impl_date': (impl_date or '').strip(),
        'doc_type': (doc_type or 'html').strip(),
        'source_name': (source_name or '').strip(),
    }


def _mark(cand: dict, doc: dict) -> dict:
    """把抓取层的增量结论带到候选上（采集器据此统计「没重复下载」）。"""
    if isinstance(cand, dict) and isinstance(doc, dict):
        cand['cached'] = bool(doc.get('cached'))
        # 304 = 到期复查了、服务器说没变（一个字节正文都没下）
        cand['rechecked'] = bool(doc.get('not_modified'))
        cand['archive_action'] = str(doc.get('archive_action') or '')
    return cand


def _anchors(html: str, base_url: str):
    """提取页内链接：只留 http(s) 绝对地址，跳过锚点/脚本/邮件。

    2026-12-13 起 http 也收：不少部委站只有 http 入口（抓取层本来就允许 http），
    只认 https 会让「自加网站」在 http 站点上一条都抓不到，还不报错。
    """
    out = []
    seen = set()
    for href, inner in _ANCHOR_RE.findall(html or ''):
        href = (href or '').strip()
        if not href or href.startswith(('#', 'javascript:', 'mailto:', 'tel:')):
            continue
        url = urllib.parse.urljoin(base_url, href)
        if not url.lower().startswith(('http://', 'https://')) or url in seen:
            continue
        title = fetcher.html_to_text(inner)
        title = re.sub(r'\s+', ' ', title).strip()
        if len(title) < 4:
            continue
        seen.add(url)
        out.append((url, title))
    return out


def _date_from(text: str) -> str:
    """从标题/正文里捞一个 YYYY-MM-DD 日期，捞不到返回 ''。"""
    m = _META_DATE_RE.search(text or '')
    if not m:
        return ''
    y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return ''
    return f'{y}-{mo:02d}-{d:02d}'


def _std_no(text: str) -> str:
    m = STD_NO_RE.search(text or '')
    return re.sub(r'\s*[-—]\s*', '-', m.group(1)).strip() if m else ''


def _relevant(text: str) -> bool:
    t = text or ''
    return any(k in t for k in KEYWORDS)


def _kw_hit(text: str, keywords=None) -> bool:
    """有用户关键词就用用户的（页面上「采集什么知识」），没有才用内置词表。"""
    kws = [k for k in (keywords or []) if str(k).strip()]
    if kws:
        t = text or ''
        return any(k in t for k in kws)
    return _relevant(text)


def _is_news(text: str) -> bool:
    """标题看起来是活动/会议新闻（没有标准号时用来剔除）。"""
    t = text or ''
    return any(k in t for k in NEWS_NOISE)


def _scrape_list(page_url: str, *, publisher: str, source_name: str,
                 limit: int, url_need=(), title_need=(), publisher_text='',
                 keywords=None) -> list[dict]:
    """通用的「列表页 → 正文页」抓取：拿到链接后逐篇抓正文。

    url_need / title_need 用来过滤导航链接（政府站首页一半是菜单和专题入口）；
    publisher_text 是列表页里额外要扫的文本（有时标题里缺关键词，正文里有）。
    """
    page = fetcher.fetch_text(page_url, timeout=25, retries=1)
    if not page:
        ru.log.info('extlib [%s] 列表页未取到: %s', source_name, page_url)
        return []
    kws = [k for k in (keywords or []) if str(k).strip()]
    def _hit(t):
        if kws:
            return any(k in t for k in kws)
        return _relevant(t)
    picked = []
    for url, title in _anchors(page, page_url):
        if url_need and not any(n in url for n in url_need):
            continue
        if title_need and not any(n in title for n in title_need):
            continue
        if not _hit(title + ' ' + publisher_text) and not _std_no(title):
            continue
        picked.append((url, title))
        if len(picked) >= max(1, limit) * 2:
            break

    out = []
    for url, title in picked:
        if len(out) >= limit:
            break
        doc = fetcher.fetch_document(url, source_name=source_name)
        if not doc['ok']:
            continue
        out.append(_mark(_cand(title=title, source_url=url, publisher=publisher,
                               text=doc['text'], std_no=_std_no(title) or _std_no(doc['text'][:400]),
                               pub_date=_date_from(title), impl_date=_date_from(doc['text'][:300]),
                               doc_type=doc['doc_type'], source_name=source_name), doc))
    return out


# --------------------------------------------------------------------------
# 1) 全国标准信息公共服务平台（国标/行标）
# --------------------------------------------------------------------------
OPENSTD_HOME = 'https://openstd.samr.gov.cn/bzgk/gb/'
# 2026-12 实测：openstd 的 std_list 列表页改成 JS 渲染（页面里没有 std_detail 锚点，
# 结果由 ajax 异步填），而 std.samr.gov.cn 的查询接口仍返回 JSON——改走接口。
OPENSTD_SEARCH = 'https://std.samr.gov.cn/gb/search/gbQueryPage'
OPENSTD_QUERIES = ('电力', '储能', '新能源', '网络安全')


def _plain(v) -> str:
    """平台字段里偶尔夹 <sacinfo> 之类标签，抹掉。"""
    return re.sub(r'<[^>]+>', '', str(v or '')).strip()


def fetch_openstd(limit: int = 20, keywords=None) -> list[dict]:
    """国家标准查询接口（电力/储能/新能源/网络安全方向）。

    只收标准元数据（标准号/名称/状态/发布日期/详情页），不收全文——
    全文多受版权限制，做引用核验用元数据足够。接口结构变了返回 []，不猜。
    """
    out: list[dict] = []
    seen = set()
    try:
        per = max(5, min(int(limit), 20))
        for kw in ([k for k in (keywords or []) if k] or OPENSTD_QUERIES):
            if len(out) >= limit:
                break
            # 2026-12-29：以前只取第 1 页 20 条（“电力”实测 total=629）。
            # 现在按 pageNumber 翻页直到取完/达到 limit；metadata-only，开销小。
            page = 1
            while len(out) < limit and page <= 200:
                q = urllib.parse.urlencode({'searchText': kw, 'pageNumber': page,
                                           'pageSize': per})
                data = fetcher.fetch_json(OPENSTD_SEARCH + '?' + q, timeout=25, retries=1)
                if not isinstance(data, dict):
                    break
                rows = data.get('rows') or []
                if not rows:
                    break
                for row in rows:
                    if len(out) >= limit:
                        break
                    code = _plain(row.get('C_STD_CODE'))
                    name = _plain(row.get('C_C_NAME') or row.get('C_EN_NAME'))
                    std_no = _std_no(code)
                    if not std_no or not name or std_no in seen:
                        continue
                    seen.add(std_no)
                    state = _plain(row.get('STATE'))
                    act = _plain(row.get('ACT_DATE'))
                    detail = ''
                    if row.get('id'):
                        detail = 'https://std.samr.gov.cn/gb/search/gbDetailed?id=' + str(row['id'])
                    text = f'{std_no} {name}'
                    if state:
                        text += f'\n状态：{state}'
                    if act:
                        text += f'\n发布日期：{act}'
                    text += '\n来源：国家标准全文公开系统（仅元数据，全文见官网/购买）'
                    out.append(_cand(
                        title=f'{std_no} {name}', source_url=detail or OPENSTD_HOME,
                        publisher='国家标准化管理委员会', text=text,
                        std_no=std_no, pub_date=_date_from(act), impl_date='',
                        doc_type='txt', source_name='openstd'))
                try:
                    total = int(data.get('total') or 0)
                except (TypeError, ValueError):
                    total = 0
                if total and page * per >= total:
                    break
                if len(rows) < per:
                    break
                page += 1
    except Exception as e:
        ru.log.warning('extlib [openstd] 采集异常: %s', e)
    return out[:limit]


# --------------------------------------------------------------------------
# 2) 国家能源局（政策文件、技术导则、监管规范）
# --------------------------------------------------------------------------
# 2026-12 实测：/policy/ 与 /xwzx/yaowen.htm 均已 404；现行列表是下面这几个
# （/policy/zxwj.htm 等三个是 JS 渲染的空壳，抓不到锚点，不用）。
NEA_URLS = (
    'https://www.nea.gov.cn/',
    'https://www.nea.gov.cn/nyflfg/index.htm',
    'https://www.nea.gov.cn/politics/2015v/zc.htm',
)


def fetch_nea(limit: int = 20, keywords=None) -> list[dict]:
    """能源局站内列表页逐页抓，命中「政策/规范/导则/安全」的才收。"""
    out: list[dict] = []
    try:
        for list_url in NEA_URLS:
            if len(out) >= limit:
                break
            page = fetcher.fetch_text(list_url, timeout=25, retries=1)
            if not page:
                ru.log.info('extlib [nea] 列表页未取到: %s', list_url)
                continue
            picked = []
            for url, title in _anchors(page, list_url):
                if _is_news(title) and not _std_no(title):
                    continue
                if not _kw_hit(title, keywords) and not _std_no(title):
                    continue
                picked.append((url, title))
                if len(picked) >= max(1, limit):
                    break
            for url, title in picked:
                if len(out) >= limit:
                    break
                doc = fetcher.fetch_document(url, source_name='nea')
                if not doc['ok']:
                    continue
                out.append(_mark(_cand(
                    title=title, source_url=url, publisher='国家能源局',
                    text=doc['text'],
                    std_no=_std_no(title) or _std_no(doc['text'][:400]),
                    pub_date=_date_from(title) or _date_from(doc['text'][:300]),
                    impl_date=_date_from(doc['text'][:300]),
                    doc_type=doc['doc_type'], source_name='nea'), doc))
    except Exception as e:
        ru.log.warning('extlib [nea] 采集异常: %s', e)
    return out[:limit]


# --------------------------------------------------------------------------
# 3) 国网 / 南网公开技术白皮书
# --------------------------------------------------------------------------
# 2026-12 实测：www.sgcc.com.cn 的 443 端口从本机连不上（TCP 超时），80 端口被
# 加速乐 WAF 拦成 412（JS 挑战，抓不到正文）；列表栏目页同样 412。只留首页探一次，
# 超时压到 8 秒，失败就当「站点风控，本轮跳过」，不拖慢整轮采集。
SGCC_URLS = (
    'https://www.sgcc.com.cn/',
)


def fetch_sgcc(limit: int = 20, keywords=None) -> list[dict]:
    """国网公开栏目：数字化、工控安全、电力监控系统安全方向的白皮书/技术报告。"""
    out: list[dict] = []
    try:
        for list_url in SGCC_URLS:
            if len(out) >= limit:
                break
            page = fetcher.fetch_text(list_url, timeout=8, retries=0)
            if not page:
                ru.log.info('extlib [sgcc] 列表页未取到: %s', list_url)
                continue
            picked = []
            for url, title in _anchors(page, list_url):
                if not _kw_hit(title, keywords) and not _std_no(title):
                    continue
                picked.append((url, title))
                if len(picked) >= max(1, limit):
                    break
            for url, title in picked:
                if len(out) >= limit:
                    break
                doc = fetcher.fetch_document(url, source_name='sgcc')
                if not doc['ok']:
                    continue
                out.append(_mark(_cand(
                    title=title, source_url=url, publisher='国家电网有限公司',
                    text=doc['text'], std_no=_std_no(title),
                    pub_date=_date_from(title) or _date_from(doc['text'][:300]),
                    impl_date=_date_from(doc['text'][:300]),
                    doc_type=doc['doc_type'], source_name='sgcc'), doc))
    except Exception as e:
        ru.log.warning('extlib [sgcc] 采集异常: %s', e)
    return out[:limit]


# --------------------------------------------------------------------------
# 4) GitHub 开源电力项目文档（经 ghproxy 镜像，仅 md/pdf，不登录不推送）
# --------------------------------------------------------------------------
GITHUB_API = 'https://api.github.com'
# 检索词只围绕电力/电网：泛化的 "cyber security" 会捞到钓鱼检测之类无关仓库，
# 采集库是给标准/规范用的，宁缺毋滥。
GITHUB_QUERIES = (
    'power grid',
    'smart grid',
    'SCADA power system',
)
# 仓库相关性：GitHub 的仓库搜索会按 readme 命中，'grid' 能匹配到
# react-flexbox-grid 这类前端布局库，所以还要再看仓库名/描述/主题。
_GH_STRONG = ('power', 'electric', 'electricity', 'energy', 'scada', 'substation',
              '电力', '能源', '电网', '工控')
_GH_GRID = ('smart grid', 'power grid', 'electric grid', 'grid security',
            'grid monitoring', 'microgrid')
# 这些是仓库模板文件，不是技术文档，抓进来只会污染标准库
_GH_SKIP_FILES = ('contributing.md', 'code_of_conduct.md', 'changelog.md',
                  'license.md', 'license', 'notice', 'security.md')


def _gh_headers() -> dict:
    """有 GITHUB_TOKEN / GH_TOKEN 就带上（限额 60/h → 5000/h），没有也能读公开仓库。"""
    h = {'Accept': 'application/vnd.github+json'}
    token = (os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN') or '').strip()
    if token:
        h['Authorization'] = f'Bearer {token}'
    return h


def _gh_api(path: str, params: dict | None = None):
    url = GITHUB_API + path
    if params:
        url += '?' + urllib.parse.urlencode(params)
    r = fetcher.fetch(url, headers=_gh_headers(), timeout=25, retries=1)
    if r.get('skipped'):
        ru.log.info('extlib [github] API 被拒（未登录或限流）: %s', path)
        return None
    if not r['ok']:
        ru.log.info('extlib [github] API 失败 %s: %s', path, r.get('error') or '-')
        return None
    try:
        return json.loads(r['text'])
    except (ValueError, TypeError):
        return None


def _repo_relevant(repo: dict) -> bool:
    """仓库名/描述/主题里要有电力/能源/工控语义，才当成采集目标。

    只靠查询词不够：GitHub 会按 readme 全文命中，'grid' 会把前端布局库、
    'cyber' 会把钓鱼检测项目一起捞进来。
    """
    # 2026-12-06 收紧：原先还把 topics 拼进来、并用 `\bics\b` 兜底，结果
    # `moumen-soliman/uitripled`（UI 组件库）、`roylee0704/react-flexbox-grid`
    # （前端布局库）都被当成「行业标准」收进来，编译出的知识页是「react-flexbox-grid
    # 使用指南」——标准库里躺着前端教程，检索和知识页都会被污染。
    # 现在只看仓库名 + 描述，且必须是能源/电力/工控语义；topics 太容易乱标，不参与判定。
    text = ' '.join([str(repo.get('name') or ''),
                     str(repo.get('description') or '')]).lower()
    if any(w in text for w in _GH_STRONG):
        return True
    if any(w in text for w in _GH_GRID):
        return True
    # ICS 只有落在「安全/工控」语境里才算：单独一个 ICS 太容易命中别的缩写
    return bool(re.search(r'\bics\b', text)) and any(
        w in text for w in ('security', 'scada', 'ot ', 'industrial', '工控', '安全'))


def _gh_file_rank(name: str) -> int:
    """根目录文件优先级：README > 白皮书/架构/安全类 > 其他。

    返回 9 表示不收（贡献指南、行为准则、许可证这些不是技术文档）。
    """
    n = str(name or '').lower()
    if n in _GH_SKIP_FILES or n.startswith(('contributing', 'code_of_conduct',
                                            'license', 'changelog')):
        return 9
    if n.startswith('readme'):
        return 0
    for w in ('whitepaper', 'white-paper', 'architecture', 'design', 'overview',
              'guide', 'handbook', 'security', 'spec'):
        if w in n:
            return 1
    return 2


def fetch_github(limit: int = 20, keywords=None) -> list[dict]:
    """搜公开仓库 → 挑相关仓库的根目录 .md/.pdf → 抓正文（README 兜底）。

    没有 token 时 GitHub 的 code search 不可用（401），所以走 repositories +
    contents 两条公开接口；每个仓库最多取 3 篇，避免把限额打光。
    """
    out: list[dict] = []
    try:
        repos = []
        seen_repo = set()
        for q in GITHUB_QUERIES:
            if len(repos) >= 15:
                break
            data = _gh_api('/search/repositories',
                           {'q': q, 'per_page': 8, 'sort': 'stars', 'order': 'desc'})
            for item in (data or {}).get('items') or []:
                full = item.get('full_name') or ''
                if not full or full in seen_repo or not _repo_relevant(item):
                    continue
                seen_repo.add(full)
                repos.append(item)
                if len(repos) >= 15:
                    break

        for repo in repos:
            if len(out) >= limit:
                break
            full = repo.get('full_name') or ''
            branch = repo.get('default_branch') or 'main'
            contents = _gh_api(f'/repos/{full}/contents/', {'ref': branch})
            files = [c for c in (contents or [])
                     if isinstance(c, dict) and c.get('type') == 'file'
                     and str(c.get('name') or '').lower().endswith(('.md', '.pdf'))]
            # README 优先，贡献指南/行为准则这类模板文件直接跳过
            files.sort(key=lambda c: _gh_file_rank(str(c.get('name') or '')))
            picked = 0
            for f in files:
                if len(out) >= limit or picked >= 5:
                    break
                name = str(f.get('name') or '')
                if _gh_file_rank(name) >= 9:
                    continue
                raw_url = f.get('download_url') or \
                    f'https://raw.githubusercontent.com/{full}/{branch}/{name}'
                doc = fetcher.fetch_document(raw_url, source_name='github')
                if not doc['ok']:
                    continue
                stem = re.sub(r'\.(md|markdown|pdf)$', '', name, flags=re.I)
                # 标题带上仓库名：README 这种通用文件名只看名字分不清是哪一篇
                title = f'{full} / {stem or name}'
                out.append(_mark(_cand(
                    title=title, source_url=raw_url,
                    publisher='GitHub / ' + full, text=doc['text'],
                    std_no='', pub_date=str(repo.get('updated_at') or '')[:10],
                    impl_date='', doc_type=doc['doc_type'], source_name='github'), doc))
                picked += 1
            if picked == 0 and len(out) < limit:
                # 仓库根目录没有可用 md/pdf 时，README 往往就是技术说明本身
                readme = _gh_api(f'/repos/{full}/readme', {'ref': branch})
                raw_url = (readme or {}).get('download_url') or ''
                if raw_url:
                    doc = fetcher.fetch_document(raw_url, source_name='github')
                    if doc['ok']:
                        out.append(_mark(_cand(
                            title=f'{full} README', source_url=raw_url,
                            publisher='GitHub / ' + full, text=doc['text'],
                            std_no='', pub_date=str(repo.get('updated_at') or '')[:10],
                            impl_date='', doc_type=doc['doc_type'],
                            source_name='github'), doc))
    except Exception as e:
        ru.log.warning('extlib [github] 采集异常: %s', e)
    return out[:limit]


# --------------------------------------------------------------------------
# 5) arXiv 开放获取论文（电力能源 / 电力 cyber security）
# --------------------------------------------------------------------------
ARXIV_API = 'https://export.arxiv.org/api/query'
ARXIV_QUERY = ('(cat:eess.SY OR cat:cs.CR OR cat:eess.SE) AND '
               '(all:"power system" OR all:"smart grid" OR all:"cyber security")')


def _xml_tag(entry: str, tag: str) -> str:
    """从 Atom 片段里取一个标签的文本（正则解析，不引 XML 依赖）。

    arXiv 的 Atom 里 summary/标题会带换行与多余空白，这里顺带压平。
    """
    m = re.search(rf'(?is)<{tag}[^>]*>(.*?)</{tag}>', entry)
    if not m:
        return ''
    val = re.sub(r'(?is)<[^>]+>', ' ', m.group(1))
    val = fetcher.html_to_text(val) if '<' in val else val
    return re.sub(r'\s+', ' ', val).strip()


def fetch_arxiv(limit: int = 20, keywords=None) -> list[dict]:
    """用 export.arxiv.org 的 Atom 接口取标题/摘要/链接；只入摘要，不下载 PDF。"""
    out: list[dict] = []
    try:
        # 2026-12-29：以前写死 "cyber security" 且只取 50 条，会混入非电力的
        # 网络安全论文且总量被截断。现在用知识库领域关键词构造查询并翻页。
        kws = [str(k).strip() for k in (keywords or []) if str(k).strip()]
        if kws:
            kw_clause = ' OR '.join('all:"%s"' % k.replace('"', ' ') for k in kws[:12])
            query = '(cat:eess.SY OR cat:eess.SE OR cat:eess.PS OR cat:cs.CR) AND (' + kw_clause + ')'
        else:
            query = ARXIV_QUERY
        per = max(1, min(int(limit), 50))
        start = 0
        for _page in range(20):
            if len(out) >= limit:
                break
            params = {
                'search_query': query,
                'start': start,
                'max_results': per,
                'sortBy': 'submittedDate',
                'sortOrder': 'descending',
            }
            url = ARXIV_API + '?' + urllib.parse.urlencode(params)
            r = fetcher.fetch(url, timeout=30, retries=1)
            if not r['ok']:
                ru.log.info('extlib [arxiv] 接口未取到: %s', r.get('error') or r.get('reason') or '-')
                break
            entries = re.findall(r'(?is)<entry>(.*?)</entry>', r['text'])
            if not entries:
                break
            for entry in entries:
                if len(out) >= limit:
                    break
                title = _xml_tag(entry, 'title')
                summary = _xml_tag(entry, 'summary')
                link = _xml_tag(entry, 'id')
                published = _xml_tag(entry, 'published')[:10]
                if link.startswith('http://'):
                    link = 'https://' + link[len('http://'):]
                if not title or not summary or not link.startswith('https://'):
                    continue
                out.append(_cand(
                    title=title, source_url=link, publisher='arXiv',
                    text=f'{title}\n\n摘要：{summary}',
                    std_no='', pub_date=published, impl_date='',
                    doc_type='txt', source_name='arxiv'))
            if len(entries) < per:
                break
            start += per
    except Exception as e:
        ru.log.warning('extlib [arxiv] 采集异常: %s', e)
    return out[:limit]


# --------------------------------------------------------------------------
# 5) 法律法规库（能源局法规栏目 + 生态环境部中央/国务院文件）
# --------------------------------------------------------------------------
# 2026-12 实测：flk.npc.gov.cn 已改 SPA（接口要签名）、gov.cn 政策库 403、
# 发改委 zcfb 只回 54 字节；能稳定抓到「法律/法规/政策文件」正文的是下面两个
# 政府站栏目，都是静态列表 + 静态正文页。
LAW_NEA_URL = 'https://www.nea.gov.cn/nyflfg/index.htm'
LAW_MEE_URL = 'https://www.mee.gov.cn/zcwj/bwj/'
# 法规类标题里常见这些词：命中的才收，避免把「会见/座谈」收进来
LAW_TITLE_NEED = ('法', '条例', '规定', '办法', '决定', '意见', '通知', '细则',
                  '规划', '政策', '公告')


def fetch_nea_law(limit: int = 20, keywords=None) -> list[dict]:
    """国家能源局「法律法规」栏目：能源法、电力法、部门规章与规范性文件。"""
    out = []
    try:
        out = _scrape_list(LAW_NEA_URL, publisher='国家能源局', source_name='nea_law',
                           limit=limit, keywords=keywords)
    except Exception as e:
        ru.log.warning('extlib [nea_law] 采集异常: %s', e)
    return out[:limit]


def fetch_mee_law(limit: int = 20, keywords=None) -> list[dict]:
    """生态环境部「部门文件」：部令、办法、名录、规定（部门规章口径）。"""
    out = []
    try:
        out = _scrape_list(LAW_MEE_URL, publisher='生态环境部',
                           source_name='mee_law', limit=limit, keywords=keywords)
    except Exception as e:
        ru.log.warning('extlib [mee_law] 采集异常: %s', e)
    return out[:limit]


# --------------------------------------------------------------------------
# 6) 技术规范库（国标查询接口 + 能源局规范 + 生态环境标准）
# --------------------------------------------------------------------------
SPEC_URLS = (
    'https://www.nea.gov.cn/',
    'https://www.mee.gov.cn/ywgz/fgbz/bz/bzfb/',
)
SPEC_TITLE_NEED = ('规范', '规程', '导则', '技术要求', '标准', '细则', '指南')


def fetch_openstd_spec(limit: int = 20, keywords=None) -> list[dict]:
    """国标接口按「规范/规程」查：与行业标准库共用接口，但只收规范类名称。"""
    kws = [k for k in (keywords or []) if k] or ['技术规范', '设计规范', '验收规范', '安全规程']
    out = []
    try:
        for c in fetch_openstd(limit=limit, keywords=kws):
            title = c.get('title') or ''
            if any(k in title for k in SPEC_TITLE_NEED):
                out.append(c)
    except Exception as e:
        ru.log.warning('extlib [openstd_spec] 采集异常: %s', e)
    return out[:limit]


def fetch_nea_spec(limit: int = 20, keywords=None) -> list[dict]:
    """能源局站内「规范/规程/导则」类文件（与行业标准库同源，按标题分流）。"""
    out = []
    try:
        for url in SPEC_URLS:
            if len(out) >= limit:
                break
            page = fetcher.fetch_text(url, timeout=20, retries=0)
            if not page:
                continue
            picked = []
            for link, title in _anchors(page, url):
                if not any(k in title for k in SPEC_TITLE_NEED):
                    continue
                if not _kw_hit(title, keywords):
                    continue
                picked.append((link, title))
                if len(picked) >= max(1, limit):
                    break
            for link, title in picked:
                if len(out) >= limit:
                    break
                doc = fetcher.fetch_document(link, source_name='nea_spec')
                if not doc['ok']:
                    continue
                out.append(_mark(_cand(
                    title=title, source_url=link, publisher='国家能源局',
                    text=doc['text'],
                    std_no=_std_no(title) or _std_no(doc['text'][:400]),
                    pub_date=_date_from(title) or _date_from(doc['text'][:300]),
                    impl_date=_date_from(doc['text'][:300]),
                    doc_type=doc['doc_type'], source_name='nea_spec'), doc))
    except Exception as e:
        ru.log.warning('extlib [nea_spec] 采集异常: %s', e)
    return out[:limit]


def fetch_mee_std(limit: int = 20, keywords=None) -> list[dict]:
    """生态环境标准「标准发布」栏目：技术规范、监测方法标准。"""
    out = []
    try:
        out = _scrape_list('https://www.mee.gov.cn/ywgz/fgbz/bz/bzfb/',
                           publisher='生态环境部', source_name='mee_std',
                           limit=limit, keywords=keywords)
    except Exception as e:
        ru.log.warning('extlib [mee_std] 采集异常: %s', e)
    return out[:limit]


# --------------------------------------------------------------------------
# 注册表（key 固定，前端/报告按它显示）
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# 用户自加站点（2026-12-13 用户要求「采集哪些东西我要能自己设定」）
# --------------------------------------------------------------------------
# 预置源只有 10 个，用户想采某个部委栏目/某站规范页时没有任何入口。这里给一个
# 通用抓取器：给一个列表页就顺着链接抓正文，给一篇具体文章就直接收那篇。
# 与预置源同一套契约：任何异常吞掉、抓不到正文就丢、绝不编造。
_SKIP_EXT = ('.jpg', '.jpeg', '.png', '.gif', '.svg', '.webp', '.zip', '.rar',
             '.7z', '.mp4', '.mp3', '.exe', '.ico', '.css', '.js')
_MIN_ARTICLE = 300          # 正文少于这个字数不算一篇文章


def _same_host(url: str, base: str) -> bool:
    try:
        return urllib.parse.urlsplit(url).netloc == urllib.parse.urlsplit(base).netloc
    except Exception:
        return False


def _link_ok(url: str, base: str) -> bool:
    """栏目页能不能跟这条链接走。

    只认同域会把法规栏目页漏掉一半：国家能源局的「法律法规」栏目里绝大多数条目
    其实链到 ndrc.gov.cn / zfxxgk.ndrc.gov.cn（发改委）——实测 24 个锚点同域 0 个。
    所以放宽到「同域，或 *.gov.cn 政府站」，仍然挡住广告/外链/第三方站点。
    """
    try:
        host = urllib.parse.urlsplit(url).netloc.lower().split(':')[0]
    except Exception:
        return False
    if not host:
        return False
    if host == urllib.parse.urlsplit(base).netloc.lower().split(':')[0]:
        return True
    return host == 'gov.cn' or host.endswith('.gov.cn')


def _cand_from_page(page_url: str, title_hint: str, text: str, name: str) -> dict:
    text = (text or '').strip()
    if len(''.join(text.split())) < _MIN_ARTICLE:
        return {}
    title = (title_hint or '').strip()
    if not title:
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), '')
        title = first[:80]
    if not title:
        return {}
    return _cand(title=title, source_url=page_url, publisher=name,
                 text=text[:200000], source_name=name or page_url)


def fetch_custom(limit: int, *, url: str, name: str = '', keywords=None) -> list[dict]:
    """通用站点采集：列表页顺链接抓正文；单篇文章直接收。

    参数由 collector 通过 functools.partial 绑定（url/name），
    所以这里保持 fetch 函数统一签名 fetch(limit, keywords=...)。
    """
    out: list[dict] = []
    try:
        html = fetcher.fetch_text(url, timeout=25)
        if not html:
            return []
        page_text = fetcher.html_to_text(html)
        # 注意 _anchors 返回的是 (url, title)，别把顺序搞反（2026-12-13 踩过）
        links = [(u, t) for u, t in _anchors(html, url)
                 if _link_ok(u, url)
                 and not u.lower().split('?')[0].endswith(_SKIP_EXT)]

        # 单篇文章：正文够长且页内没什么可用链接 → 收这一页
        if len(''.join(page_text.split())) >= _MIN_ARTICLE and len(links) <= 2:
            c = _cand_from_page(url, page_text.splitlines()[0] if page_text else '', page_text, name)
            if c:
                return [c]

        seen = set()
        tries = 0
        for link, title in links:
            if len(out) >= max(1, int(limit)):
                break
            if link in seen:
                continue
            seen.add(link)
            # 链接文字先做一道关键词筛，省掉无意义的正文抓取
            if keywords and not any(str(k) in (title or '') for k in keywords):
                continue
            tries += 1
            if tries > max(3, int(limit) * 3):     # 别在列表页上无限翻
                break
            doc = fetcher.fetch_document(link, timeout=20)
            if not doc.get('ok') or not doc.get('text'):
                continue
            c = _cand_from_page(link, title, doc.get('text'), name)
            if not c:
                continue
            c['doc_type'] = doc.get('doc_type') or 'html'
            out.append(_mark(c, doc))
        return out
    except Exception as e:                 # 用户随便填的地址，出错是常态，不能炸整轮
        ru.log.warning('extlib 自加站点抓取失败 %s: %s', str(url)[:120], e)
        return out


SOURCE_REGISTRY = {
    'openstd': {'name': '全国标准信息公共服务平台', 'category': 'std',
                'homepage': OPENSTD_HOME, 'fetch': fetch_openstd},
    'nea': {'name': '国家能源局', 'category': 'std',
            'homepage': 'https://www.nea.gov.cn/', 'fetch': fetch_nea},
    'sgcc': {'name': '国网/南网公开技术白皮书', 'category': 'std',
             'homepage': 'https://www.sgcc.com.cn/', 'fetch': fetch_sgcc},
    'github': {'name': 'GitHub 开源电力项目文档', 'category': 'std',
               'homepage': 'https://github.com/', 'fetch': fetch_github},
    'arxiv': {'name': 'arXiv / 开放获取论文', 'category': 'lit',
              'homepage': 'https://arxiv.org/', 'fetch': fetch_arxiv},
    'nea_law': {'name': '国家能源局 · 法律法规', 'category': 'law',
                'homepage': 'https://www.nea.gov.cn/nyflfg/index.htm', 'fetch': fetch_nea_law},
    'mee_law': {'name': '生态环境部 · 部门规章与办法', 'category': 'law',
                'homepage': 'https://www.mee.gov.cn/zcwj/bwj/', 'fetch': fetch_mee_law},
    'openstd_spec': {'name': '国家标准 · 规范/规程检索', 'category': 'spec',
                     'homepage': 'https://openstd.samr.gov.cn/bzgk/gb/', 'fetch': fetch_openstd_spec},
    'nea_spec': {'name': '国家能源局 · 规范/规程/导则', 'category': 'spec',
                 'homepage': 'https://www.nea.gov.cn/', 'fetch': fetch_nea_spec},
    'mee_std': {'name': '生态环境部 · 标准发布', 'category': 'spec',
                'homepage': 'https://www.mee.gov.cn/ywgz/fgbz/bz/bzfb/', 'fetch': fetch_mee_std},
}
