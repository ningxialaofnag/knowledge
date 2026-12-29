#!/usr/bin/env python3
"""外部采集库前端页面与 API（独立模块，供 app.py 调用一次 ``register(app)``）。

契约：docs/WRITING_V2_CONTRACT.md 第 6 节
    GET  /extlib                         审核页面
    GET  /api/extlib/stats               {'ok':True,'stats':store.stats(),'state':cfg.load_state()}
    GET  /api/extlib/docs?cat=&status=&limit=
    POST /api/extlib/toggle              {'cat','enabled'}
    GET  /api/extlib/schedule            采集时间/开关
    POST /api/extlib/schedule            {'enabled','weekday','hour','minute'}
    POST /api/extlib/run                 后台线程采集，立即返回
    POST /api/extlib/delete              {'id'}
    POST /api/extlib/approve             {'id'}  pending -> current

设计约束：
- extlib 包可能尚未写完或导入失败。所有 extlib 调用都包在 try/except 里，
  统一返回 HTTP 200 + ``{'ok': False, 'error': '...'}``，不把 Flask 打成 500。
- 采集放 daemon 线程，请求立即返回；页面通过 /api/extlib/run_status 轮询进度，
  通过 /api/extlib/runs 读取 runs.json 展示采集记录。
- 本文件不改 app.py、不改 extlib/、不改原有模板；只新增路由与 templates/extlib.html。

额外提供的两个只读辅助接口（契约未禁止，页面需要）：
    GET /api/extlib/run_status   当前/上一次采集的运行状态
    GET /api/extlib/runs         最近采集记录（读 <EXT_DIR>/runs.json）

2026-12-06 新增（外部条目的「LLM 更新」与「中英对照」）：
    GET  /api/extlib/kpage_state  知识页编译状态 + 已编译/待编译/失败汇总
    POST /api/extlib/kpage        {doc_id,cat?} 单条；{all:true,limit,force,categories?} 批量
    POST /api/extlib/kpage_delete {doc_id}  删知识页 json（允许重编）
    GET  /api/extlib/doc          ?id= 条目详情（元信息 + 原文切片 + 中文译述）
    POST /api/extlib/translate    {doc_id} 现译一条并写回（同步 10-30 秒）
"""
from __future__ import annotations

import importlib
import json
import logging
import os
import threading
from datetime import datetime

from flask import Blueprint, jsonify, render_template, request

logger = logging.getLogger('extlib.web')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FALLBACK_CATEGORIES = {'std': '行业标准库', 'lit': '学术文献库'}
DEFAULT_SCHEDULE = {'enabled': True, 'freq': 'interval', 'weekday': 6,
                    'monthday': 1, 'hour': 1, 'minute': 0, 'interval_hours': 24}

bp = Blueprint('extlib_web', __name__, template_folder='templates')

# ── 采集运行状态（仅本进程内；定时采集由独立进程跑，不走这里）────────────
_run_lock = threading.Lock()
_run_state = {
    'running': False,
    'started_at': None,
    'finished_at': None,
    'run_id': None,
    'error': None,
    'result': None,
}


# ── 小工具 ────────────────────────────────────────────────────────────
def _import(name):
    """每次请求时再导入，避免 extlib 尚未写完时模块加载阶段就失败。"""
    return importlib.import_module(name)


def _iso_now():
    return datetime.now().isoformat(timespec='seconds')


def _known_categories():
    """优先用 extlib.config.CATEGORIES；extlib 缺失时退回契约里的两个库。"""
    try:
        cfg = _import('extlib.config')
        cats = getattr(cfg, 'CATEGORIES', None)
        if isinstance(cats, dict) and cats:
            names = {}
            for key, val in cats.items():
                names[str(key)] = str(val.get('name') or key) if isinstance(val, dict) else str(key)
            return names
    except Exception:
        pass
    return dict(FALLBACK_CATEGORIES)


def _fail(exc):
    """统一降级响应：HTTP 200 + ok:false，绝不因为 extlib 缺失/异常 500。"""
    if isinstance(exc, (ImportError, ModuleNotFoundError)):
        logger.warning('extlib 尚未就绪: %s', exc)
    else:
        logger.exception('extlib 调用失败: %s', exc)
    return jsonify({'ok': False, 'error': '%s: %s' % (type(exc).__name__, exc)})


