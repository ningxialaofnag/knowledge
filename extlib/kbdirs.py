#!/usr/bin/env python3
"""extlib.kbdirs — 把外部采集内容同步到知识库目录，按分类建目录（2026-12-29 用户要求）。

用户原话：
> 你进来以后，肯定也要在我们知识库的目录里建相应的目录，便于知识库分类。

落盘位置（知识库文档库根 = config.WORKDOCS_DIR，飞牛上是
`/vol1/知识中枢资料/原件库/我的文档`）::

    我的文档/外部采集/
        行业标准/<来源显示名>/<原归档文件名>
        学术文献/<来源显示名>/...
        法律法规/<来源显示名>/...
        技术规范/<来源显示名>/...
        _来源台账.json?  ← 每个分类目录里一份 _来源台账.json（不被入库扫描）
        行业标准/_来源台账.json  ← 记录每份文件的标题、来源 URL、发布机构、采集时间

- 文件优先硬链接到知识库目录（同一份磁盘数据，不占双份空间），失败退回复制；
- 分类目录一进来就建好，用户在知识库的文件目录里直接看到；
- 主入库（bulk_ingest）会扫描 我的文档，所以这些内容也会进主知识库并参与检索；
- 原归档 `外部采集/files/<库>/<源>/` 保持不动，来源出处记录在 `_来源台账.json`。
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import rag_utils as ru
import extlib.config as cfg

CAT_DIRS = {
    'std': '行业标准',
    'lit': '学术文献',
    'law': '法律法规',
    'spec': '技术规范',
}
LEDGER_NAME = '_来源台账.json'

_RE_BAD = re.compile(r'[\x00-\x1f\\/:*?"<>|]+')


def _safe(name: str, fallback: str = 'x', max_len: int = 60) -> str:
    s = _RE_BAD.sub('-', str(name or '')).strip().strip('.')
    s = re.sub(r'\s+', ' ', s)
    return (s[:max_len].strip() or fallback)


def _workdocs() -> str:
    try:
        import config as root_config
        return str(getattr(root_config, 'WORKDOCS_DIR', '') or '')
    except Exception:
        return ''


def base_dir() -> str:
    wd = _workdocs()
    return os.path.join(wd, '外部采集') if wd else ''


def cat_dir(cat: str) -> str:
    base = base_dir()
    if not base:
        return ''
    return os.path.join(base, CAT_DIRS.get(cat, _safe(cat, '其他')))


def ensure_dirs() -> list[str]:
    """在知识库文档库里建好 外部采集/<四个分类> 目录。"""
    base = base_dir()
    if not base or not os.path.isdir(_workdocs()):
        return []
    made = []
    for cat in cfg.CATEGORIES:
        d = cat_dir(cat)
        try:
            os.makedirs(d, exist_ok=True)
            made.append(d)
        except OSError as e:
            ru.log.warning('extlib 建知识库分类目录失败 %s: %s', d, e)
    return made


def _source_label(source_key: str, source_name: str = '') -> str:
    # 预置源用注册表里的中文显示名；只有自定义站点/未知源才用传入的名字。
    # （collector 传来的 source_name 对预置源是 key 本身，不能拿它当目录名。）
    name = ''
    try:
        import extlib.sources as sources
        info = (sources.SOURCE_REGISTRY or {}).get(source_key) or {}
        name = str(info.get('name') or '')
        # 注册表名形如「国家能源局 · 法律法规」，目录名取前半段更清爽
        if ' · ' in name:
            name = name.split(' · ', 1)[0]
    except Exception:
        name = ''
    if not name:
        name = str(source_name or '').strip()
    if not name:
        name = str(source_key or '来源').split(':', 1)[-1]
    return _safe(name, '来源', 40)


def _ledger_path(cat: str) -> str:
    d = cat_dir(cat)
    return os.path.join(d, LEDGER_NAME) if d else ''


def _update_ledger(cat: str, rel: str, meta: dict) -> None:
    p = _ledger_path(cat)
    if not p:
        return
    data = ru.read_json(p, {}) or {}
    if not isinstance(data, dict):
        data = {}
    old = data.get(rel) if isinstance(data.get(rel), dict) else {}
    merged = dict(old)
    for k, v in meta.items():
        # 重复同步时不能用空值覆盖已记下的发布机构/标题等出处信息
        if v in ('', None) and old.get(k) not in ('', None):
            continue
        merged[k] = v
    data[rel] = merged
    try:
        ru.write_json(p, data)
    except Exception as e:
        ru.log.warning('extlib 写来源台账失败 %s: %s', p, e)


def mirror_file(cat: str, source_key: str, src_path: str, *,
                title: str = '', source_url: str = '', publisher: str = '',
                source_name: str = '', archived_at: str = '') -> dict:
    """把一份归档原件同步进 我的文档/外部采集/<分类>/<来源>/。"""
    if cat not in CAT_DIRS:
        return {'ok': False, 'error': '未知分类'}
    src = str(src_path or '')
    if not src or not os.path.isfile(src):
        return {'ok': False, 'error': '归档文件不存在'}
    wd = _workdocs()
    if not wd or not os.path.isdir(wd):
        return {'ok': False, 'error': '文档库目录不可用'}
    sdir = os.path.join(cat_dir(cat), _source_label(source_key, source_name))
    try:
        os.makedirs(sdir, exist_ok=True)
    except OSError as e:
        return {'ok': False, 'error': '建目录失败: %s' % e}
    # 保留扩展名（批量入库按扩展名挑文件；截断不能把 .pdf 截掉）
    stem, ext = os.path.splitext(os.path.basename(src))
    ext = ext[:12]
    name = _safe(stem, 'document', 100) + ext
    dst = os.path.join(sdir, name)
    created = False
    try:
        if os.path.exists(dst):
            if os.path.getsize(dst) == os.path.getsize(src):
                pass
            else:
                shutil.copy2(src, dst)
                created = True
        else:
            try:
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst)
            created = True
    except OSError as e:
        return {'ok': False, 'error': '同步失败: %s' % e}
    rel = os.path.join(CAT_DIRS.get(cat, cat), os.path.basename(sdir), name).replace(os.sep, '/')
    _update_ledger(cat, rel, {
        'title': str(title or os.path.basename(src)),
        'source_url': str(source_url or ''),
        'publisher': str(publisher or ''),
        'source_key': str(source_key or ''),
        'source_name': _source_label(source_key, source_name),
        'archived_file': src,
        'archived_at': str(archived_at or ''),
        'mirrored_at': datetime.now().isoformat(timespec='seconds'),
        'category': cat,
        'category_dir': CAT_DIRS.get(cat, cat),
    })
    return {'ok': True, 'path': dst, 'created': created}


def _ledger(cat: str) -> dict:
    p = _ledger_path(cat)
    d = ru.read_json(p, {}) if p else {}
    return d if isinstance(d, dict) else {}


def write_text_entry(cat: str, source_key: str, *, title: str, text: str,
                     source_url: str = '', publisher: str = '',
                     source_name: str = '', doc_id: str = '',
                     pub_date: str = '') -> dict:
    """没有归档原件的条目（国标元数据 / arXiv 摘要）也写一份正文进知识库目录。

    文件名 `<标题>__<sha8>.txt`，正文开头带来源 URL、发布机构、发布日期和采集时间，
    保留出处。已存在同内容文件不重复写。
    """
    if cat not in CAT_DIRS:
        return {'ok': False, 'error': '未知分类'}
    wd = _workdocs()
    if not wd or not os.path.isdir(wd):
        return {'ok': False, 'error': '文档库目录不可用'}
    title = str(title or '').strip() or '未命名'
    body = str(text or '').strip()
    if not body:
        return {'ok': False, 'error': '正文为空'}
    sdir = os.path.join(cat_dir(cat), _source_label(source_key, source_name))
    try:
        os.makedirs(sdir, exist_ok=True)
    except OSError as e:
        return {'ok': False, 'error': '建目录失败: %s' % e}
    sha8 = hashlib.sha256(body.encode('utf-8', 'replace')).hexdigest()[:8]
    name = _safe(title, 'document', 80) + '__' + sha8 + '.txt'
    dst = os.path.join(sdir, name)
    created = False
    if not os.path.exists(dst):
        now = datetime.now().isoformat(timespec='seconds')
        head = ['# ' + title]
        if source_url:
            head.append('来源：' + str(source_url))
        if publisher:
            head.append('发布机构：' + str(publisher))
        if pub_date:
            head.append('发布日期：' + str(pub_date))
        if doc_id:
            head.append('条目 ID：' + str(doc_id))
        head.append('采集时间：' + now)
        content = '\n'.join(head) + '\n\n' + body + '\n'
        tmp = dst + '.kb-tmp-%d' % os.getpid()
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(content)
            os.replace(tmp, dst)
            created = True
        except OSError as e:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return {'ok': False, 'error': '写入失败: %s' % e}
    rel = os.path.join(CAT_DIRS.get(cat, cat), os.path.basename(sdir), name).replace(os.sep, '/')
    _update_ledger(cat, rel, {
        'title': title,
        'source_url': str(source_url or ''),
        'publisher': str(publisher or ''),
        'pub_date': str(pub_date or ''),
        'source_key': str(source_key or ''),
        'source_name': _source_label(source_key, source_name),
        'doc_id': str(doc_id or ''),
        'archived_file': '',
        'mirrored_at': datetime.now().isoformat(timespec='seconds'),
        'category': cat,
        'category_dir': CAT_DIRS.get(cat, cat),
    })
    return {'ok': True, 'path': dst, 'created': created}


def mirror_existing() -> dict:
    """把归档台账里已有的文件补同步进知识库目录（部署后一次性/幂等可重跑）。"""
    import extlib.archive as archive
    made = ensure_dirs()
    out = {'ok': True, 'dirs': len(made), 'mirrored': 0, 'created': 0,
           'skipped': 0, 'failed': 0, 'skipped_irrelevant': 0}
    for cat in cfg.CATEGORIES:
        cdir = archive.cat_dir(cat)
        if not os.path.isdir(cdir):
            continue
        try:
            names = [n for n in os.listdir(cdir)
                     if os.path.isdir(os.path.join(cdir, n))]
        except OSError:
            continue
        for source in names:
            man = archive._load_manifest(cat, source)
            items = man.get('items') if isinstance(man, dict) else None
            if not isinstance(items, dict):
                continue
            node = cfg.cat_settings(cat)
            kws = node.get('keywords') or cfg.DEFAULT_KEYWORDS.get(cat) or []
            must = node.get('must_include') or []
            for url, ent in items.items():
                if not isinstance(ent, dict):
                    continue
                src = str(ent.get('file') or '')
                if not src or not os.path.isfile(src):
                    continue
                title = str(ent.get('title') or '')
                # 补同步也守相关性：默认关键词看标题（arXiv/GitHub 允许看正文）；
                # 用户明确配了必须包含/排除条件时按完整规则判。
                try:
                    if must or node.get('exclude'):
                        text = archive.text_of(ent)[:5000]
                        rej = cfg.relevance_reject(
                            {'title': title, 'text': text, 'source_name': source}, node)
                    elif kws:
                        hay = title
                        if source in ('arxiv', 'github'):
                            hay = title + '\n' + archive.text_of(ent)[:5000]
                        hay_l = hay.lower()
                        rej = '' if any(str(k).lower() in hay_l for k in kws) else '标题未命中领域词'
                    else:
                        rej = ''
                except Exception:
                    rej = ''
                if rej:
                    out['skipped_irrelevant'] = out.get('skipped_irrelevant', 0) + 1
                    continue
                rec = mirror_file(cat, source, src,
                                  title=title,
                                  source_url=url,
                                  archived_at=ent.get('fetched_at') or '')
                if rec.get('ok'):
                    out['mirrored'] += 1
                    out['created' if rec.get('created') else 'skipped'] += 1
                else:
                    out['failed'] += 1
    # 补同步：没有归档原件的条目（国标元数据 / arXiv 摘要）从库里的正文生成 txt。
    # 按来源 URL 对照台账去重，已有归档文件的不再重复生成。
    try:
        import extlib.store as store
    except Exception:
        store = None
    if store is not None:
        for cat in cfg.CATEGORIES:
            led = _ledger(cat)
            have_urls = {str(v.get('source_url') or '') for v in led.values()
                         if isinstance(v, dict) and v.get('source_url')}
            try:
                docs = store.list_docs(cat=cat, limit=10000)
            except Exception:
                docs = []
            for d in docs:
                url = str(d.get('source_url') or '')
                if url and url in have_urls:
                    continue
                try:
                    detail = store.doc_detail(str(d.get('id') or ''), cat=cat) or {}
                except Exception:
                    detail = {}
                chunks = detail.get('original') or []
                chunks = sorted(chunks, key=lambda x: int(x.get('chunk_idx') or 0))
                text = '\n\n'.join(str(c.get('text') or '') for c in chunks if c.get('text'))
                if not text.strip():
                    text = str(d.get('title') or '')
                rec = write_text_entry(
                    cat, str(d.get('source_name') or ''),
                    title=str(d.get('title') or ''),
                    text=text, source_url=url,
                    publisher=str(d.get('publisher') or ''),
                    source_name=str(d.get('source_name') or ''),
                    doc_id=str(d.get('id') or ''),
                    pub_date=str(d.get('pub_date') or ''))
                if rec.get('ok'):
                    out['mirrored'] += 1
                    out['created' if rec.get('created') else 'skipped'] += 1
                    if url:
                        have_urls.add(url)
                else:
                    out['failed'] += 1
    return out
