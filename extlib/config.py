#!/usr/bin/env python3
"""extlib.config — 外部采集库的分类定义、采集设置、定时策略与目录。

设计要点：
- 采集库与私有库隔离：数据写在 LanceDB 的另一套表（ext_std / ext_lit /
  ext_law / ext_spec），不碰 documents 表；状态、日志、runs.json 都落在
  <DATA_DIR>/extlib 下。
- 开关状态是一个小 JSON，写盘走「临时文件 + os.replace」原子替换，
  并发读永远读不到半个文件（复用 rag_utils.write_json 的同一套做法，
  与仓库其他模块保持一致，不另造一套落盘逻辑）。
- 这里只存定时参数，真正的执行交给 crontab 里的独立进程
  （见 extlib/collect_cron.sh），不占 DSH 主进程。

2026-12-06 晚（用户反馈「设置太简单，就一个时间，其他啥也没有」）把设置做全：
    ＊四个库：行业标准 / 学术文献 / 法律法规 / 技术规范；
    ＊每个库独立可配：开不开、采哪些源、采什么关键词、每个源每次最多几条、
      是「定时自动采」还是「只在我说了才采」；
    ＊定时支持 每天 / 每周 / 每月 / 每 N 小时 四种频率；
    ＊旧版 state.json（只有 enabled + 单一 weekday/hour/minute）自动迁移，
      老键读得到、老页面不改也不会崩。
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, time as dt_time, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import config as _root          # 仓库根配置，只读复用，不修改
import rag_utils as ru

# 库的 key 固定：前端、router、store 表名都用它做标识，不允许改名。
# sources 是「这个库默认采哪些源」，与 extlib.sources.SOURCE_REGISTRY 的 key 对应；
# 这里是默认值，用户可以在页面上勾掉/加回来。
CATEGORIES = {
    'std': {
        'name': '行业标准库', 'table': 'ext_std', 'icon': '标',
        'short': '国标 / 行标',
        'desc': '国家标准、行业标准、企业技术白皮书：标准号 + 正文/元数据，采集后自动切块入库。',
        'sources': ('openstd', 'nea', 'sgcc', 'github'),
    },
    'lit': {
        'name': '学术文献库', 'table': 'ext_lit', 'icon': '学',
        'short': '论文 / 研究报告',
        'desc': '论文与开放获取研究报告：保留出处与作者，英文条目入库时附中文摘要。',
        'sources': ('arxiv',),
    },
    'law': {
        'name': '法律法规库', 'table': 'ext_law', 'icon': '法',
        'short': '法律 / 法规 / 政策',
        'desc': '国家法律、行政法规、部门规章与政策文件：按文号/发文机关归档，回答「依据哪一条」时用。',
        'sources': ('nea_law', 'mee_law'),
    },
    'spec': {
        'name': '技术规范库', 'table': 'ext_spec', 'icon': '规',
        'short': '技术规范 / 导则',
        'desc': '技术规范、设计规程、验收导则、行业标准中的规范类文件：条目带标准号与实施日期。',
        'sources': ('openstd_spec', 'nea_spec', 'mee_std'),
    },
}

# 每个库的默认采集口径。keywords 为空 = 不按关键词过滤（源头已经按栏目筛过）。
DEFAULT_CAT_SETTINGS = {
    'enabled': True,
    'mode': 'auto',                 # auto=跟定时任务跑；manual=只在页面点「立即采集」
    'sources': None,                # None → 用 CATEGORIES[cat]['sources']
    'keywords': [],
    # 单个源每次最多入库几条；0 = 不限（有新的、相关的都采，2026-12-29 用户要求）。
    'max_per_source': 0,
    # 用户自加站点（2026-12-13 用户要求「采集哪些东西我要能自己设定」）：
    # [{'name': '国家发改委价格司', 'url': 'https://...'}]，可以是列表页也可以是单篇文章
    'custom_sources': [],
    # 相关性条件（用户要求「相关性怎么设置」）：命中任一 must_include 才算相关；
    # 命中任一 exclude 直接丢弃；min_chars 卡正文长度；max_age_days 只看最近 N 天。
    'must_include': [],
    'exclude': [],
    'min_chars': 0,
    'max_age_days': 0,
    # 已采过的条目多久回头看一次（天）。期内直接读 data/extlib/files 里的归档，
    # 不联网、不重复下载；到期发条件请求，304 只刷时间戳（见 extlib/archive.py）。
    'recheck_days': 7,
}

# 每个库的默认关键词（用户反馈「采集什么知识也没地方输入」→ 这里是可改的默认值）
# 2.0.86 及以前的默认关键词（含文体词）——只用于旧状态迁移识别，
# 用户自己改过的关键词（不等于旧默认）不会被覆盖。
OLD_DEFAULT_KEYWORDS = {
    'std': ['电力', '能源', '电网', '储能', '新能源', '网络安全', '工控', '标准'],
    'lit': ['power grid', 'smart grid', 'energy storage', 'SCADA'],
    'law': ['电力', '能源', '安全生产', '数据安全', '网络安全', '办法', '条例', '规定', '意见', '决定'],
    'spec': ['电力', '能源', '技术规范', '设计规程', '验收', '安全防护'],
}

DEFAULT_KEYWORDS = {
    # 2026-12-29：关键词只放「知识库领域词」，不再放「办法/条例/规定/标准」这类
    # 文体词——它们会让任何一份法规、任何一份环保/医疗标准都算「相关」。
    'std': ['电力', '能源', '电网', '储能', '新能源', '网络安全', '工控', '数字化',
            'power system', 'power grid', 'smart grid', 'electricity',
            'energy storage', 'SCADA', 'substation', 'microgrid', 'ics-security'],
    'lit': ['power system', 'smart grid', 'energy storage', 'SCADA', 'microgrid',
            'electric vehicle', 'distribution network'],
    'law': ['电力', '能源', '电网', '储能', '新能源', '可再生能源', '安全生产',
            '数据安全', '网络安全', '信息化', '数字化', '煤炭', '石油', '天然气'],
    'spec': ['电力', '能源', '电网', '储能', '新能源', '火电', '水电', '风电',
             '光伏', '核电', '煤炭', '安全防护', '工控', '数字化'],
}

# 定时：支持 每天 / 每周 / 每月 / 每 N 小时。
# weekday 用 Python 口径（Monday=0，6=周日）；monthday 1-28（避开月末缺日）。
# 2026-12-29 用户要求：默认 24 小时采集一次，用户可在设置里改。
DEFAULT_SCHEDULE = {
    'enabled': True, 'freq': 'interval', 'weekday': 6, 'monthday': 1,
    'hour': 1, 'minute': 0, 'interval_hours': 24,
}
FREQS = ('daily', 'weekly', 'monthly', 'interval')

# 状态/日志/runs.json 的根目录。测试会直接改这个模块级变量指向临时目录，
# 所以下面的函数一律在调用时读它，不要在 import 时把路径算死。
def _initial_ext_dir() -> str:
    # S-616：知识根模式下原样归档统一放 <根>/外部采集；旧部署保持 data/extlib。
    env_dir = (os.environ.get('RAG_EXT_DIR') or '').strip()
    if env_dir:
        return os.path.abspath(os.path.expanduser(env_dir))
    root = getattr(_root, 'KNOWLEDGE_ROOT', '') or ''
    if root:
        return os.path.join(root, '外部采集')
    return os.path.join(_root.DATA_DIR, 'extlib')


EXT_DIR = _initial_ext_dir()


# --------------------------------------------------------------------------
# 路径
# --------------------------------------------------------------------------
def ext_dir() -> str:
    return EXT_DIR


def state_path() -> str:
    return os.path.join(EXT_DIR, 'state.json')


def runs_path() -> str:
    return os.path.join(EXT_DIR, 'runs.json')


def log_dir() -> str:
    return os.path.join(EXT_DIR, 'logs')


# --------------------------------------------------------------------------
# 状态读写
# --------------------------------------------------------------------------
def default_state() -> dict:
    """缺省状态：四个库都开、自动采集、每 24 小时一次、每源不限条数。"""
    st = {}
    for cat, meta in CATEGORIES.items():
        node = dict(DEFAULT_CAT_SETTINGS)
        node['sources'] = list(meta['sources'])
        node['keywords'] = list(DEFAULT_KEYWORDS.get(cat) or [])
        st[cat] = node
    st['schedule'] = dict(DEFAULT_SCHEDULE)
    st['last_run'] = None
    st['settings_rev'] = 2
    return st


def _int_in(v, lo, hi, default):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return n if lo <= n <= hi else default


def _strs(v, limit=40):
    """字符串列表归一：去空、去重、限长、限个数（页面上手输的东西不可信）。"""
    if isinstance(v, str):
        v = [x for x in v.replace('，', ',').replace('、', ',').split(',')]
    if not isinstance(v, (list, tuple, set)):
        return []
    out, seen = [], set()
    for x in v:
        s = str(x or '').strip()
        if not s or len(s) > 60 or s in seen:
            continue
        seen.add(s)
        out.append(s)
        if len(out) >= limit:
            break
    return out


MAX_CUSTOM_SOURCES = 10

# 伪协议（javascript:/mailto:/data:）没有 ://，单靠 startswith 挡不住，
# 这里用「首段像协议名、后面紧跟冒号但不在 :// 上」来识别；故意不含点，
# 免得把 example.com:8080/x 这种正常地址误杀。
_RE_FAKE_SCHEME = __import__('re').compile(r'^[a-z][a-z0-9+\-]*:(?!//)')


def _re_ish_scheme(low: str) -> bool:
    return bool(_RE_FAKE_SCHEME.match(low or ''))


def norm_custom_sources(v, limit=MAX_CUSTOM_SOURCES):
    """用户自加站点归一：只收 http(s) 地址，name 可空（空则用域名）。

    页面是手输的，脏值必须在这里拦住：不是字符串的丢掉、不是 http(s) 的丢掉、
    超过 limit 条的截断。同一 url 只留第一条（大小写不敏感）。
    """
    if isinstance(v, dict):
        v = [v]
    if not isinstance(v, (list, tuple)):
        return []
    out, seen = [], set()
    for x in v:
        if isinstance(x, str):
            url, name = x.strip(), ''
        elif isinstance(x, dict):
            url = str(x.get('url') or x.get('href') or '').strip()
            name = str(x.get('name') or '').strip()
        else:
            continue
        if not url:
            continue
        low = url.lower()
        # 伪协议（javascript:、mailto:、data:）连 :// 都没有，也要挡住
        if _re_ish_scheme(low) and not low.startswith(('https://', 'http://')):
            continue
        # 带别的协议（ftp://、javascript:、file://）的直接丢，不要硬拼成 https
        if '://' in low and not low.startswith(('https://', 'http://')):
            continue
        if not (low.startswith('https://') or low.startswith('http://')):
            url = 'https://' + url.lstrip('/')
            low = url.lower()
        if not low.startswith(('https://', 'http://')) or len(url) > 300:
            continue
        if low in seen:
            continue
        seen.add(low)
        if not name:
            name = url.split('//', 1)[-1].split('/', 1)[0][:30]
        out.append({'name': name[:30], 'url': url})
        if len(out) >= limit:
            break
    return out


def _merge_cat(cat: str, raw) -> dict:
    """单个库的设置归一：缺字段补默认、脏值丢弃、旧版只有 enabled 也能读。"""
    node = dict(DEFAULT_CAT_SETTINGS)
    node['sources'] = list(CATEGORIES[cat]['sources'])
    node['keywords'] = list(DEFAULT_KEYWORDS.get(cat) or [])
    # 列表字段必须换新对象：dict() 是浅拷贝，共用 DEFAULT_CAT_SETTINGS 里的 list
    # 会让一个库改条件把缺省值也改掉（后面所有库跟着脏）。
    node['custom_sources'] = list(node.get('custom_sources') or [])
    node['must_include'] = list(node.get('must_include') or [])
    node['exclude'] = list(node.get('exclude') or [])
    if not isinstance(raw, dict):
        return node
    if 'enabled' in raw:
        node['enabled'] = bool(raw['enabled'])
    mode = str(raw.get('mode') or '').strip().lower()
    if mode in ('auto', 'manual'):
        node['mode'] = mode
    if isinstance(raw.get('sources'), (list, tuple)):
        node['sources'] = _strs(raw.get('sources'), limit=20)
    if isinstance(raw.get('keywords'), (list, tuple, str)):
        node['keywords'] = _strs(raw.get('keywords'), limit=40)
    node['max_per_source'] = _int_in(raw.get('max_per_source'), 0, 100000,
                                     node['max_per_source'])
    # 自加站点与相关性条件（老状态里没有这些键 → 用默认值，不报错）
    if 'custom_sources' in raw:
        node['custom_sources'] = norm_custom_sources(raw.get('custom_sources'))
    for k in ('must_include', 'exclude'):
        if isinstance(raw.get(k), (list, tuple, str)):
            node[k] = _strs(raw.get(k), limit=20)
    node['min_chars'] = _int_in(raw.get('min_chars'), 0, 20000, node['min_chars'])
    node['max_age_days'] = _int_in(raw.get('max_age_days'), 0, 3650,
                                   node['max_age_days'])
    node['recheck_days'] = _int_in(raw.get('recheck_days'), 0, 365, 7)
    return node


def _merge_state(raw) -> dict:
    """把磁盘上的状态并进缺省结构：缺字段补默认，脏值丢弃。

    这样即使 state.json 被外部手工改坏，前端与 router 也不会因为
    少一个键就 KeyError（宁可回到默认，也不能让采集库把检索带崩）。
    旧版（v1：每个库只有 enabled，定时只有 weekday/hour/minute）在这里
    自动迁移：frequency 缺省时按 weekly 处理，与旧行为一致。
    """
    st = default_state()
    if not isinstance(raw, dict):
        return st
    try:
        old_rev = int(raw.get('settings_rev') or 1)
    except (TypeError, ValueError):
        old_rev = 1
    for cat in CATEGORIES:
        st[cat] = _merge_cat(cat, raw.get(cat))
        # v1 → v2：旧默认「每源每次 20 条」迁移为 0=不限（用户明确要求有新的都采）。
        if old_rev < 2 and st[cat].get('max_per_source') == 20:
            st[cat]['max_per_source'] = 0
        # v1 → v2：旧默认关键词（含办法/条例/规定/技术规范等文体词）迁移到
        # 只是知识库领域词的新默认；用户自己改过的关键词保持原样。
        if old_rev < 2 and list(st[cat].get('keywords') or []) == list(OLD_DEFAULT_KEYWORDS.get(cat) or []):
            st[cat]['keywords'] = list(DEFAULT_KEYWORDS.get(cat) or [])
    sch = raw.get('schedule')
    if isinstance(sch, dict):
        m = dict(DEFAULT_SCHEDULE)
        m['enabled'] = bool(sch.get('enabled', DEFAULT_SCHEDULE['enabled']))
        f = str(sch.get('freq') or '').strip().lower()
        if f in FREQS:
            m['freq'] = f
        m['weekday'] = _int_in(sch.get('weekday'), 0, 6, m['weekday'])
        m['monthday'] = _int_in(sch.get('monthday'), 1, 28, m['monthday'])
        m['hour'] = _int_in(sch.get('hour'), 0, 23, m['hour'])
        m['minute'] = _int_in(sch.get('minute'), 0, 59, m['minute'])
        m['interval_hours'] = _int_in(sch.get('interval_hours'), 1, 168, m['interval_hours'])
        # v1 → v2：旧默认「每周日 01:00」迁移为「每 24 小时」；用户明确改过的
        # 其他定时保持不变。v2 保存后 settings_rev=2，不再重复迁移。
        legacy_default = (m['freq'] == 'weekly' and m['weekday'] == 6
                          and m['hour'] == 1 and m['minute'] == 0)
        if old_rev < 2 and legacy_default:
            m['freq'] = 'interval'
            m['interval_hours'] = 24
        st['schedule'] = m
    st['last_run'] = raw.get('last_run')
    st['settings_rev'] = 2
    return st


def load_state() -> dict:
    """读状态；文件不存在/损坏都回落到缺省值（不抛异常）。"""
    return _merge_state(ru.read_json(state_path(), default=None))


def save_state(state: dict) -> None:
    """原子写状态：rag_utils.write_json 内部是 tmp + fsync + os.replace。"""
    ru.write_json(state_path(), _merge_state(state))


# --------------------------------------------------------------------------
# 库设置
# --------------------------------------------------------------------------
def is_enabled(cat: str) -> bool:
    """库开关。未知分类一律视为关闭，避免拼错名字时意外放开检索。"""
    if cat not in CATEGORIES:
        return False
    return bool(load_state()[cat]['enabled'])


def set_enabled(cat: str, enabled: bool) -> dict:
    """开/关某个库，返回改完后的完整状态。"""
    if cat not in CATEGORIES:
        raise ValueError(f'未知分类: {cat}，可选 {list(CATEGORIES)}')
    st = load_state()
    st[cat]['enabled'] = bool(enabled)
    save_state(st)
    return st


def cat_settings(cat: str, state: dict | None = None) -> dict:
    """某个库的采集口径（已并过默认值）。"""
    if cat not in CATEGORIES:
        raise ValueError(f'未知分类: {cat}')
    st = state if isinstance(state, dict) else load_state()
    return dict(_merge_cat(cat, st.get(cat)))


def _parse_date(value: str):
    """候选里的发布日期可能是 2026-12-13 / 2026年12月13日 / 2026.12.13。"""
    s = str(value or '').strip()
    if not s:
        return None
    import re as _re
    m = _re.search(r'(20\d{2})\s*[-年/.]\s*(\d{1,2})\s*[-月/.]\s*(\d{1,2})', s)
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def relevance_reject(item: dict, node: dict, now: datetime | None = None) -> str:
    """按用户设的「相关性条件」判断一条候选，返回答丢弃的原因；空串=通过。

    语义（页面「相关性条件」四个输入框一一对应）：
      must_include  标题+正文命中其中任意一个词 → 相关；词表为空 → 不限制
      exclude       命中任意一个词 → 丢弃（用来挡新闻/招聘/宣讲这类噪声）
      min_chars     正文（去空白后）少于这个字数 → 丢弃
      max_age_days  发布日期早于 N 天前 → 丢弃；没有日期的不判（宁可采进来也不误杀）

    全部条件集中在 config 里做，采集器与页面预览用同一套口径，不会两处不一致。
    """
    node = node or {}
    title = str(item.get('title') or '')
    text = str(item.get('text') or '')
    blob = (title + '\n' + text).lower()

    excl = node.get('exclude') or []
    if excl:
        for w in excl:
            if w and str(w).lower() in blob:
                return '命中排除词「%s」' % w

    must = node.get('must_include') or []
    if must:
        hit = [w for w in must if w and str(w).lower() in blob]
        if not hit:
            return '未命中必须包含词（%s）' % '/'.join(must[:4])

    min_chars = int(node.get('min_chars') or 0)
    if min_chars:
        body = ''.join(text.split())
        if len(body) < min_chars:
            return '正文只 %d 字，少于下限 %d' % (len(body), min_chars)

    max_age = int(node.get('max_age_days') or 0)
    if max_age:
        d = _parse_date(item.get('pub_date') or item.get('impl_date') or '')
        if d is not None:
            now = now or datetime.now()
            if (now - d).days > max_age:
                return '发布日期 %s 早于 %d 天' % (d.strftime('%Y-%m-%d'), max_age)
    return ''


def categories(enabled_only: bool = False, mode: str = '') -> list[str]:
    """按条件取库 key：只取启用的 / 只取某个采集模式的。"""
    st = load_state()
    out = []
    for cat in CATEGORIES:
        node = _merge_cat(cat, st.get(cat))
        if enabled_only and not node['enabled']:
            continue
        if mode and node['mode'] != mode:
            continue
        out.append(cat)
    return out


def save_settings(payload: dict) -> dict:
    """页面「保存设置」：一次提交全部库 + 定时。

    只接受认识的字段，类型/范围由 _merge_state 兜底；未知字段直接忽略，
    不会因为前端多传一个字段就 400。
    """
    cur = load_state()
    if not isinstance(payload, dict):
        raise ValueError('设置格式不对')
    for cat in CATEGORIES:
        node = payload.get(cat)
        if isinstance(node, dict):
            cur[cat] = _merge_cat(cat, {**cur.get(cat, {}), **node})
    sch = payload.get('schedule')
    if isinstance(sch, dict):
        cur['schedule'] = _merge_state({'schedule': {**cur.get('schedule', {}), **sch}})['schedule']
    save_state(cur)
    return load_state()


# --------------------------------------------------------------------------
# 定时
# --------------------------------------------------------------------------
def schedule() -> dict:
    return load_state()['schedule']


def set_schedule(*, enabled=None, weekday=None, hour=None, minute=None,
                 freq=None, monthday=None, interval_hours=None) -> dict:
    """改定时策略（页面用），只改传入的字段，其余保持不变。

    旧页面的 weekday/hour/minute 调用方式继续有效（freq 不变，默认 weekly）。
    """
    st = load_state()
    sch = st['schedule']
    if enabled is not None:
        sch['enabled'] = bool(enabled)
    if freq is not None and str(freq).lower() in FREQS:
        sch['freq'] = str(freq).lower()
    if weekday is not None:
        sch['weekday'] = _int_in(weekday, 0, 6, sch['weekday'])
    if monthday is not None:
        sch['monthday'] = _int_in(monthday, 1, 28, sch['monthday'])
    if hour is not None:
        sch['hour'] = _int_in(hour, 0, 23, sch['hour'])
    if minute is not None:
        sch['minute'] = _int_in(minute, 0, 59, sch['minute'])
    if interval_hours is not None:
        sch['interval_hours'] = _int_in(interval_hours, 1, 168, sch['interval_hours'])
    save_state(st)
    return st


def _last_started(state: dict | None = None) -> datetime | None:
    st = state if isinstance(state, dict) else load_state()
    last = st.get('last_run') or {}
    try:
        return datetime.fromisoformat(str(last.get('started') or ''))
    except (TypeError, ValueError):
        return None


def _shift_month(d: datetime, delta: int) -> datetime:
    """按月平移，日取 1-28，不会因为 31 号跨月炸掉。"""
    m = d.month - 1 + delta
    y = d.year + m // 12
    m = m % 12 + 1
    return d.replace(year=y, month=m, day=min(d.day, 28))


def schedule_slot(now: datetime | None = None) -> datetime | None:
    """本周期应当执行的时刻（可以晚于 now，表示「还没到点」）。

    - daily   ：今天 hour:minute
    - weekly  ：本周 weekday 的 hour:minute（含今天）
    - monthly ：本月 monthday 的 hour:minute
    - interval：last_run + N 小时；没跑过 → now（第一次马上到点）
    """
    now = now or datetime.now()
    sch = dict(schedule())
    if not sch.get('enabled', True):
        return None
    freq = sch.get('freq', 'weekly')
    hh, mm = int(sch.get('hour', 1)), int(sch.get('minute', 0))
    if freq == 'daily':
        return datetime.combine(now.date(), dt_time(hh, mm))
    if freq == 'weekly':
        days_ahead = (int(sch.get('weekday', 6)) - now.weekday()) % 7
        return datetime.combine((now + timedelta(days=days_ahead)).date(), dt_time(hh, mm))
    if freq == 'monthly':
        day = min(int(sch.get('monthday', 1)), 28)
        return datetime.combine(now.date().replace(day=day), dt_time(hh, mm))
    if freq == 'interval':
        last = _last_started()
        if last is None:
            return now
        return last + timedelta(hours=int(sch.get('interval_hours', 24)))
    return None


def next_run(now: datetime | None = None) -> datetime | None:
    """下次预计执行时刻（页面展示用）。"""
    now = now or datetime.now()
    sch = dict(schedule())
    if not sch.get('enabled', True):
        return None
    slot = schedule_slot(now)
    if slot is None:
        return None
    if slot > now:
        return slot
    freq = sch.get('freq', 'weekly')
    if freq == 'daily':
        return slot + timedelta(days=1)
    if freq == 'weekly':
        return slot + timedelta(days=7)
    if freq == 'monthly':
        return _shift_month(slot, 1)
    if freq == 'interval':
        return slot + timedelta(hours=int(sch.get('interval_hours', 24)))
    return None