def _payload():
    """兼容 JSON body、表单、query string。"""
    data = {k: v for k, v in request.values.items()}
    body = request.get_json(silent=True)
    if isinstance(body, dict):
        data.update(body)
    return data


def _coerce_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ('1', 'true', 'yes', 'on', 'enabled', '启用', '开'):
            return True
        if text in ('0', 'false', 'no', 'off', 'disabled', '停用', '关'):
            return False
    raise ValueError('enabled 需要布尔值（true/false）')


def _parse_limit(raw, default=200):
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = default
    return max(1, min(1000, value))


def _range_int(raw, field, low, high):
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValueError('%s 需要 %d-%d 的整数' % (field, low, high))
    if not low <= value <= high:
        raise ValueError('%s 需要 %d-%d 的整数' % (field, low, high))
    return value


def _normalize_schedule(raw):
    """把 state 里可能缺字段/脏数据的 schedule 规整成契约结构。"""
    if not isinstance(raw, dict):
        raw = {}

    def pick_int(key, default, low, high):
        try:
            value = int(raw.get(key))
        except (TypeError, ValueError):
            return default
        return value if low <= value <= high else default

    try:
        enabled = _coerce_bool(raw.get('enabled'))
    except ValueError:
        enabled = True
    return {
        'enabled': enabled,
        'weekday': pick_int('weekday', 6, 0, 6),
        'hour': pick_int('hour', 1, 0, 23),
        'minute': pick_int('minute', 0, 0, 59),
    }


def _ext_dir():
    """定位采集库数据目录：extlib.config.EXT_DIR，退化到 config.DATA_DIR/extlib。"""
    try:
        cfg = _import('extlib.config')
        path = getattr(cfg, 'EXT_DIR', None)
        if path:
            return os.fspath(path)
    except Exception:
        pass
    try:
        import config as app_config
        root = getattr(app_config, 'KNOWLEDGE_ROOT', '') or ''
        if root:
            return os.path.join(root, '外部采集')
        return os.path.join(app_config.DATA_DIR, 'extlib')
    except Exception:
        return os.path.join(BASE_DIR, 'data', 'extlib')


def _run_timestamp(run):
    for key in ('started', 'start', 'ts', 'time'):
        raw = run.get(key)
        if raw is None:
            continue
        try:
            if isinstance(raw, (int, float)):
                return float(raw)
            text = str(raw).strip().replace('Z', '+00:00')
            return datetime.fromisoformat(text).timestamp()
        except Exception:
            continue
    return 0.0


def _load_runs(limit=30):
    """读 runs.json；文件不存在视为空记录，不抛 500。支持 list 或 {'runs':[...]}。"""
    path = os.path.join(_ext_dir(), 'runs.json')
    if not os.path.exists(path):
        return []
    with open(path, 'r', encoding='utf-8') as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        data = data.get('runs') or data.get('items') or []
    if not isinstance(data, list):
        return []
    runs = [item for item in data if isinstance(item, dict)]
    # 新到旧；时间缺失时按写入顺序倒序（通常 run 是追加写）
    ordered = sorted(range(len(runs)), key=lambda i: (_run_timestamp(runs[i]), i), reverse=True)
    return [runs[i] for i in ordered[:limit]]


def _slim_result(result):
    """只留页面需要的结果摘要，避免上一次运行的大对象一直占内存。"""
    if not isinstance(result, dict):
        return None
    slim = {key: result.get(key) for key in ('run_id', 'started', 'ended', 'trigger', 'totals')}
    sources = result.get('sources')
    if isinstance(sources, (list, dict)):
        slim['source_count'] = len(sources)
    return slim


def _run_worker(collector, cats=None):
    result = None
    error = None
    try:
        result = collector.run(trigger='manual', categories=cats or None)
    except Exception as exc:  # 背景线程里的异常不能冒泡到 Flask
        error = '%s: %s' % (type(exc).__name__, exc)
        logger.exception('手动采集失败')
    finally:
        with _run_lock:
            _run_state['running'] = False
            _run_state['finished_at'] = _iso_now()
            _run_state['error'] = error
            _run_state['result'] = _slim_result(result)
            _run_state['run_id'] = result.get('run_id') if isinstance(result, dict) else None
        # 2026-12-29：手动采集结束后，新入库的外文文献自动排队做全文翻译。
        # 后台线程顺序处理，每次最多 AUTO_LIMIT 篇；失败不拖垮采集本身。
        try:
            fulltext = _import('extlib.fulltext')
            if fulltext.AUTO_ENABLED and fulltext.pending_count():
                fulltext.drain_async(limit=fulltext.AUTO_LIMIT)
        except Exception:                   # noqa: BLE001
            logger.warning('全文翻译后台队列启动失败', exc_info=True)


