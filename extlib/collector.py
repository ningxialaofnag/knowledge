#!/usr/bin/env python3
"""extlib.collector — 外部采集调度（手动 / 定时）。

一次采集的完整过程：
1. 按分类取源；被关掉的库直接跳过（不浪费网络和模型时间）；
2. 每个源抓候选，失败按 1s/2s/4s 指数退避重试；空结果也算「这轮没拿到」，
   记 errors 后继续下一个源，绝不让一个源把整轮采集带崩；
3. 逐篇做增量判断（source_url + content_hash 已入库 → skipped），再入库；
   抓这一层就先去重：同 URL 还在复查期内直接读 data/extlib/files 的归档原件，
   不发请求；到期发条件请求，304 只刷时间戳（见 extlib.archive / fetcher）；
4. 每次运行追加到 <EXT_DIR>/runs.json（只留最近 200 条），同时写
   <EXT_DIR>/logs/collect_YYYYMMDD.log，事后能查清「今天为什么没抓到东西」。

定时策略放在 state.json（页面可改），crontab 只需每 10 分钟调一次
`--if-due`：到没到点由 is_due() 自己判断，改页面立刻生效，不用动 crontab。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
import functools
from datetime import datetime, time as dt_time, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import rag_utils as ru
import extlib.config as cfg
import extlib.store as store
import extlib.sources as sources
import extlib.zh as zh
import extlib.archive as archive

# 指数退避：第 1 次失败等 1s，第 2 次 2s，第 3 次 4s（之后都按 4s）
BACKOFF = (1, 2, 4)
RUNS_KEEP = 200


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------
def _sleep(seconds: float) -> None:
    """退避等待。测试里 monkeypatch 成 no-op，跑一遍测试不用真等 7 秒。"""
    try:
        time.sleep(max(0.0, float(seconds)))
    except Exception:
        pass


def _backoff(attempt: int) -> float:
    return BACKOFF[attempt] if attempt < len(BACKOFF) else BACKOFF[-1]


def _parse_dt(value):
    """解析 last_run.started（ISO 字符串），解析不了返回 None。"""
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def _log_path(when: datetime | None = None) -> str:
    d = cfg.log_dir()
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, 'collect_%s.log' % (when or datetime.now()).strftime('%Y%m%d'))


def _write_log(path: str, lines: list[str]) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'a', encoding='utf-8') as f:
            for ln in lines:
                f.write(ln + '\n')
    except OSError as e:
        ru.log.warning('extlib 写采集日志失败 %s: %s', path, e)


# --------------------------------------------------------------------------
# 定时判断
# --------------------------------------------------------------------------
def is_due(now: datetime | None = None) -> tuple[bool, str]:
    """现在该不该跑定时采集。

    判定口径（2026-12-06 起支持 每天/每周/每月/每 N 小时）：
    - 定时开关关着 → 未启用；
    - 还没到最近一次应跑的时刻 → 未到点；
    - 最近一次应跑的时刻之后已经跑过 → 本轮已跑过；
    - 其余 → 到点。
    """
    now = now or datetime.now()
    sch = dict(cfg.schedule())
    if not sch.get('enabled', True):
        return (False, '未启用定时采集')
    slot = cfg.schedule_slot(now)
    if slot is None:
        return (False, '定时口径未识别')
    if slot > now:
        return (False, '未到点')
    last_dt = cfg._last_started()
    if last_dt is not None and last_dt >= slot:
        return (False, '本轮已跑过')
    return (True, '到点')


def run_if_due(trigger: str = 'schedule', *, categories=None,
               limit_per_source: int | None = None, retries: int = 3) -> dict:
    """到点才跑 run()；没到点立刻返回 skipped（cron 每 10 分钟调它）。"""
    due, reason = is_due()
    if not due:
        return {'ok': True, 'skipped': True, 'reason': reason,
                'run_id': '', 'trigger': trigger}
    rec = run(trigger=trigger, categories=categories,
              limit_per_source=limit_per_source, retries=retries)
    rec['skipped'] = False
    return rec


# --------------------------------------------------------------------------
# 抓取与入库
# --------------------------------------------------------------------------
def _fetch_with_retry(key: str, info: dict, limit: int, retries: int,
                      log_lines: list[str], keywords=None) -> tuple[list[dict], int, list[str]]:
    """抓一个源：空结果/异常都重试，退避 1s/2s/4s。

    返回 (候选列表, 失败标志, 错误列表)。失败标志只算一次，避免重试三次就把
    failed 记成 3（统计要反映「这个源这轮没拿到」，不是「调了几次」）。
    """
    errors: list[str] = []
    fn = info.get('fetch')
    if not callable(fn):
        errors.append(f'{key}: 源未实现 fetch')
        return [], 1, errors

    attempts = max(1, int(retries))
    last = ''
    for i in range(attempts):
        try:
            try:
                cands = fn(limit, keywords=keywords) or []
            except TypeError:            # 老源只认一个位置参数
                cands = fn(limit) or []
            if cands:
                return list(cands), 0, errors
            last = '未返回候选（站点拦截或页面结构变化）'
        except Exception as e:                      # 单个源失败绝不能中断整轮
            last = f'{type(e).__name__}: {e}'
            ru.log.warning('extlib 源 %s 第 %d 次抓取异常: %s', key, i + 1, e)
        log_lines.append('%s  源 %s 第 %d/%d 次抓取未成功: %s'
                         % (datetime.now().isoformat(timespec='seconds'),
                            key, i + 1, attempts, last))
        if i + 1 < attempts:
            _sleep(_backoff(i))
    errors.append(f'{key}: {last or "抓取失败"}')
    return [], 1, errors


def _normalize_candidate(cand: dict) -> dict:
    """候选字段兜底：缺的给空串，避免 store 里出现 None 参与 SQL 拼接。"""
    c = cand or {}
    return {
        'title': str(c.get('title') or '').strip(),
        'source_url': str(c.get('source_url') or '').strip(),
        'publisher': str(c.get('publisher') or '').strip(),
        'text': str(c.get('text') or '').strip(),
        'std_no': str(c.get('std_no') or '').strip(),
        'pub_date': str(c.get('pub_date') or '').strip(),
        'impl_date': str(c.get('impl_date') or '').strip(),
        'doc_type': str(c.get('doc_type') or 'html').strip(),
        'source_name': str(c.get('source_name') or '').strip(),
    }


def _attach_zh(cat: str, doc_id: str, item: dict) -> None:
    """外文条目入库后补一份中文译述（作为额外切片写回同一 doc_id）。

    为什么放在入库成功之后、而且整套逻辑自己吞异常：翻译要调一次模型（10-30 秒），
    失败原因千奇百怪（超时/限流/返回空）。入库已经成功，不能因为「附加的中文
    译述没写出来」把这篇判成失败——原文已经可用，译述只是可检索性的增强。
    失败只记 meta.zh_error，页面会显示「未译述 + 原因」并给补译按钮。
    """
    if not doc_id:
        return
    text = str(item.get('text') or '')
    if not zh.is_foreign(text):
        return
    try:
        result = zh.translate_doc(item.get('title') or '', text)
    except Exception as e:                  # 理论上 translate_doc 不抛，兜底而已
        ru.log.warning('extlib 中文译述异常 %s: %s', doc_id, e)
        try:
            store.patch_meta(cat, doc_id, {'zh_error': '%s: %s' % (type(e).__name__, e)})
        except Exception:
            pass
        return
    if not result.get('ok'):
        ru.log.warning('extlib 中文译述失败 %s: %s', doc_id, result.get('error'))
        try:
            store.patch_meta(cat, doc_id, {'lang': 'en',
                                           'zh_error': result.get('error') or '译述失败'})
        except Exception as e:
            ru.log.warning('extlib 记录 zh_error 失败 %s: %s', doc_id, e)
        return

    patch = zh.apply_to_meta(result)
    # 先把 lang 打到原块上：列表页的 EN 徽章读的是原文块的 meta，
    # 这一步必须在追加译文块之前（译文块的 meta 带 kind，不参与徽章判定）。
    try:
        store.patch_meta(cat, doc_id, {'lang': 'en', 'zh_at': patch.get('zh_at') or ''})
    except Exception as e:
        ru.log.warning('extlib 写 lang 失败 %s: %s', doc_id, e)
    patch['kind'] = 'zh'
    try:
        out = store.add_chunks(cat, doc_id, zh.to_chunk_texts(result), meta_patch=patch)
    except Exception as e:
        # 走到这里说明写库层出了意外；绝不能让异常冒到 _ingest_one 去触发
        # 「重新入库」——那会把这轮已经成功的入库判成 skipped/failed。
        ru.log.warning('extlib 追加中文切片异常 %s: %s', doc_id, e)
        return
    if not out.get('ok'):
        ru.log.warning('extlib 追加中文切片失败 %s: %s', doc_id, out.get('error'))


def _mark_fulltext(cat: str, doc_id: str, item: dict) -> None:
    """外文条目入库后登记全文翻译队列（不在此处下载/翻译，避免拖慢采集）。

    真正下载 PDF、分段翻译由 extlib.fulltext 的后台队列消费；token 控制
    （每篇字数上限、跳过参考文献、每次最多处理 AUTO_LIMIT 篇）都在那里。
    """
    if not doc_id:
        return
    text = str(item.get('text') or '')
    if not zh.is_foreign(text):
        return
    try:
        import extlib.fulltext as fulltext
        fulltext.mark_pending(cat, doc_id)
    except Exception as e:                  # noqa: BLE001
        ru.log.warning('extlib 全文翻译登记异常 %s: %s', doc_id, e)


def _ingest_one(cat: str, item: dict, retries: int) -> tuple[str, str, str]:
    """入库一篇，返回 (结果, 错误说明, doc_id)。结果 ∈ ingested/skipped/failed。"""
    attempts = max(1, int(retries))
    last = ''
    for i in range(attempts):
        try:
            res = store.ingest_doc(cat, **item)
            if res.get('duplicate'):
                return 'skipped', '', res.get('id') or ''
            if res.get('ok'):
                # 中文译述是「入库成功后」的增强步骤：内部已捕获全部异常，
                # 不会改变本次入库的结论，也不会触发重试（重试只会再写一次重复译述）。
                _attach_zh(cat, res.get('id') or '', item)
                _mark_fulltext(cat, res.get('id') or '', item)
                return 'ingested', '', res.get('id') or ''
            last = res.get('error') or '入库返回失败'
            # 空正文等确定性失败没必要重试
            if '正文为空' in last or '切块' in last:
                return 'failed', last, ''
        except Exception as e:
            last = f'{type(e).__name__}: {e}'
            ru.log.warning('extlib 入库异常 %s: %s', item.get('source_url', '')[:100], e)
        if i + 1 < attempts:
            _sleep(_backoff(i))
    return 'failed', last or '入库失败', ''


def _organize_archive(cat: str, key: str, item: dict) -> None:
    """S-617：外部采集成品入库后，把归档原件也写出整理副本；失败不影响采集。

    2026-12-29 用户要求：同时同步进知识库目录 `我的文档/外部采集/<分类>/<来源>/`，
    便于知识库分类（见 extlib.kbdirs）。两件事各自 try，一个失败不拖累另一个。
    """
    ent = {}
    try:
        ent = archive.lookup(cat, key, item.get('source_url') or '')
    except Exception:
        ent = {}
    path = str(ent.get('file') or '')
    try:
        import extlib.kbdirs as kbdirs
        if path and os.path.isfile(path):
            kbdirs.mirror_file(
                cat, key, path,
                title=ent.get('title') or item.get('title') or '',
                source_url=item.get('source_url') or '',
                publisher=item.get('publisher') or '',
                source_name=item.get('source_name') or '',
                archived_at=ent.get('fetched_at') or '')
        else:
            # 没有归档原件（国标元数据 / arXiv 摘要）：写一份带来源出处的正文 txt
            kbdirs.write_text_entry(
                cat, key,
                title=item.get('title') or '',
                text=item.get('text') or '',
                source_url=item.get('source_url') or '',
                publisher=item.get('publisher') or '',
                source_name=item.get('source_name') or '',
                pub_date=item.get('pub_date') or '')
    except Exception as e:  # noqa: BLE001
        ru.log.warning('extlib 同步知识库目录失败 %s: %s',
                       item.get('source_url', '')[:100], e)
    try:
        import config as root_config
        root = getattr(root_config, 'KNOWLEDGE_ROOT', '') or ''
        if not root:
            return
        import organizer
        if not path or not os.path.isfile(path):
            return
        rec = organizer.organize_file(
            path, root=root, source_hint='extlib:' + cat,
            text=item.get('text') or '',
            year_hint=item.get('pub_date') or item.get('impl_date') or '')
        if rec.get('state') == 'pending':
            ru.log.info('extlib 整理副本进待确认 %s: %s',
                        os.path.basename(path), rec.get('reason') or '')
    except Exception as e:  # noqa: BLE001
        ru.log.warning('extlib 整理副本失败 %s: %s', item.get('source_url', '')[:100], e)


# --------------------------------------------------------------------------
# 一轮采集
# --------------------------------------------------------------------------
def run(*, trigger: str = 'manual', categories: list[str] | None = None,
        limit_per_source: int | None = None, retries: int = 3) -> dict:
    """跑一轮采集，返回契约结构（外加 duration_ms 等便于排查的字段）。

    limit_per_source 为 None → 用各库设置里的「每源每次」；设置为 0 = 不限
    （有新的、相关的都采，2026-12-29 用户要求）。显式传数字时作为上限封顶。
    """
    cats = [c for c in (categories or list(cfg.CATEGORIES)) if c in cfg.CATEGORIES]
    started_dt = datetime.now()
    run_id = started_dt.strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:6]
    try:
        import extlib.kbdirs as kbdirs
        # 2.0.87 的旧布局（我的文档/外部采集/<类>/<来源>/<文件>）在首次采集前迁到
        # 顶层分类目录并同步索引；没有旧目录时立即返回。解析/采集中忙，单列 try。
        if os.path.isdir(os.path.join(kbdirs.base_dir(), '外部采集')):
            mig = kbdirs.migrate_legacy_layout(sync_index=True)
            if mig.get('moved') or mig.get('deduped') or mig.get('failed'):
                ru.log.info(
                    'extlib 旧分类目录迁移：移动 %s、去重 %s、失败 %s、索引 %s',
                    mig.get('moved'), mig.get('deduped'), mig.get('failed'),
                    mig.get('index'))
        kbdirs.ensure_dirs()
    except Exception as e:                 # 目录没建好不能挡采集
        ru.log.warning('extlib 建知识库分类目录失败: %s', e)
    log_lines = [
        '%s  run=%s trigger=%s categories=%s limit=%s retries=%s'
        % (started_dt.isoformat(timespec='seconds'), run_id, trigger,
           ','.join(cats), limit_per_source, retries)
    ]

    # 关掉的库不采集（页面上「停止采集」要真的停）
    disabled = []
    for cat in cats:
        if not cfg.is_enabled(cat):
            disabled.append(cat)
            log_lines.append('%s  分类 %s 已关闭，跳过' % (
                datetime.now().isoformat(timespec='seconds'), cat))

    registry = sources.SOURCE_REGISTRY or {}
    # 每个库独立口径：采哪些源、每个源几条、是不是「只在手动时才采」
    cat_cfg = {c: cfg.cat_settings(c) for c in cats}
    if str(trigger) in ('schedule', 'cron', 'auto', 'automatic'):
        for cat in list(cat_cfg):
            if cat_cfg[cat].get('mode') == 'manual':
                disabled.append(cat)
                log_lines.append('%s  分类 %s 设为「只手动采集」，定时跳过' % (
                    datetime.now().isoformat(timespec='seconds'), cat))
    allowed = set()
    for cat, node in cat_cfg.items():
        picked = [k for k in (node.get('sources') or [])
                  if (registry.get(k) or {}).get('category') == cat]
        avail = [k for k, v in registry.items() if v.get('category') == cat]
        if not picked:
            # 设置里选的源在当前注册表里一个都不存在（库刚换源/状态是旧版/测试桩源）：
            # 退回「这个库现有的全部源」，不能让库静默变成 0 个源。
            picked = avail
            log_lines.append('%s  分类 %s 配置的源都不可用，改用全部 %d 个源'
                             % (datetime.now().isoformat(timespec='seconds'),
                                cat, len(avail)))
        allowed.update((cat, k) for k in picked)
    active = [(k, v) for k, v in registry.items()
              if v.get('category') in cats and v.get('category') not in disabled
              and (v.get('category'), k) in allowed]

    # 用户自加站点：不走「预置源勾选」那套（勾选表里没有它们），
    # 只受库开关与「只手动采集」约束——用户既然填了这个网址，就是要采它。
    for cat, node in cat_cfg.items():
        if cat in disabled:
            continue
        for i, cs in enumerate(node.get('custom_sources') or []):
            url = str((cs or {}).get('url') or '').strip()
            if not url:
                continue
            cname = str((cs or {}).get('name') or url)[:40]
            active.append(('custom:%s:%d' % (cat, i), {
                'name': cname,
                'category': cat,
                'homepage': url,
                'custom': True,
                'fetch': functools.partial(sources.fetch_custom, url=url,
                                           name=cname),
            }))
            log_lines.append('%s  分类 %s 加采用户自加站点 %s'
                             % (datetime.now().isoformat(timespec='seconds'),
                                cat, url))

    source_results = []
    for key, info in active:
        cat = info.get('category')
        node = cat_cfg.get(cat) or {}
        per_cfg = int(node.get('max_per_source') or 0)
        if limit_per_source is None:
            limit = per_cfg if per_cfg > 0 else 0
        else:
            explicit = max(1, int(limit_per_source))
            limit = min(explicit, per_cfg) if per_cfg > 0 else explicit
        # 0 表示「全部新增、不设小上限」。给采集源一个足够大的安全上限
        # （防站点异常导致无限翻页），实际由站点分页用尽自然结束。
        fetch_limit = limit if limit > 0 else 1000
        kw = node.get('keywords') or cfg.DEFAULT_KEYWORDS.get(cat) or []
        # 抓这一层就带去重上下文：同 URL 在复查期内直接读归档原件，不联网
        try:
            with archive.scope(cat, key, int(node.get('recheck_days') or 0)):
                cands, failed_flag, errors = _fetch_with_retry(
                    key, info, fetch_limit, retries, log_lines, keywords=kw)
        except Exception as e:                 # 兜底：调度层自己也不能崩
            cands, failed_flag = [], 1
            errors = [f'{key}: 调度异常 {type(e).__name__}: {e}']

        fetched = len(cands)
        ingested = skipped = filtered = 0
        failed = failed_flag
        # 增量账：cached=读归档没下载，updated=内容变了写了新版
        cached = sum(1 for c in cands if c.get('cached'))
        rechecked = sum(1 for c in cands if c.get('rechecked'))
        updated = sum(1 for c in cands if c.get('archive_action') == 'updated')
        for cand in cands:
            item = _normalize_candidate(cand)
            if not item['title'] or not item['text']:
                failed += 1
                errors.append(f'{key}: 候选缺少标题或正文，丢弃')
                continue
            # 用户设的相关性条件（必须包含 / 排除 / 最少字数 / 只看近期），
            # 命中就丢弃并记原因，页面上能看见「为什么不采这条」。
            # 用户没单独填「必须包含」时，把「采什么（关键词）」也当作相关性条件：
            # 不相关的采进来没有用（2026-12-29 用户明确要求）。关键词为空才不限。
            # 站点栏目页的正文/页脚常带「国家能源局」等导航链接，全文匹配会误放行
            # 环保/医疗等不相关文件，所以中文站点看标题；arXiv/GitHub 英文内容
            # 标题可能不含词，允许看摘要/正文。
            rel_node = dict(node)
            reject = ''
            if not (rel_node.get('must_include') or []) and kw:
                hay = item['title']
                if str(item.get('source_name') or '') in ('arxiv', 'github'):
                    hay = hay + '\n' + item['text'][:5000]
                hay_l = hay.lower()
                if not any(str(k).lower() in hay_l for k in kw):
                    reject = '标题未命中知识库领域词（%s）' % '/'.join(str(k) for k in kw[:4])
            else:
                reject = cfg.relevance_reject(item, rel_node)
            if reject:
                filtered += 1
                log_lines.append('%s  source=%s 按相关性丢弃: %s（%s）'
                                 % (datetime.now().isoformat(timespec='seconds'),
                                    key, reject, item['title'][:60]))
                continue
            try:
                if store.is_ingested(cat, item['source_url'], item['text']):
                    skipped += 1
                    # 库里已经有这篇：顺手把标题回填给归档台账（文件名可读化）
                    archive.bind_doc(cat, key, item['source_url'], '', item['title'])
                    try:
                        _organize_archive(cat, key, item)
                    except Exception:
                        pass
                    continue
            except Exception as e:
                # 增量判断失败不能挡入库，按「没入库过」继续（store 内部还会再去重）
                ru.log.warning('extlib 增量判断失败，继续入库: %s', e)
            state, err, doc_id = _ingest_one(cat, item, retries)
            if state == 'ingested':
                ingested += 1
                # 归档台账记下 doc_id：文件列表里能从原件跳到库内条目
                archive.bind_doc(cat, key, item['source_url'], doc_id, item['title'])
                _organize_archive(cat, key, item)
            elif state == 'skipped':
                skipped += 1
                archive.bind_doc(cat, key, item['source_url'], doc_id, item['title'])
                _organize_archive(cat, key, item)
            else:
                failed += 1
                errors.append(f'{key}: {err}')

        source_results.append({
            'key': key,
            'name': info.get('name') or key,
            'category': cat,
            'fetched': fetched,
            'ingested': ingested,
            'skipped': skipped,
            'filtered': filtered,
            'failed': failed,
            'cached': cached,
            'rechecked': rechecked,
            'updated': updated,
            'errors': errors,
        })
        log_lines.append(
            '%s  source=%s (%s) fetched=%d ingested=%d skipped=%d filtered=%d'
            ' cached=%d rechecked=%d updated=%d failed=%d%s'
            % (datetime.now().isoformat(timespec='seconds'), key, cat,
               fetched, ingested, skipped, filtered, cached, rechecked, updated, failed,
               ('  errors=' + ' | '.join(errors[:5])) if errors else ''))

    ended_dt = datetime.now()
    totals = {
        'sources': len(source_results),
        'fetched': sum(s['fetched'] for s in source_results),
        'ingested': sum(s['ingested'] for s in source_results),
        'skipped': sum(s['skipped'] for s in source_results),
        'filtered': sum(s.get('filtered', 0) for s in source_results),
        'failed': sum(s['failed'] for s in source_results),
        'cached': sum(s.get('cached', 0) for s in source_results),
        'rechecked': sum(s.get('rechecked', 0) for s in source_results),
        'updated': sum(s.get('updated', 0) for s in source_results),
        'errors': sum(len(s['errors']) for s in source_results),
    }
    # 顺手清掉台账里已无引用的孤儿原件（换源/改条件后残留），
    # 并给「两个源抓到同一篇」补上可读文件名（不下载任何东西）。
    try:
        archive.prune()
        archive.retitle()
    except Exception as e:
        ru.log.warning('extlib 整理归档失败: %s', e)
    record = {
        'run_id': run_id,
        'started': started_dt.isoformat(timespec='seconds'),
        'ended': ended_dt.isoformat(timespec='seconds'),
        'duration_ms': int((ended_dt - started_dt).total_seconds() * 1000),
        'trigger': trigger,
        'categories': cats,
        'disabled_categories': disabled,
        'limit_per_source': limit_per_source,
        'retries': retries,
        'sources': source_results,
        'totals': totals,
    }

    log_lines.append('%s  totals=%s' % (
        ended_dt.isoformat(timespec='seconds'),
        json.dumps(totals, ensure_ascii=False)))
    _write_log(_log_path(started_dt), log_lines)
    _append_run(record)
    _mark_last_run(record)
    return record


# --------------------------------------------------------------------------
# 落盘
# --------------------------------------------------------------------------
def _append_run(record: dict) -> None:
    """runs.json 只留最近 200 次；写盘加锁 + 原子替换。"""
    path = cfg.runs_path()
    lock = os.path.join(cfg.EXT_DIR, '.extlib.runs.lock')
    try:
        with ru.FileLock(lock, timeout=60):
            hist = ru.read_json(path, default=[]) or []
            if not isinstance(hist, list):
                hist = []
            hist.append(record)
            if len(hist) > RUNS_KEEP:
                hist = hist[-RUNS_KEEP:]
            ru.write_json(path, hist)
    except Exception as e:
        ru.log.warning('extlib 写 runs.json 失败: %s', e)


def _mark_last_run(record: dict) -> None:
    """把 last_run 写回 state（is_due 靠它判断「本轮已跑过」）。"""
    try:
        st = cfg.load_state()
        st['last_run'] = {
            'run_id': record.get('run_id', ''),
            'started': record.get('started', ''),
            'trigger': record.get('trigger', ''),
            'ok': int((record.get('totals') or {}).get('failed') or 0) == 0,
        }
        cfg.save_state(st)
    except Exception as e:
        ru.log.warning('extlib 写 last_run 失败: %s', e)


# --------------------------------------------------------------------------
# 命令行
# --------------------------------------------------------------------------
def _print_summary(rec: dict) -> None:
    print(json.dumps({
        'run_id': rec.get('run_id'),
        'trigger': rec.get('trigger'),
        'skipped': rec.get('skipped'),
        'reason': rec.get('reason'),
        'totals': rec.get('totals'),
        'sources': [{k: s[k] for k in ('key', 'name', 'category', 'fetched',
                                       'ingested', 'skipped', 'failed')}
                    for s in rec.get('sources') or []],
        'errors': [e for s in rec.get('sources') or [] for e in (s.get('errors') or [])][:10],
    }, ensure_ascii=False, indent=1))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description='外部采集库（行业标准 / 学术文献 / 法律法规 / 技术规范）')
    ap.add_argument('--once', action='store_true', help='跑一轮就退出（cron/手动都用它）')
    ap.add_argument('--if-due', dest='if_due', action='store_true',
                    help='按 state.schedule 判断到点没有，到点才跑（cron 每 10 分钟调）')
    ap.add_argument('--trigger', default='manual',
                    choices=['manual', 'cron', 'schedule'], help='运行来源标记')
    ap.add_argument('--limit', type=int, default=None,
                    help='每个源最多取多少篇；缺省跟各库设置（0=不限，有新的都采）')
    ap.add_argument('--categories', default='',
                    help='std,lit,law,spec；缺省四个库都采（库自己的「只手动采集」仍生效）')
    ap.add_argument('--retries', type=int, default=3, help='失败重试次数')
    args = ap.parse_args(argv)

    cats = [c.strip() for c in (args.categories or '').split(',') if c.strip()] or None
    if args.if_due:
        rec = run_if_due(trigger=args.trigger if args.trigger != 'manual' else 'schedule',
                         categories=cats, limit_per_source=args.limit,
                         retries=args.retries)
        if rec.get('skipped'):
            print(json.dumps({'ok': True, 'skipped': True, 'reason': rec.get('reason')},
                             ensure_ascii=False))
            return 0
    else:
        rec = run(trigger=args.trigger, categories=cats,
                  limit_per_source=args.limit, retries=args.retries)
    _print_summary(rec)
    return 0


if __name__ == '__main__':
    sys.exit(main())