def _store_response(action, doc_id, result):
    """把 store 的返回透出去；store 自己报 ok:false 时不要假装成功。"""
    ok = bool(result.get('ok', True)) if isinstance(result, dict) else True
    payload = {'ok': ok, 'id': doc_id, 'result': result}
    if not ok:
        error = result.get('error') if isinstance(result, dict) else None
        payload['error'] = error or ('%s失败（文档可能已不存在）' % action)
    return jsonify(payload)


# ── API ──────────────────────────────────────────────────────────────
@bp.route('/api/extlib/stats', methods=['GET'])
def api_extlib_stats():
    try:
        cfg = _import('extlib.config')
        store = _import('extlib.store')
        return jsonify({'ok': True, 'stats': store.stats(), 'state': cfg.load_state()})
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/docs', methods=['GET'])
def api_extlib_docs():
    cat = (request.args.get('cat') or '').strip() or None
    status = (request.args.get('status') or '').strip() or None
    limit = _parse_limit(request.args.get('limit'), 200)
    try:
        store = _import('extlib.store')
        docs = store.list_docs(cat=cat, status=status, limit=limit)
        if docs is None:
            docs = []
        # 「已编译知识页」徽章的数据来源：状态文件 + 源内容 hash。
        # 拿不到 kpage（模块缺失/异常）时降级为全部未编译，不影响列表本身。
        try:
            kpage = _import('extlib.kpage')
            flags = kpage.compiled_ids(docs)
            for doc in docs:
                info = flags.get(str(doc.get('id') or '')) or {}
                doc['kpage'] = bool(info.get('compiled'))
        except Exception as exc:
            logger.warning('知识页标注失败（不影响列表）: %s', exc)
        return jsonify({
            'ok': True,
            'docs': docs,
            'count': len(docs),
            'cat': cat,
            'status': status,
            'limit': limit,
        })
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/toggle', methods=['POST'])
def api_extlib_toggle():
    payload = _payload()
    cat = str(payload.get('cat') or '').strip()
    known = _known_categories()
    if cat not in known:
        return jsonify({'ok': False, 'error': '未知库分类: %r' % cat}), 400
    try:
        enabled = _coerce_bool(payload.get('enabled'))
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400
    try:
        cfg = _import('extlib.config')
        result = cfg.set_enabled(cat, enabled)
        state = cfg.load_state()
        return jsonify({
            'ok': True,
            'cat': cat,
            'enabled': bool(enabled),
            'result': result,
            'state': state,
        })
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/schedule', methods=['GET'])
def api_extlib_schedule_get():
    try:
        cfg = _import('extlib.config')
        state = cfg.load_state() or {}
        schedule = _normalize_schedule(state.get('schedule') if isinstance(state, dict) else None)
        return jsonify({'ok': True, 'schedule': schedule})
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/schedule', methods=['POST'])
def api_extlib_schedule_post():
    payload = _payload()

    # 先用现有 state 作为缺省值；extlib 不可用也仍先做范围校验，
    # 这样非法 weekday/hour/minute 始终得到 400，便于调用方定位参数问题。
    cfg = None
    state = None
    load_error = None
    base = dict(DEFAULT_SCHEDULE)
    try:
        cfg = _import('extlib.config')
        state = cfg.load_state() or {}
        base = _normalize_schedule(state.get('schedule') if isinstance(state, dict) else None)
    except Exception as exc:
        cfg = None
        state = None
        load_error = exc

    try:
        if payload.get('enabled') is None:
            enabled = base['enabled']
        else:
            enabled = _coerce_bool(payload.get('enabled'))
        schedule = {
            'enabled': enabled,
            'weekday': _range_int(payload.get('weekday', base['weekday']), 'weekday', 0, 6),
            'hour': _range_int(payload.get('hour', base['hour']), 'hour', 0, 23),
            'minute': _range_int(payload.get('minute', base['minute']), 'minute', 0, 59),
        }
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400

    if cfg is None:
        return _fail(load_error or RuntimeError('extlib.config 不可用'))

    try:
        state = state if isinstance(state, dict) else {}
        state['schedule'] = schedule
        cfg.save_state(state)
        return jsonify({'ok': True, 'schedule': schedule})
    except Exception as exc:
        return _fail(exc)


# ── 采集设置（2026-12-06：用户要「采什么、从哪采、多久采一次」都能配） ──
def _registry_categories():
    """{cat: [{key,name,homepage}, ...]}，来源表读 extlib.sources.SOURCE_REGISTRY。"""
    out = {}
    try:
        cfg = _import('extlib.config')
        srcs = _import('extlib.sources')
        for cat in cfg.CATEGORIES:
            items = []
            for key, info in (srcs.SOURCE_REGISTRY or {}).items():
                if info.get('category') != cat:
                    continue
                items.append({'key': key, 'name': info.get('name') or key,
                              'homepage': info.get('homepage') or ''})
            out[cat] = items
    except Exception:
        pass
    return out


@bp.route('/api/extlib/settings', methods=['GET'])
def api_extlib_settings_get():
    try:
        cfg = _import('extlib.config')
        state = cfg.load_state() or {}
        cats = []
        reg = _registry_categories()
        for key, meta in cfg.CATEGORIES.items():
            node = cfg.cat_settings(key, state)
            cats.append({
                'key': key, 'name': meta.get('name'), 'icon': meta.get('icon'),
                'short': meta.get('short'), 'desc': meta.get('desc'),
                'table': meta.get('table'),
                'enabled': node['enabled'], 'mode': node['mode'],
                'sources': node['sources'], 'keywords': node['keywords'],
                'max_per_source': node['max_per_source'],
                # 用户可编辑的采集条件（页面「自定义网站 / 相关性条件」两块）
                'custom_sources': node.get('custom_sources') or [],
                'must_include': node.get('must_include') or [],
                'exclude': node.get('exclude') or [],
                'min_chars': node.get('min_chars') or 0,
                'max_age_days': node.get('max_age_days') or 0,
                # 已采过的条目多久回头看一次（天）：期内读归档，不重复下载
                'recheck_days': node.get('recheck_days', 7),
                'available_sources': reg.get(key, []),
            })
        nr = cfg.next_run()
        return jsonify({
            'ok': True,
            'categories': cats,
            'schedule': state.get('schedule'),
            'next_run': nr.isoformat(timespec='minutes') if nr else None,
            'last_run': state.get('last_run'),
        })
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/settings', methods=['POST'])
def api_extlib_settings_post():
    payload = _payload()
    try:
        cfg = _import('extlib.config')
        srcs = _import('extlib.sources')
        # 只保留该库真实存在的源 key，前端传脏值不会写进 state
        by_cat = {}
        for key, info in (srcs.SOURCE_REGISTRY or {}).items():
            by_cat.setdefault(info.get('category'), set()).add(key)
        clean = {}
        for cat in cfg.CATEGORIES:
            node = payload.get(cat)
            if not isinstance(node, dict):
                continue
            n = {}
            if 'enabled' in node:
                n['enabled'] = _coerce_bool(node.get('enabled'))
            if 'mode' in node:
                mode = str(node.get('mode') or '').strip().lower()
                if mode not in ('auto', 'manual'):
                    return jsonify({'ok': False, 'error': '采集方式只能是 auto/manual'}), 400
                n['mode'] = mode
            if isinstance(node.get('sources'), list):
                n['sources'] = [s for s in node['sources'] if s in (by_cat.get(cat) or set())]
                # 只自加了网站、没勾任何预置源的库是合法状态，不能 400
                has_custom = isinstance(node.get('custom_sources'), list) and \
                    len([x for x in node.get('custom_sources') if x]) > 0
                if not n['sources'] and not has_custom:
                    return jsonify({'ok': False, 'error': cfg.CATEGORIES[cat]['name'] + '至少要选一个采集源'}), 400
            if isinstance(node.get('keywords'), (list, str)):
                n['keywords'] = node['keywords']
            if 'max_per_source' in node:
                n['max_per_source'] = _range_int(node.get('max_per_source'), 'max_per_source', 0, 100000)
            # 用户自加站点：地址必须是 http(s)，名称为空就用域名（config 里归一）
            if 'custom_sources' in node:
                n['custom_sources'] = cfg.norm_custom_sources(node.get('custom_sources'))
            for k, cap in (('must_include', 20), ('exclude', 20)):
                if isinstance(node.get(k), (list, str)):
                    n[k] = node[k] if isinstance(node[k], list) else [node[k]]
                    n[k] = [str(x).strip()[:60] for x in n[k] if str(x).strip()][:cap]
            if 'min_chars' in node:
                n['min_chars'] = _range_int(node.get('min_chars'), 'min_chars', 0, 20000)
            if 'max_age_days' in node:
                n['max_age_days'] = _range_int(node.get('max_age_days'), 'max_age_days', 0, 3650)
            if 'recheck_days' in node:
                n['recheck_days'] = _range_int(node.get('recheck_days'), 'recheck_days', 0, 365)
            clean[cat] = n
        sch = payload.get('schedule')
        if isinstance(sch, dict):
            clean['schedule'] = sch
        cfg.save_settings(clean)
        return jsonify({'ok': True})
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/files', methods=['GET'])
def api_extlib_files():
    """原样归档的目录清点：每个源一个文件夹，几个文件、多大、最近抓的什么时候。

    这是「不重复下载」的可见证据：页面能直接看到文件躺在哪个目录里，
    也就看得出这一轮到底是读了归档还是真去下了。
    """
    try:
        archive = _import('extlib.archive')
        cat = str(request.args.get('cat') or '').strip()
        data = archive.stats(cat or None)
        return jsonify({'ok': True, 'files': data})
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/files_clean', methods=['POST'])
def api_extlib_files_clean():
    """清掉归档里已无引用的孤儿原件（换源/改条件后的残留）。"""
    try:
        archive = _import('extlib.archive')
        out = archive.prune()
        return jsonify({'ok': True, 'dropped': out.get('dropped', 0)})
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/run', methods=['POST'])
def api_extlib_run():
    # 先导入 collector：模块缺失时立即返回 ok:false，而不是假装已启动。
    try:
        collector = _import('extlib.collector')
    except Exception as exc:
        return _fail(exc)

    payload = _payload()
    cats = payload.get('categories')
    if isinstance(cats, str):
        cats = [x.strip() for x in cats.split(',') if x.strip()]
    if cats is not None:
        known = _known_categories()
        cats = [c for c in cats if c in known]
        if not cats:
            return jsonify({'ok': False, 'error': '没有可采集的库'}), 400
    with _run_lock:
        if _run_state['running']:
            return jsonify({
                'ok': True,
                'started': False,
                'running': True,
                'message': '已有采集任务在运行',
            })
        _run_state.update({
            'running': True,
            'started_at': _iso_now(),
            'finished_at': None,
            'run_id': None,
            'error': None,
            'result': None,
        })

    thread = threading.Thread(
        target=_run_worker,
        args=(collector, cats),
        name='extlib-collect-manual',
        daemon=True,
    )
    try:
        thread.start()
    except Exception as exc:
        with _run_lock:
            _run_state['running'] = False
            _run_state['finished_at'] = _iso_now()
            _run_state['error'] = '%s: %s' % (type(exc).__name__, exc)
        return _fail(exc)

    return jsonify({'ok': True, 'started': True, 'running': True})


@bp.route('/api/extlib/run_status', methods=['GET'])
def api_extlib_run_status():
    with _run_lock:
        snapshot = dict(_run_state)
    snapshot['ok'] = True
    return jsonify(snapshot)


@bp.route('/api/extlib/runs', methods=['GET'])
def api_extlib_runs():
    limit = _parse_limit(request.args.get('limit'), 30)
    try:
        runs = _load_runs(limit)
        return jsonify({'ok': True, 'runs': runs, 'count': len(runs)})
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/delete', methods=['POST'])
def api_extlib_delete():
    doc_id = str(_payload().get('id') or '').strip()
    if not doc_id:
        return jsonify({'ok': False, 'error': '缺少 id'}), 400
    try:
        store = _import('extlib.store')
        result = store.delete_doc(doc_id)
        return _store_response('删除', doc_id, result)
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/approve', methods=['POST'])
def api_extlib_approve():
    doc_id = str(_payload().get('id') or '').strip()
    if not doc_id:
        return jsonify({'ok': False, 'error': '缺少 id'}), 400
    try:
        store = _import('extlib.store')
        result = store.set_status(doc_id, 'current')
        return _store_response('通过', doc_id, result)
    except Exception as exc:
        return _fail(exc)


# ── 知识页（LLM 更新）与中英对照 ─────────────────────────────────────
def _kpage_worker(kpage, limit, force, categories):
    """后台跑批量编译。异常只记日志：状态文件里的 running 由 kpage.batch 收尾。"""
    try:
        kpage.batch(limit=limit, categories=categories, force=force, preclaimed=True)
    except Exception as exc:
        logger.exception('批量编译知识页失败')
        try:
            kpage.abandon_running('%s: %s' % (type(exc).__name__, exc))
        except Exception:
            logger.exception('回收批量编译 running 标记失败')


@bp.route('/api/extlib/kpage_state', methods=['GET'])
def api_extlib_kpage_state():
    try:
        kpage = _import('extlib.kpage')
        return jsonify(kpage.summary())
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/kpage', methods=['POST'])
def api_extlib_kpage():
    """单条编译 {doc_id, cat?} 同步返回；批量 {all:true, limit, force, categories?}
    起后台线程立即返回，进度看 /api/extlib/kpage_state。"""
    payload = _payload()
    try:
        kpage = _import('extlib.kpage')
    except Exception as exc:
        return _fail(exc)
    try:
        force = _coerce_bool(payload.get('force')) if 'force' in payload else False
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400
    try:
        all_flag = _coerce_bool(payload.get('all')) if 'all' in payload else False
    except ValueError:
        all_flag = False
    if all_flag:
        # 批量上限压到 50：一次点下去最多烧 50 次模型，想继续再点一次
        limit = min(_parse_limit(payload.get('limit'), 10), 50)
        cats = payload.get('categories')
        if isinstance(cats, str):
            cats = [x.strip() for x in cats.split(',') if x.strip()]
        if cats is not None:
            known = _known_categories()
            cats = [c for c in cats if c in known]
            if not cats:
                return jsonify({'ok': False, 'error': '没有可编译的库'}), 400
        # 先置位再起线程：接口返回 started=True 之后，前端第一次轮询就能看到
        # running=True，不会出现「已开始但状态显示未运行」的空窗。
        if not kpage.claim_running():
            return jsonify({'ok': True, 'started': False, 'running': True,
                            'message': '已有批量编译任务在运行'})
        thread = threading.Thread(
            target=_kpage_worker,
            args=(kpage, limit, force, cats),
            name='extlib-kpage-batch',
            daemon=True,
        )
        try:
            thread.start()
        except Exception as exc:
            try:
                kpage.abandon_running('%s: %s' % (type(exc).__name__, exc))
            except Exception:
                logger.exception('回收批量编译 running 标记失败')
            return _fail(exc)
        return jsonify({'ok': True, 'started': True, 'running': True,
                        'limit': limit, 'force': bool(force)})

    doc_id = str(payload.get('doc_id') or '').strip()
    if not doc_id:
        return jsonify({'ok': False, 'error': '缺少 doc_id'}), 400
    cat = str(payload.get('cat') or '').strip() or None
    try:
        # 单条同步：LLM 一次 10-30 秒，页面按钮本来就转圈等结果；
        # 失败（模型异常/证据全不匹配）返回 ok:false + 明确原因，不是 5xx。
        return jsonify(kpage.compile_doc(cat, doc_id, force=force))
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/kpage_delete', methods=['POST'])
def api_extlib_kpage_delete():
    payload = _payload()
    doc_id = str(payload.get('doc_id') or payload.get('id') or '').strip()
    if not doc_id:
        return jsonify({'ok': False, 'error': '缺少 doc_id'}), 400
    try:
        kpage = _import('extlib.kpage')
        return jsonify(kpage.delete_kpage(doc_id))
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/doc', methods=['GET'])
def api_extlib_doc():
    doc_id = str(request.args.get('id') or request.args.get('doc_id') or '').strip()
    if not doc_id:
        return jsonify({'ok': False, 'error': '缺少 id'}), 400
    cat = (request.args.get('cat') or '').strip() or None
    try:
        store = _import('extlib.store')
        out = store.doc_detail(doc_id, cat=cat)
        if isinstance(out, dict) and out.get('ok'):
            try:
                fulltext = _import('extlib.fulltext')
                real_cat = (out.get('doc') or {}).get('cat') or cat
                out['fulltext'] = fulltext.status(real_cat, doc_id)
            except Exception:               # noqa: BLE001
                logger.warning('读取全文状态失败（不影响详情）: %s', doc_id, exc_info=True)
        return jsonify(out)
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/fulltext', methods=['GET'])
def api_extlib_fulltext_get():
    """全文状态 + 分段中英对照正文（不存在时 fulltext=None，不报错）。"""
    doc_id = str(request.args.get('id') or request.args.get('doc_id') or '').strip()
    if not doc_id:
        return jsonify({'ok': False, 'error': '缺少 id'}), 400
    cat = (request.args.get('cat') or '').strip() or None
    try:
        fulltext = _import('extlib.fulltext')
        data = fulltext.full(cat, doc_id)
        return jsonify({'ok': True, 'id': doc_id, 'fulltext': data,
                        'status': fulltext.status(cat, doc_id)})
    except Exception as exc:
        return _fail(exc)


@bp.route('/api/extlib/fulltext', methods=['POST'])
def api_extlib_fulltext_post():
    """启动一篇的全文获取+翻译（后台单线程队列，页面轮询 GET 看进度）。"""
    payload = _payload()
    doc_id = str(payload.get('doc_id') or payload.get('id') or '').strip()
    if not doc_id:
        return jsonify({'ok': False, 'error': '缺少 doc_id'}), 400
    cat = str(payload.get('cat') or '').strip() or None
    try:
        refresh = _coerce_bool(payload.get('refresh')) if 'refresh' in payload else False
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400
    try:
        fulltext = _import('extlib.fulltext')
        out = fulltext.start(cat, doc_id, refresh=refresh)
    except Exception as exc:
        return _fail(exc)
    if not out.get('ok'):
        return jsonify(out), 400
    return jsonify(out)


@bp.route('/api/extlib/translate', methods=['POST'])
def api_extlib_translate():
    """现译一条外文条目并写回（同步，10-30 秒）。"""
    payload = _payload()
    doc_id = str(payload.get('doc_id') or payload.get('id') or '').strip()
    if not doc_id:
        return jsonify({'ok': False, 'error': '缺少 doc_id'}), 400
    cat = str(payload.get('cat') or '').strip() or None
    try:
        store = _import('extlib.store')
        zh = _import('extlib.zh')
        kpage = _import('extlib.kpage')
    except Exception as exc:
        return _fail(exc)
    try:
        info = store.doc_detail(doc_id, cat=cat)
        if not info.get('ok'):
            return jsonify({'ok': False, 'error': info.get('error') or '条目不存在'})
        doc = info.get('doc') or {}
        real_cat = doc.get('cat') or cat
        # 译述只吃原文（kpage.doc_text 已排除旧的译文块），否则重译会拿上次
        # 自己的译文当输入，越译越走样。
        text = kpage.doc_text(real_cat, doc_id, max_chars=9000)
        if not text.strip():
            return jsonify({'ok': False, 'error': '正文为空，无法译述'})
        result = zh.translate_doc(doc.get('title') or '', text)
        if not result.get('ok'):
            return jsonify({'ok': False, 'error': result.get('error') or '译述失败',
                            'ms': result.get('ms') or 0})
        patch = zh.apply_to_meta(result)
        try:
            store.patch_meta(real_cat, doc_id,
                             {'lang': 'en', 'zh_at': patch.get('zh_at') or ''})
        except Exception as exc:        # 徽章信息写失败不该让整次译述失败
            logger.warning('写 lang 失败（继续写译文）: %s', exc)
        patch['kind'] = 'zh'
        added = store.add_chunks(real_cat, doc_id, zh.to_chunk_texts(result),
                                 meta_patch=patch)
        if not added.get('ok'):
            return jsonify({'ok': False, 'error': added.get('error') or '写入译文切片失败'})
        return jsonify({
            'ok': True,
            'doc_id': doc_id,
            'cat': real_cat,
            'ms': result.get('ms') or 0,
            'added': added.get('added') or 0,
            'chunk_total': added.get('chunk_total') or 0,
            'zh': patch.get('zh') or {},
        })
    except Exception as exc:
        return _fail(exc)


# ── 页面 ─────────────────────────────────────────────────────────---─
@bp.route('/extlib', methods=['GET'])
def page_extlib():
    return render_template('extlib.html')


def register(app):
    """供 app.py 调用一次；重复调用不会重复注册。"""
    if 'extlib_web' in getattr(app, 'blueprints', {}):
        return
    app.register_blueprint(bp)
