#!/usr/bin/env python3
"""知识管理系统 - 完整版 (审计加固后)

改动要点: 输入校验 / 可选认证 / CORS 收敛 / gzip+ETag 缓存 / 原子配置写入 /
上传白名单 / 动态统计 / 健康检查 / 统一错误响应。
"""
import os, sys, re, json, time, glob, gzip, hashlib, shutil, threading, logging, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')
os.environ.setdefault('OMP_NUM_THREADS', '8')

import config
import docroots
import wiki_engine as wiki
import wiki_compiler as wc
import rag_utils as ru
import insights
import conv_sources
from flask import Flask, request, jsonify, Response, send_from_directory, send_file, redirect

BASE = os.path.dirname(os.path.abspath(__file__))
GRAPH_FILE = os.path.join(config.DATA_DIR, 'graph.json')
KPAGE_GLOB = os.path.join(config.KPAGE_DIR, '*.json')
START_TIME = time.time()


def _read_git_commit():
    """当前运行代码的提交号（/api/version 用；自动升级会拿它核对是否真的切到目标版本）。

    git 源码安装读 HEAD；macOS 安装包版（没有 .git）读自升级器落下的
    .kb-release.json（打标签时那个 commit）。都没有就返回空串（老安装）。
    """
    try:
        out = subprocess.run(
            ['git', '-C', BASE, 'rev-parse', 'HEAD'],
            capture_output=True, text=True, timeout=3).stdout.strip()
        if re.fullmatch(r'[0-9a-f]{40}', out):
            return out
    except Exception:
        pass
    try:
        with open(os.path.join(BASE, '.kb-release.json'), encoding='utf-8') as f:
            marker = json.load(f)
        commit = str((marker or {}).get('commit') or '')
        return commit if re.fullmatch(r'[0-9a-f]{40}', commit) else ''
    except Exception:
        return ''


APP_COMMIT = _read_git_commit()

# --- /health 的「秒回」快照 ---------------------------------------------------
# 健康口会被守护脚本、稳定性台账、看板每两分钟各打一次。它一旦去碰索引（哪怕只是
# 统计），冷缓存下就可能要几百毫秒到几秒，而守护的超时是 5s —— 2026-12-05 因此
# 误报 19 次「主站无响应」。现在索引侧的统计（文档/块/节点/边）由后台线程每 30s
# 刷一次放进快照，请求只读快照 + 现算 RSS/uptime，全程不碰 LanceDB。
HEALTH_SNAP_TTL = 30.0
_health_snap = {'ts': 0.0, 'data': None}
_health_snap_lock = threading.Lock()
_health_thread_started = False

# static_folder=None：关掉 Flask 自带的 /static 路由（它排在前面，会让下面自定义的
# static_files 永远不执行，改不了 html 的缓存头）；静态文件统一由 static_files 提供。
app = Flask(__name__, static_folder=None)
app.logger.setLevel(logging.INFO)
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 3600

# 外部采集库管理页（/extlib 与 /api/extlib/*）。同样是「模块故障不拖垮整站」。
try:
    import web_ext
    web_ext.register(app)
except Exception as _e:  # noqa: BLE001
    ru.log.warning('外部采集库页面注册失败: %s', _e)

# 「运行环境」页（/env 与 /api/env/*）：把 mac/install.sh 做成按钮。
# 同样按可选模块处理：它挂了，主站其它页面照常，只是没法在界面里补装环境。
try:
    import env_web
    env_web.register(app)
except Exception as _e:  # noqa: BLE001
    ru.log.warning('运行环境页注册失败: %s', _e)

# 自动升级（/api/update/*）：检查 Gitee 版本标签、一键升级、自动安装开关。
# 升级执行进程在独立的 systemd 单元里跑，模块本身只是接口和状态机。
try:
    import update_web
    update_web.register(app, running_commit=APP_COMMIT)
except Exception as _e:  # noqa: BLE001
    ru.log.warning('自动升级模块注册失败: %s', _e)

# 办公智能体路由（/agent 与 /api/chat/*）。智能体模块故障不应拖垮整站。
try:
    from agent.web import agent_bp
    app.register_blueprint(agent_bp)
except Exception:
    app.logger.exception('注册智能体路由失败，/agent 不可用')

# 设置页「移动端配置」（/api/mobile/*：微信扫码配对、飞书/企微凭据）。
# 与外部采集库同样处理：这块起不来，站点其它页面照常。
try:
    import mobile_pair
    mobile_pair.register(app)
except Exception as _e:  # noqa: BLE001
    ru.log.warning('移动端配置注册失败: %s', _e)

# 设置页「对话记录同步」（/api/conv/sync/*：豆包 / WorkBuddy / DSH 的目录、探测、一键同步）。
# 同样是可选模块：它挂了，对话记录页和定时同步照旧跑。
try:
    import conv_sync
    conv_sync.register(app)
except Exception as _e:  # noqa: BLE001
    ru.log.warning('对话记录同步注册失败: %s', _e)


# ── 子路径前缀改写 ────────────────────────────────────────────────
# 飞牛自带 nginx 没有编译 sub_filter 模块，所以子路径部署（/kb/ 反代）
# 不能靠 nginx 改页面。这里在响应返回前把页面里的 /api/、/static/ 绝对路径
# 补上前缀，效果等同 sub_filter，且只在带 X-Forwarded-Prefix 时生效。
_PREFIX_BASES = ('/static/', '/api/', '/manifest.webmanifest')


@app.after_request
def _apply_path_prefix(resp):
    """X-Forwarded-Prefix: /kb 时，把页面里 '/static/ 换成 '/kb/static/。"""
    prefix = (request.headers.get('X-Forwarded-Prefix') or '').rstrip('/')
    if not prefix:
        return resp
    try:
        if not (resp.content_type or '').startswith('text/html'):
            return resp
        if resp.direct_passthrough:
            return resp
        body = resp.get_data(as_text=True)
        if not body:
            return resp
        for base in _PREFIX_BASES:
            for quote in ('"', "'"):
                body = body.replace(quote + base, quote + prefix + base)
        resp.set_data(body)
        resp.headers['Content-Length'] = str(len(body.encode('utf-8')))
    except Exception:
        pass
    return resp

_cors = os.environ.get('RAG_CORS_ORIGINS', '').strip()
ru.secure_flask_app(app, service='rag-stack', open_paths=('/health',),
                    cors_origins=[x.strip() for x in _cors.split(',') if x.strip()] or None)

# ---------- MCP over HTTP / SSE ----------
# stdio 传输要求客户端把服务端当子进程拉起，WorkBuddy 的 RunExecutable 被沙箱
# fail-closed 拦死（它自带的 sheetagent 同样起不来），只能走 HTTP。
# 两种 HTTP 传输都要给，否则换了客户端版本就连不上：
#   POST /mcp      Streamable HTTP（规范 2025-03-26，CLI / 新版 SDK 走这条）
#   GET  /sse      HTTP+SSE（规范 2024-11-05，WorkBuddy 自定义客户端走这条）
#   GET  /mcp      Accept: text/event-stream 时给 SSE 流，否则 405（不是 404：
#                  404 让客户端以为"路径不存在"，405 才是"服务在、方法不对"）
# 工具实现复用 mcp_kb_server.py，三条传输共一份，不重复造。
# 2026-12-13 S-130：这段**不能丢** —— 0.0.57 的「代码原地覆盖」升级把它冲掉过，
# 表现是 /mcp 全 404、客户端只报 `SSE error: Non-200 status code (404)`。
try:
    import mcp_kb_server as _mcp_kb
    import mcp_http as _mcp_http
    # 工具实现内部是走 HTTP 回调的；进程内必须指回"自己"这个端口。
    # 交给 kb_env 去猜会踩到 RAG_API_PORT（8766 是另一个精简 API 服务，
    # 返回结构不同：没有 mode、分数字段也不一样），排查起来像"检索不对"。
    _mcp_kb.API = 'http://127.0.0.1:%d' % config.PORT
    app.register_blueprint(_mcp_http.build_blueprint(_mcp_kb))
    print('[app] MCP 端点已挂载：POST /mcp（Streamable HTTP）、GET /sse + POST /messages（HTTP+SSE）'
          '（kb_search / kb_get / kb_stats）', flush=True)
except Exception as _mcp_e:              # noqa: BLE001
    print(f'[app] MCP 端点挂载失败（不影响主服务）: {_mcp_e}', flush=True)

# ---------- 缓存 ----------
_stats_cache = ru.TTLCache(5)
_conv_cache = ru.TTLCache(10)
_eval_cache = ru.TTLCache(15)
_night_cache = ru.TTLCache(10)
_workdocs_cache = ru.TTLCache(300)
_kpage_cache = ru.TTLCache(20)
_graph_lock = threading.Lock()
_graph_cache = {'key': None, 'obj': None, 'bytes': None, 'gzb': None, 'etag': None, 'types': None}
_rate_lock = threading.Lock()
_rate = {}

CANDIDATE_EXTS = insights.CANDIDATE_EXTS


def _rate_ok(key, limit=60, window=60):
    now = time.time()
    with _rate_lock:
        bucket = _rate.setdefault(key, [])
        bucket[:] = [t for t in bucket if now - t < window]
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True


def _cache_key():
    try:
        st = os.stat(GRAPH_FILE)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return (0, 0)


def get_graph():
    key = _cache_key()
    with _graph_lock:
        if _graph_cache['key'] == key and _graph_cache['obj'] is not None:
            return _graph_cache['obj']
    g = wc.load_graph()
    types = {}
    for n in g['nodes'].values():
        t = n.get('type', 'unknown')
        types[t] = types.get(t, 0) + 1
    with _graph_lock:
        _graph_cache.update({'key': key, 'obj': g, 'bytes': None, 'gzb': None,
                             'etag': None, 'types': types})
    return g


def graph_bytes():
    key = _cache_key()
    with _graph_lock:
        if _graph_cache['key'] == key and _graph_cache['bytes'] is not None:
            return _graph_cache['bytes']
    g = get_graph()
    data = json.dumps(g, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    with _graph_lock:
        _graph_cache['bytes'] = data
        _graph_cache['etag'] = ru.etag_of(data)
        _graph_cache['gzb'] = None
    return data


def graph_gzip(data):
    with _graph_lock:
        if _graph_cache.get('gzb') is not None:
            return _graph_cache['gzb']
    gz = ru.gzip_bytes(data)
    with _graph_lock:
        _graph_cache['gzb'] = gz
    return gz


def graph_types():
    get_graph()
    with _graph_lock:
        return dict(_graph_cache['types'] or {})


def count_workdocs():
    def _count():
        n = 0
        # 原文件目录可以有多个（docroots）：统计口径必须和扫描/入库一致，
        # 否则「文档数」会少算附加来源里的文件。
        for p, rel in docroots.walk():
            if insights.is_document_path(rel):
                try:
                    if os.path.getsize(p) == 0:
                        continue
                except OSError:
                    continue
                n += 1
        return n
    return _workdocs_cache.get('n', _count)


def conv_summary(source=None):
    """对话归档汇总：按来源（豆包/巴比/DSH/其他）分组，source 为空即全部。"""
    return conv_sources.summarize(source)


def night_summary():
    def _read():
        d = ru.read_json(os.path.join(config.DATA_DIR, 'night_state.json'), {}) or {}
        compiled = d.get('compiled', []) or []
        failed = d.get('failed', []) or []
        compiled = list(dict.fromkeys(compiled))
        failed = list(dict.fromkeys(failed))
        return {'compiled': len(compiled), 'failed': len(failed),
                'total': len(compiled) + len(failed)}
    return _night_cache.get('night', _read)


def get_all_stats():
    st = wiki.stats()
    _conv = conv_summary()
    days = _conv.get('days') or []
    kpage_covered = 0
    try:
        inv = insights.inventory()
        counts = inv['counts']
        ks = insights.kpage_summary()
        workdocs = inv['total']
        compiled = inv['compiled_total']
        kpages = ks['total']
        kpage_covered = int(inv.get('kpage_covered') or 0)
    except Exception:
        counts, workdocs, compiled, kpages = {}, count_workdocs(), 0, 0
    # 「文档」只指有效资料（扫描到的原始文件）；向量索引里的对话/素材/生成页
    # 来源另算 index_sources。以前 docs 取 sources（1 万多），首页就显示 1 万多，
    # 和文档管理的 5547 打架；B2b 统一口径。
    return {
        'docs': workdocs, 'workdocs': workdocs,
        'index_sources': int(st.get('sources') or 0),
        'chunks': st.get('chunks', 0),
        'nodes': sum(graph_types().values()), 'edges': len(get_graph()['edges']),
        'types': graph_types(), 'conv_days': len(days),
        'conv_msgs': _conv.get('total') or sum(d['count'] for d in days),
        'nightly': night_summary(),
        'compiled': compiled,
        'kpages': kpages, 'kpage_covered': kpage_covered,
        'doc_status': counts,
        'uptime_s': round(time.time() - START_TIME, 1),
    }


# ---------- 页面 ----------
_page_cache = {'mtime': 0, 'text': None}


def main_page():
    """按 mtime 缓存读取模板, 前端修改无需重启服务。"""
    path = os.path.join(BASE, 'templates/main.html')
    try:
        st = os.stat(path)
        if _page_cache['text'] is None or _page_cache['mtime'] != st.st_mtime_ns:
            _page_cache['text'] = ru.read_text(path, '<h1>模板缺失</h1>')
            _page_cache['mtime'] = st.st_mtime_ns
        return _page_cache['text']
    except OSError:
        return MAIN_PAGE


@app.route('/')
def index():
    # 旧图谱入口统一收口：?page=graph 曾是站内 3D 图谱页（GLM 那版，慢、用户已否决），
    # 主菜单改为 KB_ROOT+'nebula' 后仍有旧标签页/书签走这条路，这里直接 302 到 /nebula。
    # 用相对地址 'nebula'，/kb/ 与 /app/trim.knowledgehub/ 子路径下都能落对地方。
    if request.args.get('page') == 'graph':
        return redirect('nebula', code=302)
    # no-cache：前端改完菜单/顺序后，浏览器不能拿旧页面糊弄用户（踩过一次）
    resp = Response(main_page(), content_type='text/html; charset=utf-8')
    resp.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return resp


@app.route('/neural')
def neural_page():
    """知识神经图：中心放射的图谱总览页（独立页，不并入 main.html 的 SPA 路由）。"""
    import neural
    html = neural.render_page()
    resp = Response(html, content_type='text/html; charset=utf-8')
    resp.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return resp


@app.route('/api/neural')
def api_neural():
    """神经图数据底稿。只读、带 30s 缓存、失败降级为空底稿（前端仍能画骨架）。"""
    import neural
    try:
        data = neural.payload()
    except Exception:
        ru.log.exception('api_neural 失败')
        return jsonify({'error': 'neural unavailable'}), 503
    resp = jsonify(data)
    resp.headers['Cache-Control'] = 'private, max-age=30'
    return resp


@app.route('/nebula')
def nebula_page():
    """知识星云：真实知识图谱的星云视图（独立页）。

    只发页面骨架（nebula_data.render_page），数据由下面 /api/nebula.js 延迟加载：
    内联数据时整页 795KB，浏览器解析完才画第一笔（实测首屏空白 1.2s，手机更久）。
    """
    import nebula_data
    html = nebula_data.render_page()
    resp = Response(html, content_type='text/html; charset=utf-8')
    resp.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return resp


@app.route('/nebula/universe/')
def nebula_universe_page():
    """知识星图（三档连续聚焦）：运行版页面。

    2026-12-15 把 docs/design/constellation-v1 定稿提升到 static/universe/，
    保留相对资源路径；数据由页面内的 live 代码实时拉 /api/stats、/api/topics、
    /api/doc_inventory、/api/conversations、/api/kpages?limit=9。
    """
    resp = send_from_directory(os.path.join(BASE, 'static', 'universe'),
                               'universe.html', conditional=True)
    resp.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return resp


@app.route('/nebula/universe/<path:fn>')
def nebula_universe_asset(fn):
    """知识星图的 CSS / JS；同样不缓存，改版后不会拿旧脚本。"""
    resp = send_from_directory(os.path.join(BASE, 'static', 'universe'), fn,
                               max_age=0, conditional=True)
    resp.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return resp


@app.route('/nebula/mock')
def nebula_mock_page():
    """已下线的效果样张 → 302 到真实的层级星链页。

    2026-12-11：这页是下午做的静态设计样张（docs/mock/cascade.html，数据全写死在
    JS 里、不连后端），只在手机上核过形式。用户从图谱页左栏「新版云图」点进来，
    在电脑 Safari 上看到的是「一个球 + 空舞台」（子级卡片、右侧抽屉都没出来），
    直接被当成「这页啥也没有」。真实可点的是 /nebula/nexus 的「层级星链」，
    所以留这条路由只做重定向：旧标签页、书签、还没更新的菜单都落到真页上。
    相对地址 'nexus' 从 /nebula/mock 解析成 /nebula/nexus，子路径部署也成立。
    """
    return redirect('nexus', code=302)


@app.route('/nebula/nexus')
def nebula_nexus_page():
    """新版云图：按参考视频重做的三种关系视图（层级星链 / 星核总览 / 关系网）。

    连的是真实数据（/api/nebula/tree、/api/nebula/list、/api/nebula），
    页面本体在 docs/mock/nexus.html：改样式不用重启，先看形式对不对再谈接线。
    """
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'docs', 'mock', 'nexus.html')
    try:
        with open(p, 'r', encoding='utf-8') as f:
            html = f.read()
    except OSError:
        return Response('<!doctype html><meta charset="utf-8"><h1>新版云图缺失</h1>',
                        status=404, content_type='text/html; charset=utf-8')
    # 树骨架直接内嵌进 HTML：手机实测两条数据路径都被网关 404 掉（只有 /nebula/nexus 通），
    # 既然这个页面本身一定送得到，就把「层级结构」塞进页面里，最少也能看全 L1→L2→L3。
    try:
        import nebula_tree as NT
        boot = json.dumps(NT.build(), ensure_ascii=False, separators=(',', ':'))
        if boot and boot != 'null':
            boot = boot.replace('</', '<\\/')
            # 必须插在主脚本【之前】：页面脚本在解析时就调用 boot()，插在 </body> 前
            # 那一刻元素还没进 DOM，getElementById 会拿到 null（实测就是这样白跑了一遍）。
            marker = '<div id="banner"></div>'
            inject = '<script id="__boot_tree" type="application/json">' + boot + '</script>'
            if marker in html:
                html = html.replace(marker, marker + '\n' + inject, 1)
            else:
                html = html.replace('<script>', inject + '\n<script>', 1)
    except Exception:
        ru.log.exception('nebula_nexus 内嵌树失败（页面仍可正常打开，走接口取数）')

    resp = Response(html, content_type='text/html; charset=utf-8')
    # 微信内置浏览器会比普通浏览器更顽固地缓存 HTML：只给 no-cache 它仍可能直接复用旧页，
    # 2026-12-11 用户在手机上反复看到修复前的空页面就是这个原因。这里改成 no-store。
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['Expires'] = '0'
    return resp


@app.route('/api/nebula.js')
def api_nebula_js():
    """图谱数据底稿（作为 JS 脚本加载，页面骨架并行先上屏）。

    带 ETag + private max-age=120：第二次打开命中缓存或 304，不再下 113KB。
    服务端本身是「过期先发旧值、后台重算」（见 nebula_data.GRAPH_TTL），
    所以这里的响应时间稳定在几十毫秒，不受 1.9s 全量重算影响。
    """
    import nebula_data
    try:
        blob, etag = nebula_data.payload_js()
    except Exception:
        ru.log.exception('api_nebula_js 失败')
        empty = 'window.__NEBULA_DATA__={clusters:[],nodes:[],links:[]};'
        return Response(empty, content_type='application/javascript; charset=utf-8')
    resp = Response('window.__NEBULA_DATA__=' + blob + ';',
                    content_type='application/javascript; charset=utf-8')
    resp.set_etag(etag)
    resp.headers['Cache-Control'] = 'private, max-age=120'
    return resp.make_conditional(request)


@app.route('/api/nebula')
def api_nebula():
    """星云数据底稿：只读、60s 缓存、失败降级为空底稿（前端仍能画骨架）。"""
    import nebula_data
    try:
        data = nebula_data.payload()
    except Exception:
        ru.log.exception('api_nebula 失败')
        return jsonify({'error': 'nebula unavailable'}), 503
    resp = jsonify(data)
    resp.headers['Cache-Control'] = 'private, max-age=60'
    return resp


@app.route('/api/nebula/meta')
def api_nebula_meta():
    """只发星云总览数字（节点/关系/来源数），不把 1MB 全量图发给概览页。"""
    import nebula_data
    try:
        data = nebula_data.payload()
        meta = dict(data.get('meta') or {})
        # sig/ts 让前端只凭这个小接口就能知道「抽样图内容是否真的变了」，
        # 不必每 30 秒下载 1.2MB 全图；LLM 改关系类型/权重也会换 sig。
        meta['sig'] = data.get('sig') or ''
        meta['ts'] = data.get('ts') or 0
    except Exception:
        ru.log.exception('api_nebula_meta 失败')
        return jsonify({'error': 'nebula meta unavailable'}), 503
    resp = jsonify(meta)
    resp.headers['Cache-Control'] = 'private, max-age=60'
    return resp


@app.route('/api/nebula/search')
def api_nebula_search():
    """星云页右上「检索」：按名字搜全库节点，带回邻居（1.7 万点里找没画出来的点）。

    只读、60s 索引缓存；失败返回空结果而不是 5xx —— 搜索框挂掉不该让整页变红。
    """
    import nebula_data
    q = (request.args.get('q') or '').strip()
    try:
        data = nebula_data.search(q, request.args.get('limit') or 12)
    except Exception:
        ru.log.exception('api_nebula_search 失败')
        return jsonify({'q': q, 'total': 0, 'items': [], 'error': 1})
    return jsonify(data)


@app.route('/api/nebula/tree')
def api_nebula_tree():
    """层级视图的树骨架：对话记录（来源→主题）与业务文档（星系→目录）。

    只发名字/篇数，文档列表按节点懒加载（见 /api/nebula/list），
    否则 9,674 条 path 一次塞进页面，手机端光解析就要几百毫秒。
    """
    import nebula_tree as NT
    try:
        data = NT.build()
    except Exception:
        ru.log.exception('api_nebula_tree 失败')
        return jsonify({'domains': [], 'error': 1}), 503
    resp = jsonify(data)
    resp.headers['Cache-Control'] = 'private, max-age=120'
    return resp


@app.route('/api/nebula/list')
def api_nebula_list():
    """某个树节点下的文档（分页 + 本级筛选）。node 形如 biz/g07、conv/dsh/t3。"""
    import nebula_tree as NT
    node = (request.args.get('node') or '').strip()
    if not re.fullmatch(r'[a-z]+(?:/[^/]{1,80}){0,2}', node or ''):
        return jsonify({'error': 'node 不合法', 'items': [], 'total': 0}), 400
    try:
        offset = max(0, int(request.args.get('offset') or 0))
    except ValueError:
        offset = 0
    try:
        limit = min(120, max(1, int(request.args.get('limit') or 40)))
    except ValueError:
        limit = 40
    q = (request.args.get('q') or '')[:60]
    try:
        return jsonify(NT.list_docs(node, q, offset, limit))
    except Exception:
        ru.log.exception('api_nebula_list 失败')
        return jsonify({'error': 1, 'items': [], 'total': 0}), 503


@app.route('/api/nebula/doc')
def api_nebula_doc():
    """单篇文档的卡片信息（归属 + 图谱邻居），不返回正文。"""
    import nebula_tree as NT
    src = (request.args.get('src') or '')[:400]
    # 找不到原文件也返回 200：对话日志只有索引，卡片仍要能显示归属和邻居，
    # 前端再根据 exists=false 决定「阅读」是读索引正文还是提示无文件。
    try:
        return jsonify(NT.doc_meta(src))
    except Exception:
        ru.log.exception('api_nebula_doc 失败')
        return jsonify({'error': 1, 'path': src}), 503


@app.route('/api/nebula/detail')
def api_nebula_detail():
    """详细页：归属链 + 同主题兄弟 + 共用实体 + 相似文档 + 正文摘要。

    2026-12-11 用户：「到最后这个详细页的时候就还是有问题……关联性也没有」。
    旧 /api/nebula/doc 只给 12 个「名字+类型」，既点不动也不说依据；这里把三口径
    （同主题 / 共用实体 / 图谱直连）一次给全，前端才能把关联点得下去。
    """
    import nebula_tree as NT
    src = (request.args.get('src') or '')[:400]
    if not src:
        return jsonify({'error': 'src 必填'}), 400
    try:
        return jsonify(NT.doc_detail(src))
    except Exception:
        ru.log.exception('api_nebula_detail 失败')
        return jsonify({'error': 1, 'path': src}), 503


@app.route('/api/nebula/entity')
def api_nebula_entity():
    """某个实体/概念连着的文档清单（点详细页里的「共用实体」进来）。"""
    import nebula_tree as NT
    eid = (request.args.get('id') or '')[:200]
    try:
        return jsonify(NT.entity_docs(eid, 40))
    except Exception:
        ru.log.exception('api_nebula_entity 失败')
        return jsonify({'error': 1, 'items': [], 'total': 0}), 503


@app.route('/api/nebula/doc/view')
def api_nebula_doc_view():
    """文档正文的网页预览（docx→HTML / xlsx→表格 / md），只读、不下载。"""
    import nebula_tree as NT
    src = (request.args.get('src') or '')[:400]
    p = NT.doc_file(src)
    if not p:
        # 对话日志只有索引没有原文件：从向量库把 chunk 拼回来，照样能读
        txt = NT.doc_text(src) if src else ''
        if not txt:
            return Response('<meta charset="utf-8"><p style="font:15px sans-serif;padding:24px">'
                            '这篇文档只进了索引（向量库），没有可打开的副本。</p>',
                            status=404, content_type='text/html; charset=utf-8')
        body = ('<meta charset="utf-8"><style>'
                'body{margin:0;padding:24px 22px 60px;background:#fff;color:#1b2430;'
                'font:15px/1.85 -apple-system,"PingFang SC","Noto Sans SC",sans-serif}'
                'h1{font-size:17px;margin:0 0 14px;color:#0f1a2a}'
                '.kbt{white-space:pre-wrap;word-break:break-word}'
                '.note{font-size:12px;color:#7a8ba3;margin:0 0 16px}'
                '</style><h1>%s</h1><p class="note">索引里的原文（没有独立文件）：会话日志按 chunk 顺序拼回。</p>'
                '<div class="kbt">%s</div>') % (
                    __import__('html').escape(os.path.basename(src)),
                    __import__('html').escape(txt))
        return Response(body, mimetype='text/html; charset=utf-8')
    try:
        import doc_preview as DP
        inner, _text = DP.render(p)
    except ValueError as e:
        return Response('<meta charset="utf-8"><p style="font:15px sans-serif;padding:24px">'
                        '这种格式暂不支持网页预览：%s</p>' % str(e)[:120],
                        status=415, content_type='text/html; charset=utf-8')
    except Exception as e:  # noqa: BLE001
        ru.log.warning('nebula 文档预览失败 %s: %s', p, e)
        return Response('<meta charset="utf-8"><p style="font:15px sans-serif;padding:24px">'
                        '转换失败：%s</p>' % str(e)[:160],
                        status=500, content_type='text/html; charset=utf-8')
    return Response(DP.paper(os.path.basename(p), inner, '在线预览 · 原文在知识中枢本机'),
                    mimetype='text/html; charset=utf-8')


# ── 同一批数据的「非 /api」入口 ────────────────────────────────────────
# 2026-12-11 用户在手机上只看到页面骨架、一个卫星都没有：说明 /api/nebula/tree 没取到。
# 手机多半是经反向代理/内网穿透进来的，而不少网关会把 /api/ 前缀当成「后端接口」拦掉。
# 这些别名用的是同一套视图函数，路径在 /nebula/ 之下（页面本身就在这个前缀下，必通）。
@app.route('/nebula/data/tree.json')
def nebula_data_tree():
    return api_nebula_tree()


@app.route('/nebula/data/list')
def nebula_data_list():
    return api_nebula_list()


@app.route('/nebula/data/detail')
def nebula_data_detail():
    return api_nebula_detail()


@app.route('/nebula/data/entity')
def nebula_data_entity():
    return api_nebula_entity()


@app.route('/nebula/data/graph.json')
def nebula_data_graph():
    return api_nebula()


@app.route('/nebula/data/doc')
def nebula_data_doc():
    return api_nebula_doc()


@app.route('/nebula/data/view')
def nebula_data_view():
    return api_nebula_doc_view()


@app.route('/nebula/data/relations.json')
def nebula_data_relations():
    return api_nebula_relations()


# 再给一组「两段、无扩展名」的入口：2026-12-11 手机实测 /api/nebula/tree 与
# /nebula/data/tree.json 都是 404，而 /nebula/nexus（两段、无点）正常 —— 网关多半只放两段。
@app.route('/nebula/tree')
def nebula_two_tree():
    return api_nebula_tree()


@app.route('/nebula/list')
def nebula_two_list():
    return api_nebula_list()


@app.route('/nebula/detail')
def nebula_two_detail():
    return api_nebula_detail()


@app.route('/nebula/entity')
def nebula_two_entity():
    return api_nebula_entity()


@app.route('/nebula/graph')
def nebula_two_graph():
    return api_nebula()


@app.route('/nebula/doc')
def nebula_two_doc():
    return api_nebula_doc()


@app.route('/nebula/view')
def nebula_two_view():
    return api_nebula_doc_view()


@app.route('/api/nebula/relations')
def api_nebula_relations():
    """关系层样例：带类型/方向/依据的 6 条边（关系视图的最小可用数据）。"""
    import nebula_tree as NT
    try:
        return jsonify(NT.relations())
    except Exception:
        ru.log.exception('api_nebula_relations 失败')
        return jsonify({'docs': [], 'edges': [], 'error': 1}), 503


@app.route('/manifest.webmanifest')
def webmanifest():
    """PWA 清单: 让浏览器/手机可以「添加到主屏幕」，点图标即全屏打开知识中枢。"""
    m = {
        'name': '知识中枢',
        'short_name': '知识中枢',
        'description': 'LLM Wiki 企业知识库 · 检索、浏览、沉淀',
        # 相对路径：反代到 /kb/ 子路径时，'./' 解析为 /kb/，写死 '/' 会打开域名根
        'start_url': './',
        'scope': './',
        'display': 'standalone',
        'orientation': 'any',
        'background_color': '#050505',
        'theme_color': '#030303',
        'lang': 'zh-CN',
        'icons': [
            {'src': '/static/icon-192.png?v=20261215', 'sizes': '192x192', 'type': 'image/png'},
            {'src': '/static/icon-512.png?v=20261215', 'sizes': '512x512', 'type': 'image/png'},
            {'src': '/static/icon-maskable-512.png?v=20261215', 'sizes': '512x512',
             'type': 'image/png', 'purpose': 'maskable'},
        ],
    }
    return Response(json.dumps(m, ensure_ascii=False),
                    content_type='application/manifest+json; charset=utf-8')


def _collect_health_snapshot():
    """索引侧指标（慢的一坨）：文档/块/节点/边。只在后台线程或首次请求时调用。"""
    st = wiki.stats()
    g = get_graph()
    try:
        workdocs = count_workdocs()
    except Exception:
        workdocs = 0
    return {'docs': workdocs, 'index_sources': st.get('sources', 0),
            'chunks': st.get('chunks', 0),
            'nodes': len(g['nodes']), 'edges': len(g['edges'])}


def _health_refresher():
    while True:
        try:
            d = _collect_health_snapshot()
            with _health_snap_lock:
                _health_snap['data'] = d
                _health_snap['ts'] = time.time()
        except Exception:
            ru.log.exception('health 快照刷新失败（沿用上一份）')
        # 顺手预热知识库列表：首次进 Wiki 页要扫文档清单+知识页，冷缓存约 5s，
        # 后台每 30s 刷一次后，用户点进去基本都是 0.1s 级。
        try:
            _library_items()
        except Exception:
            pass
        # 文档管理的目录树/状态也要预热：冷缓存第一次进页要扫 2.2k 目录 + 8.5k 文件
        try:
            import docindex as _di
            _di.ensure_snapshot(block=True)
            _di.status_map()
        except Exception:
            pass
        time.sleep(HEALTH_SNAP_TTL)


def _ensure_health_thread():
    global _health_thread_started
    if _health_thread_started:
        return
    with _health_snap_lock:
        if _health_thread_started:
            return
        _health_thread_started = True
    threading.Thread(target=_health_refresher, daemon=True,
                     name='health-snap').start()


@app.route('/health')
@app.route('/api/health')
def health():
    _ensure_health_thread()
    with _health_snap_lock:
        data = _health_snap['data']
        age = round(time.time() - _health_snap['ts'], 1) if data else None
    try:
        rss_mb = int(open('/proc/self/status', encoding='utf-8').read()
                     .split('VmRSS:')[1].split('kB')[0].strip()) // 1024
    except Exception:
        rss_mb = None
    if data is None:                      # 进程刚起来、后台还没跑完第一轮
        # ADR-66: 预热期（前 3 分钟）不阻塞。以前这里会同步去查 LanceDB，冷启动要
        # 十几秒才返回 —— 端口其实早就 listen 了，但守护和反代按 5s 超时判它
        # "无响应"，刚起的进程就被当成挂死。现在预热期直接回 200 + warming，
        # 让调用方知道"活着，在热身"；3 分钟后再没有快照才是真有问题，那时才走
        # 同步采集（保持原来的兜底语义）。
        if time.time() - START_TIME < 180:
            return jsonify({'status': 'ok', 'service': 'rag-stack', 'warming': True,
                            'docs': None, 'chunks': None, 'nodes': None, 'edges': None,
                            'uptime_s': round(time.time() - START_TIME, 1),
                            'rss_mb': rss_mb, 'stats_age_s': None,
                            'time': time.strftime('%Y-%m-%d %H:%M:%S'),
                            'owner': config.OWNER, 'version': config.VERSION,
                            'copyright': config.COPYRIGHT,
                            'wechat': config.WECHAT, 'mobile': config.MOBILE})
        try:
            data = _collect_health_snapshot()
            age = 0.0
            with _health_snap_lock:
                _health_snap['data'] = data
                _health_snap['ts'] = time.time()
        except Exception as e:
            return jsonify({'status': 'error', 'error': str(e)[:200]}), 503
    return jsonify({'status': 'ok', 'service': 'rag-stack',
                    'docs': data['docs'], 'index_sources': data.get('index_sources', 0),
                    'chunks': data['chunks'],
                    'nodes': data['nodes'], 'edges': data['edges'],
                    'uptime_s': round(time.time() - START_TIME, 1),
                    'rss_mb': rss_mb, 'stats_age_s': age,
                    'time': time.strftime('%Y-%m-%d %H:%M:%S'),
                    'owner': config.OWNER, 'version': config.VERSION,
                    'copyright': config.COPYRIGHT,
                    'wechat': config.WECHAT, 'mobile': config.MOBILE})


@app.route('/api/about')
def api_about():
    """版权/归属信息：设置页「关于与版权」卡与页脚都从这里取，改一处全站生效。"""
    return jsonify({
        'ok': True,
        'owner': config.OWNER,
        'org': config.ORG,
        'product': config.PRODUCT,
        'version': config.VERSION,
        'copyright': config.COPYRIGHT,
        'copyright_line': config.copyright_text(with_contact=True),
        'commit': APP_COMMIT,
        'wechat': config.WECHAT,
        'mobile': config.MOBILE,
        'contact': config.contact_text(),
        'license': config.LICENSE_TEXT + '；可自由使用、修改、分发，保留版权声明即可（见仓库 LICENSE）。',
        'endpoints': ['/api/health', '/api/version', '/api/about', '/api/update/status'],
    })


@app.route('/api/version')
def api_version():
    """极简版本接口：/api/about 的 endpoints 列了它，实际一直 404（DATA-13）。

    给看护/升级脚本一个不必解析整份 about 的稳定入口；字段只增不减。
    """
    return jsonify({'ok': True, 'product': config.PRODUCT,
                    'version': config.VERSION, 'owner': config.OWNER,
                    'commit': APP_COMMIT,
                    'time': time.strftime('%Y-%m-%d %H:%M:%S')})


@app.route('/api/stats')
def api_stats():
    return jsonify(get_all_stats())


@app.route('/api/graph')
def api_graph():
    data = graph_bytes()
    with _graph_lock:
        etag = _graph_cache.get('etag') or ru.etag_of(data)
    if request.headers.get('If-None-Match') == etag:
        return Response(status=304, headers={'ETag': etag})
    use_gzip = 'gzip' in (request.headers.get('Accept-Encoding') or '').lower()
    body = graph_gzip(data) if use_gzip else data
    resp = Response(body, mimetype='application/json')
    resp.headers['ETag'] = etag
    resp.headers['Cache-Control'] = 'private, max-age=15'
    resp.headers['Vary'] = 'Accept-Encoding'
    if use_gzip:
        resp.headers['Content-Encoding'] = 'gzip'
    return resp


@app.route('/api/writing/run', methods=['POST'])
def api_writing_run():
    """文稿智能体六步流水线：解析 → 多库检索 → 初稿 → 自检 → 修订 → 打包。

    写作是慢活（检索+多轮模型调用），默认同步返回完整报告；sync=false 时
    后台跑、立刻回 run_id，前端轮询 /api/writing/runs/<id>。
    """
    if not _rate_ok('write:' + (request.remote_addr or '?'), limit=10, window=60):
        return jsonify({'ok': False, 'error': '写作请求过于频繁，请稍后再试'}), 429
    body = request.get_json(silent=True) or {}
    q = str(body.get('q') or '').strip()
    if not q:
        return jsonify({'ok': False, 'error': '任务不能为空'}), 400
    if len(q) > 800:
        return jsonify({'ok': False, 'error': '任务描述过长(最多800字)'}), 400
    hints = body.get('hints') if isinstance(body.get('hints'), dict) else None
    use_llm = bool(body.get('use_llm', True))
    sync = bool(body.get('sync', True))
    try:
        import writing_v2.pipeline as WPL
    except Exception as e:  # noqa: BLE001
        return jsonify({'ok': False, 'error': '写作流水线不可用: %s' % str(e)[:120]}), 500

    if sync:
        t = time.time()
        rep = WPL.run_task(q, hints=hints, use_llm=use_llm)
        rep['elapsed_ms'] = round((time.time() - t) * 1000, 1)
        return jsonify({'ok': bool(rep.get('ok')), 'report': rep})

    run_ids = _WRITING_RUNS

    def _work():
        try:
            run_ids['last'] = WPL.run_task(q, hints=hints, use_llm=use_llm)
        except Exception as e:  # noqa: BLE001
            run_ids['last'] = {'ok': False, 'reason': str(e)[:200]}

    th = threading.Thread(target=_work, name='writing-v2', daemon=True)
    th.start()
    return jsonify({'ok': True, 'started': True,
                    'hint': '稍后用 /api/writing/last 取结果'})


@app.route('/api/writing/last')
def api_writing_last():
    rep = (_WRITING_RUNS or {}).get('last') or {}
    return jsonify({'ok': bool(rep.get('ok')), 'report': rep})


@app.route('/api/writing/runs/<run_id>')
def api_writing_run_get(run_id):
    try:
        import writing_v2.pipeline as WPL
        rep = WPL.resume(run_id)
    except Exception as e:  # noqa: BLE001
        return jsonify({'ok': False, 'error': str(e)[:120]}), 500
    if not rep:
        return jsonify({'ok': False, 'error': '没有这次运行记录'}), 404
    return jsonify({'ok': True, 'report': rep})


_WRITING_RUNS = {}


_DL_KEYS = {
    'docx': ('定稿文稿',
             'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
    'audit_xlsx': ('合规差异核查表',
                   'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    'pending_md': ('待人工确认疑点清单', 'text/markdown'),
    'materials_md': ('素材索引清单', 'text/markdown'),
}


@app.route('/api/dl')
def api_dl():
    """交付物下载：?run=<run_id>&f=<docx|audit_xlsx|pending_md|materials_md>。

    对话里原先印的是服务器绝对路径（/vol2/@appdata/.../方案_定稿.docx）——手机上既点不开
    也下不下来，等于四件交付物交不出去。这里只认运行记录 outputs 里登记过的四个键，
    不接受任意路径，免得变成读整台服务器的口子。
    """
    run_id = (request.args.get('run') or '').strip()
    key = (request.args.get('f') or '').strip()
    if not re.fullmatch(r'\d{8}_\d{6}_[0-9a-f]{6}', run_id or ''):
        return jsonify({'ok': False, 'error': 'run 不合法'}), 400
    if key not in _DL_KEYS:
        return jsonify({'ok': False, 'error': 'f 不合法'}), 400
    rec = os.path.join(config.DATA_DIR, 'writing_v2', 'runs', run_id + '.json')
    try:
        with open(rec, encoding='utf-8') as f:
            outs = (json.load(f).get('outputs') or {})
    except Exception:  # noqa: BLE001 记录不存在/坏了都当没有
        return jsonify({'ok': False, 'error': '没有这次运行记录'}), 404
    path = outs.get(key) or ''
    if not path or not os.path.isfile(path):
        return jsonify({'ok': False, 'error': '文件不在了'}), 404
    return send_file(path, as_attachment=True, download_name=os.path.basename(path),
                     mimetype=_DL_KEYS[key][1])


def _run_outputs(run_id: str) -> dict:
    """读某次运行的交付物登记表（只读 outputs，不理解文件内容）。"""
    rec = os.path.join(config.DATA_DIR, 'writing_v2', 'runs', run_id + '.json')
    with open(rec, encoding='utf-8') as f:
        return (json.load(f).get('outputs') or {})


@app.route('/api/out')
def api_out():
    """交付物在线预览：?run=<run_id>&f=<键>&fmt=html|text。

    用户 2026-12-08 的原话是「文件要能打开啊，就是怎么打开……远程不在同一个 IP 段
    打开这个文件是有困难的」。手机上真正可行的不是下载，是**就在这一页里看**：
    docx→HTML（mammoth）、xlsx→表格（openpyxl）、md→Markdown，全部同源返回，
    不引第三方服务，也不把服务器路径暴露给前端。
    """
    run_id = (request.args.get('run') or '').strip()
    key = (request.args.get('f') or '').strip()
    fmt = (request.args.get('fmt') or 'html').strip().lower()
    if not re.fullmatch(r'\d{8}_\d{6}_[0-9a-f]{6}', run_id or ''):
        return jsonify({'ok': False, 'error': 'run 不合法'}), 400
    if key not in _DL_KEYS:
        return jsonify({'ok': False, 'error': 'f 不合法'}), 400
    try:
        outs = _run_outputs(run_id)
    except Exception:  # noqa: BLE001 记录不存在/坏了都当没有
        return jsonify({'ok': False, 'error': '没有这次运行记录'}), 404
    path = outs.get(key) or ''
    if not path or not os.path.isfile(path):
        return jsonify({'ok': False, 'error': '文件不在了'}), 404
    try:
        import doc_preview as DP
        inner, text = DP.render(path)
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:  # noqa: BLE001 转换失败要说清，不能让预览框一片白
        ru.log.warning('交付物预览失败 %s: %s', path, e)
        return jsonify({'ok': False,
                        'error': '这个文件转不成网页：%s' % str(e)[:120]}), 500
    if fmt == 'text':
        return Response(text or '', mimetype='text/plain; charset=utf-8',
                        headers={'Cache-Control': 'no-store'})
    title = os.path.basename(path)
    note = ''
    if key == 'audit_xlsx':
        note = ('核查表：原文片段 → 规范原文 → 问题 → 建议。'
                '列多时表格可左右滑动；在线预览最多 200 行，全文请下载。')
    return Response(DP.paper(title, inner, note), mimetype='text/html; charset=utf-8',
                    headers={'Cache-Control': 'no-store'})


def _dl_links(rep):
    """四件交付物 → 前端可点的一条：点标题看在线预览，点 ⬇ 下载。

    2026-12-08 用户反馈：手机在微信里点下载多半只预览甚至被拦，
    「文件要能打开」才是真需求。所以每条同时给 preview（在线看）和 url（下载）。
    """
    run_id = (rep or {}).get('run_id') or ''
    outs = (rep or {}).get('outputs') or {}
    if not run_id:
        return []
    files = []
    for key in _DL_KEYS:
        p = outs.get(key) or ''
        try:
            size = os.path.getsize(p) if p and os.path.isfile(p) else 0
        except OSError:
            size = 0
        if not size:
            continue
        files.append({'key': key, 'label': _DL_KEYS[key][0],
                      'name': os.path.basename(p), 'size': size,
                      'url': '/api/dl?run=%s&f=%s' % (run_id, key),
                      'preview': '/api/out?run=%s&f=%s' % (run_id, key)})
    return files


def _writing_answer(rep, q):
    """把流水线报告转成对话窗口能直接读的一段话（附交付物路径）。"""
    if not rep.get('ok'):
        return {'ok': False, 'mode': 'writing',
                'answer': '这次没能出稿：%s' % (rep.get('reason') or '未知原因'),
                'report': rep}
    outs = rep.get('outputs') or {}
    spec = rep.get('spec') or {}
    mats = rep.get('materials') or {}
    aud = rep.get('audit') or {}
    pv = []
    for r in aud.get('rows_preview') or []:
        # 「素材里找不到依据」已经在下面「待你确认」里逐条列过，这里不再重复占位，
        # 否则同一件事说两遍，看着像查出好几条规范问题。
        if r.get('无依据') or '找不到依据' in str(r.get('不符合点') or ''):
            continue
        pv.append('- [%s] %s → %s' % (r.get('来源库'), r.get('不符合点'),
                                      r.get('修改建议')))
    prov_n = int(rep.get('provided_count') or 0)
    wf = rep.get('workflow') or {}
    fin = wf.get('final') or {}
    gate_txt = {'pass': '终审通过', 'needs_revision': '终审未通过（已打回重改，仍有未闭环项）',
                'skipped': '终审未执行'}.get(str(fin.get('verdict') or ''), '终审未执行')
    lines = [
        '已按工作流跑完（起草 → 审核修改润色 → 终审校核审计）。正文就在上面，可直接复制；'
        '四件文件在下面点开看，不用下载。',
        '',
        '**工作流**：%s｜%s｜审稿 %s 轮' % (
            wf.get('name') or '通用公文工作流', gate_txt, wf.get('review_rounds') or 1),
        '**任务解析**：%s｜体裁：%s｜受众：%s' % (spec.get('task_type'),
                                          spec.get('genre'), spec.get('audience')),
        '**你提供的资料**：%s' % (('%d 条，已作为第一优先素材参与写作' % prov_n)
                                if prov_n else '本次没有（只用知识库素材）'),
        '**素材**：共 %s 条（%s）；关闭未用的库：%s；口径冲突 %s 处' % (
            mats.get('total'), '、'.join(mats.get('libs_used') or ['无']),
            '、'.join(mats.get('libs_disabled') or ['无']), mats.get('conflicts')),
    ]
    _win = spec.get('time_window') or {}
    if _win:
        if _win.get('mode') == 'conv':
            lines.append('**时间范围**：%s；只从「%s」取料' % (
                _win.get('label') or '', _win.get('source') or '对话记录'))
            _days = _win.get('days') or []
            if _days:
                # 用户要的是「哪天的记录里有相关内容，先列出来」：按天报块数与时点
                lines.append('**对话命中**：%s（共 %s 块 / %s 个文档，取样 %s 条进稿）' % (
                    '；'.join('%s · %s 块%s' % (
                        d.get('date'), d.get('chunks'),
                        ('（%s–%s）' % (d['first'], d['last']))
                        if d.get('first') and d.get('last') and d['first'] != d['last'] else
                        ('（%s）' % d['first'] if d.get('first') else ''))
                        for d in _days),
                    _win.get('available', 0), _win.get('docs', 0), _win.get('kept', 0)))
            if _win.get('fallback'):
                lines.append('**注意**：该来源在区间内没有记录，已退回最近日期 %s 条'
                             % _win.get('topped_up', 0))
        else:
            lines.append('**时间范围**：%s；区间内命中 %s 条，区间外补足 %s 条，剔除 %s 条%s'
                         % (_win.get('label') or '',
                            _win.get('kept', 0), _win.get('topped_up', 0), _win.get('dropped', 0),
                            '（区间内无一命中，已退回全库）' if _win.get('fallback') else ''))
    _names = {'docx': '定稿文稿', 'audit_xlsx': '合规差异核查表',
              'pending_md': '待人工确认疑点清单', 'materials_md': '素材索引清单'}
    _have = [v for k, v in _names.items() if outs.get(k)]
    lines += [
        '**初稿**：%s 字，其中 %s 处没有检索依据（已标红提示，需你确认）' % (
            (rep.get('draft') or {}).get('chars'),
            (rep.get('draft') or {}).get('unsupported')),
        '**自检**：合规得分 %s，查出 %s 条差异' % (aud.get('score'), aud.get('rows')),
        '**修订**：自动改 %s 处，另有 %s 处需要人工处理' % (
            (rep.get('revise') or {}).get('applied'),
            (rep.get('revise') or {}).get('skipped')),
        '',
        # 以前这里印的是 /vol2/@appdata/... 的服务器绝对路径，手机上既点不开也下不下来。
        # 现在只列名字，真正的入口是回答下面那两条（正文全文 / 四件交付物预览）。
        '交付物：%s（共 %d 件，下面可在线看或下载）' % (
            '、'.join(_have) or '未生成', len(_have)),
    ]
    if pv:
        lines += ['', '核查表要点（前几条）：'] + pv
    if rep.get('pending'):
        lines += ['', '**待你确认**：'] + ['- %s' % p for p in rep['pending']]
    if fin.get('items'):
        bad = [x for x in fin['items'] if str(x.get('verdict')) in ('fail', 'warn')]
        lines += ['', '**终审逐项**：']
        for x in fin['items'][:10]:
            mark = {'pass': '✓', 'fail': '✗', 'warn': '!'}.get(str(x.get('verdict')), '·')
            lines.append('- %s %s %s' % (mark, x.get('name'), str(x.get('note') or '')[:40]))
    return {'ok': True, 'mode': 'writing', 'answer': '\n'.join(lines),
            'files': _dl_links(rep),
            # 定稿正文：直接铺在对话框里（用户 2026-12-08：「应该在对话框里把原文打出来」）。
            # 文件仍然打包，但「能不能打开文件」不该再是读稿的前提。
            'body': rep.get('final_text') or '',
            # evidence 是给「看依据」用的：引了哪些素材（含摘录/锚点/标准号、
            # 是否真的进了定稿）+ 核查表逐条对的是哪句。以前这里是空列表，
            # 用户出稿后找不到「它到底引用了啥」。
            'evidence': rep.get('evidence') or {},
            'report': rep,
            'workflow': wf, 'steps': rep.get('steps') or [],
            'gate': {'draft': (wf.get('draft_gate') or {}).get('pass'),
                     'review': (wf.get('review_gate') or {}).get('pass'),
                     'final': fin.get('verdict')},
            'outputs': outs, 'run_id': rep.get('run_id')}


# ---------- 派活（六步流水线）的异步收单与取件 ----------
# 一次出稿 60~90 秒。旧做法是让浏览器举着一条 /api/ask 连接等到底，
# 中间任何一跳超时（飞牛远程接入、手机 4G/5G 切网、微信内嵌浏览器）都会把连接掐断，
# 前端只拿到半截回包 → “问答请求失败：响应不是合法 JSON”。
# 现在改成：POST 立刻返回 task_id（亚秒级），前端每 2 秒 GET 一次取进度/结果。
ASK_JOBS = {}
ASK_JOB_LOCK = threading.Lock()
ASK_JOB_TTL = 3600           # 结果留一小时，够用户来回切页面再取


def _ask_job_gc(now=None):
    now = now or time.time()
    with ASK_JOB_LOCK:
        for k, v in list(ASK_JOBS.items()):
            if now - float(v.get('t0') or now) > ASK_JOB_TTL:
                ASK_JOBS.pop(k, None)


def _ask_task_sync(q, provided, sid, kind, t0):
    """同步跑一次流水线（供 /api/ask 带 sync=true 的内部调用与自测）。"""
    import writing_v2.pipeline as WPL
    import agent_flow
    _wid = ''
    try:
        import agent_materials as _AM
        _wid = _AM.work_id_of(sid) if sid else ''
    except Exception:                               # noqa: BLE001
        _wid = ''
    rep = WPL.run_task(q, hints={'provided': provided, 'sid': sid,
                                 'work_id': _wid})
    d = _writing_answer(rep, q)
    if not d.get('ok'):
        # 流水线拒稿（无素材/解析失败）不是接口错误：把原因当回答展示，
        # 用户能看到「卡在哪一步、缺什么」，而不是一句「请求失败」。
        d['ok'] = True
        d['writing_failed'] = True
    d['trace'] = agent_flow.writing_trace(rep)
    d['flow'] = 'write'
    d['intent'] = kind
    d['provided_count'] = len(provided)
    d['elapsed_ms'] = round((time.time() - t0) * 1000, 1)
    return d


def _ask_job_run(tid, q, provided, sid, kind, t0):
    try:
        d = _ask_task_sync(q, provided, sid, kind, t0)
        with ASK_JOB_LOCK:
            job = ASK_JOBS.get(tid)
            if job is not None:
                job.update(status='done', result=d, finished=time.time())
    except Exception as e:                          # noqa: BLE001
        ru.log.warning('写作流水线失败（异步）: %s', e)
        with ASK_JOB_LOCK:
            job = ASK_JOBS.get(tid)
            if job is not None:
                job.update(status='error', error=str(e)[:300],
                           finished=time.time())


def _ask_job_start(q, provided, sid, kind):
    _ask_job_gc()
    tid = os.urandom(8).hex()
    t0 = time.time()
    with ASK_JOB_LOCK:
        ASK_JOBS[tid] = {'status': 'running', 't0': t0, 'q': q[:120],
                         'sid': sid, 'result': None, 'error': ''}
    threading.Thread(target=_ask_job_run, args=(tid, q, provided, sid, kind, t0),
                     name='ask-job-' + tid, daemon=True).start()
    return tid


@app.route('/api/ask_result')
def api_ask_result():
    """取派活进度/结果：status=running|done|error。"""
    tid = (request.args.get('tid') or '').strip()
    with ASK_JOB_LOCK:
        job = ASK_JOBS.get(tid)
        if not job:
            return jsonify({'ok': False, 'error': '任务不存在或已过期'}), 404
        out = {'ok': True, 'status': job.get('status'),
               'elapsed_ms': round((time.time() - float(job.get('t0') or time.time())) * 1000)}
        if job.get('status') == 'done':
            out['result'] = job.get('result')
        elif job.get('status') == 'error':
            out['error'] = job.get('error') or '出稿失败'
    return jsonify(out)


@app.route('/api/ask', methods=['POST'])
def api_ask():
    """基于证据的 LLM 问答（带引用、多轮、过滤、用户提供的资料）。

    2026-12-06 起按意图分流：问知识 → 向量检索 + 证据合成；
    派活 → writing_v2 六步流水线（资料提供区给的材料排第一位）。
    2026-12-08 起派活默认异步收单（返回 task_id，前端轮询 /api/ask_result），
    避免长时间举着连接被中间网关掐断。
    """
    if not _rate_ok('ask2:' + (request.remote_addr or '?'), limit=40, window=60):
        return jsonify({'ok': False, 'error': '提问过于频繁, 请稍后再试'}), 429
    body = request.get_json(silent=True) or {}
    q = str(body.get('q') or '').strip()
    if not q:
        return jsonify({'ok': False, 'error': '问题不能为空'}), 400
    if len(q) > 500:
        return jsonify({'ok': False, 'error': '问题过长(最多500字)'}), 400
    try:
        k = int(body.get('k', 8))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'k 必须是整数'}), 400
    k = max(3, min(k, 14))
    history = body.get('history') if isinstance(body.get('history'), list) else []
    filters = body.get('filters') if isinstance(body.get('filters'), dict) else None
    sid = str(body.get('sid') or '').strip()[:64]
    provided = []
    if sid:
        try:
            import agent_materials
            provided = agent_materials.as_evidence(sid, q, k=4)
        except Exception as e:                      # noqa: BLE001
            ru.log.warning('读取用户提供的资料失败: %s', e)
    t = time.time()
    # 派活：六步流水线（不许直接吐一段稿子）。写坏了回退问答，不影响提问。
    try:
        import writing_v2.intent as WI
        kind = WI.classify(q)
    except Exception:                               # noqa: BLE001
        kind = {'is_task': False}
    if kind.get('is_task') and body.get('writing', True) is not False:
        # 派活默认走「先收单、后轮询」：六步流水线要 60~90 秒，
        # 让浏览器举着一条连接干等这么久，中间任何一跳（远程接入、手机切网、
        # 微信内嵌浏览器）都会把它掐断——前端就只拿到半截回包，报「响应不是合法 JSON」。
        # 2026-12-08 用户手机端实测：服务端 200 出稿成功，页面却报 JSON 非法。
        if body.get('sync') is True:
            try:
                return jsonify(_ask_task_sync(q, provided, sid, kind, t))
            except Exception as e:                  # noqa: BLE001
                ru.log.warning('写作流水线失败，回退问答: %s', e)
        else:
            tid = _ask_job_start(q, provided, sid, kind)
            return jsonify({'ok': True, 'async': True, 'task_id': tid,
                            'flow': 'write', 'intent': kind,
                            'provided_count': len(provided),
                            'hint': '六步流水线已开始，出稿后自动显示'})
    try:
        import qa_engine
        d = qa_engine.answer(q, k=k, history=history, filters=filters,
                             provided=provided)
        d['flow'] = 'ask'
        d['intent'] = kind
        return jsonify(d)
    except Exception as e:
        ru.log.exception('ask failed')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500

# ---------- 资料提供区（会话级补充资料） ----------
def _pb_sid():
    return str((request.get_json(silent=True) or {}).get('sid')
               or request.form.get('sid') or request.args.get('sid') or '').strip()[:64]


@app.route('/api/agent/materials', methods=['GET'])
def api_pm_list():
    try:
        import agent_materials
        return jsonify({'ok': True, **agent_materials.summary(_pb_sid() or 'anon')})
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('列资料失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/agent/materials/text', methods=['POST'])
def api_pm_text():
    """粘贴的文字：会议记录、通知原文、初稿片段都可以直接贴。"""
    body = request.get_json(silent=True) or {}
    sid = _pb_sid() or 'anon'
    text = str(body.get('text') or '')
    if not text.strip():
        return jsonify({'ok': False, 'error': '内容不能为空'}), 400
    if len(text) > 400000:
        return jsonify({'ok': False, 'error': '单份最多 40 万字，请拆分'}), 400
    try:
        import agent_materials
        # name 留空 ⇒ agent_materials 自动取正文首行起名（用户要求不要手填名字）
        it = agent_materials.add_text(sid, str(body.get('name') or ''), text)
        return jsonify({'ok': True, 'item': it, **agent_materials.summary(sid)})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('添加资料失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/agent/materials/upload', methods=['POST'])
def api_pm_upload():
    """上传文件：docx / pdf / pptx / xlsx / txt / md / csv，单份 20MB。"""
    sid = _pb_sid() or 'anon'
    files = request.files.getlist('file') or request.files.getlist('files')
    if not files:
        return jsonify({'ok': False, 'error': '没有收到文件'}), 400
    import agent_materials
    added, failed = [], []
    for f in files[:10]:
        try:
            added.append(agent_materials.public(
                agent_materials.add_file(sid, f.filename, f.read())))
        except ValueError as e:
            failed.append({'name': f.filename, 'error': str(e)})
        except Exception as e:                       # noqa: BLE001
            ru.log.exception('上传资料失败')
            failed.append({'name': f.filename, 'error': str(e)[:160]})
    if not added and failed:
        return jsonify({'ok': False, 'error': failed[0]['error']}), 400
    return jsonify({'ok': True, 'added': added, 'failed': failed,
                    **agent_materials.summary(sid)})


@app.route('/api/agent/materials/remove', methods=['POST'])
def api_pm_remove():
    sid = _pb_sid()
    body = request.get_json(silent=True) or {}
    iid = str(body.get('id') or '')
    if not sid or not iid:
        return jsonify({'ok': False, 'error': '缺少 sid 或 id'}), 400
    import agent_materials
    ok = agent_materials.remove(sid, iid)
    return jsonify({'ok': ok, **agent_materials.summary(sid)})


@app.route('/api/agent/materials/toggle', methods=['POST'])
def api_pm_toggle():
    sid = _pb_sid()
    body = request.get_json(silent=True) or {}
    iid = str(body.get('id') or '')
    if not sid or not iid:
        return jsonify({'ok': False, 'error': '缺少 sid 或 id'}), 400
    import agent_materials
    ok = agent_materials.set_enabled(sid, iid, bool(body.get('enabled', True)))
    return jsonify({'ok': ok, **agent_materials.summary(sid)})


@app.route('/api/agent/materials/clear', methods=['POST'])
def api_pm_clear():
    sid = _pb_sid()
    if not sid:
        return jsonify({'ok': False, 'error': '缺少 sid'}), 400
    import agent_materials
    n = agent_materials.clear(sid)
    return jsonify({'ok': True, 'removed': n, **agent_materials.summary(sid)})


@app.route('/api/agent/materials/archive', methods=['GET'])
def api_pm_archive():
    """资料档案：跨对话长期保留的历史材料（可再挂回当前对话）。"""
    try:
        import agent_materials
        items = agent_materials.archive_list(200)
        return jsonify({'ok': True, 'items': items, 'count': len(items)})
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('列档案失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/agent/materials/archive/add', methods=['POST'])
def api_pm_archive_add():
    """把档案里的一份材料重新挂到当前对话。"""
    sid = _pb_sid()
    body = request.get_json(silent=True) or {}
    aid = str(body.get('id') or '')
    if not sid or not aid:
        return jsonify({'ok': False, 'error': '缺少 sid 或档案 id'}), 400
    try:
        import agent_materials
        it = agent_materials.archive_restore(sid, aid)
        return jsonify({'ok': True, 'item': it, **agent_materials.summary(sid)})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('挂回档案失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/agent/materials/archive/remove', methods=['POST'])
def api_pm_archive_remove():
    body = request.get_json(silent=True) or {}
    aid = str(body.get('id') or '')
    if not aid:
        return jsonify({'ok': False, 'error': '缺少档案 id'}), 400
    import agent_materials
    ok = agent_materials.archive_remove(aid)
    return jsonify({'ok': ok, 'count': agent_materials.archive_count()})




# ---------- 素材与成稿库 ----------
@app.route('/api/worklib/docs')
def api_worklib_docs():
    try:
        import work_library as WL
        kind = str(request.args.get('kind') or '').strip()
        limit = max(1, min(int(request.args.get('limit') or 300), 1000))
        rows = WL.docs(kind=kind, limit=limit)
        return jsonify({'ok': True, 'docs': rows, 'stats': WL.stats()})
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('素材库列表失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/worklib/doc')
def api_worklib_doc():
    try:
        import work_library as WL
        did = str(request.args.get('id') or '').strip()
        rec = WL.get(did)
        if not rec:
            return jsonify({'ok': False, 'error': '没有这份材料/成稿'}), 404
        page = {}
        try:
            page = ru.read_json(os.path.join(config.KPAGE_DIR,
                                             str(rec.get('kpage') or '') + '.json'), {}) or {}
        except Exception:                           # noqa: BLE001
            page = {}
        return jsonify({'ok': True, 'doc': rec, 'page': page,
                        'work': WL.work(rec.get('work_id') or '') or {}})
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('素材库详情失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500

@app.route('/api/agent/workflow', methods=['GET'])
def api_agent_workflow():
    """智能体的工作流程说明（两条链的真实步骤与护栏）。"""
    try:
        import agent_flow
        return jsonify({'ok': True, **agent_flow.describe()})
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('读取流程定义失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500



# ---------- 可配置工作流（问答 / 写作 各文种） ----------
@app.route('/api/agent/workflows', methods=['GET'])
def api_workflows():
    try:
        import workflow_config as WCF
        return jsonify(WCF.public())
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('读工作流配置失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/agent/workflows/save', methods=['POST'])
def api_workflows_save():
    body = request.get_json(silent=True) or {}
    try:
        import workflow_config as WCF
        d = WCF.save_flow(body.get('flow') or body)
        return jsonify({'ok': True, 'flows': d['flows'], 'updated': d.get('updated')})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('保存工作流失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/agent/workflows/delete', methods=['POST'])
def api_workflows_delete():
    body = request.get_json(silent=True) or {}
    try:
        import workflow_config as WCF
        d = WCF.delete_flow(str(body.get('id') or ''))
        return jsonify({'ok': True, 'flows': d['flows'], 'updated': d.get('updated')})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('删除工作流失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/agent/workflows/reset', methods=['POST'])
def api_workflows_reset():
    body = request.get_json(silent=True) or {}
    try:
        import workflow_config as WCF
        d = WCF.reset(str(body.get('id') or ''))
        return jsonify({'ok': True, 'flows': d['flows'], 'updated': d.get('updated')})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('恢复默认工作流失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500

@app.route('/api/materials', methods=['POST'])
def api_materials():
    """写作素材汇编：主题 -> 大纲 + 可引用事实 + 资料缺口。"""
    if not _rate_ok('mat:' + (request.remote_addr or '?'), limit=10, window=60):
        return jsonify({'ok': False, 'error': '请求过于频繁, 请稍后再试'}), 429
    body = request.get_json(silent=True) or {}
    topic = str(body.get('topic') or '').strip()
    if not topic:
        return jsonify({'ok': False, 'error': '主题不能为空'}), 400
    if len(topic) > 300:
        return jsonify({'ok': False, 'error': '主题过长(最多300字)'}), 400
    filters = body.get('filters') if isinstance(body.get('filters'), dict) else None
    try:
        sections = int(body.get('sections', 6))
    except (TypeError, ValueError):
        sections = 6
    sections = max(3, min(sections, 10))
    sid = str(body.get('sid') or '').strip()[:64]
    provided = []
    if sid:
        try:
            import agent_materials
            provided = agent_materials.as_evidence(sid, topic, k=4)
        except Exception as e:                      # noqa: BLE001
            ru.log.warning('读取用户提供的资料失败: %s', e)
    try:
        import qa_engine
        d = qa_engine.materials(topic, filters=filters, sections=sections,
                                provided=provided)
        d['flow'] = 'ask'
        d['provided_count'] = len(provided)
        return jsonify(d)
    except Exception as e:
        ru.log.exception('materials failed')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/materials/docx', methods=['POST'])
def api_materials_docx():
    """素材汇编结果导出 Word。传 data 则直接排版, 只传 topic 则先现生成。"""
    if not _rate_ok('matdocx:' + (request.remote_addr or '?'), limit=10, window=60):
        return jsonify({'ok': False, 'error': '请求过于频繁, 请稍后再试'}), 429
    body = request.get_json(silent=True) or {}
    data = body.get('data') if isinstance(body.get('data'), dict) else None
    if data is None:
        topic = str(body.get('topic') or '').strip()
        if not topic:
            return jsonify({'ok': False, 'error': '缺少 topic 或 data'}), 400
        try:
            sections = int(body.get('sections', 6))
        except (TypeError, ValueError):
            sections = 6
        filters = body.get('filters') if isinstance(body.get('filters'), dict) else None
        import qa_engine
        data = qa_engine.materials(topic, filters=filters, sections=max(3, min(sections, 10)))
    if not (data.get('outline') or data.get('facts')):
        return jsonify({'ok': False, 'error': data.get('message') or '没有可用素材'}), 400
    try:
        import docx_export
        path = docx_export.build_materials(data)
    except Exception as e:
        ru.log.exception('docx export failed')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500
    return send_file(path, as_attachment=True, download_name=os.path.basename(path),
                     mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document')


@app.route('/api/search')
def api_search():
    q = (request.args.get('q') or '').strip()
    if len(q) > 200:
        return jsonify({'ok': False, 'error': '查询过长(最多200字)'}), 400
    try:
        k = int(request.args.get('k', 8))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'k 必须是整数'}), 400
    if not (1 <= k <= 50):
        return jsonify({'ok': False, 'error': 'k 需在 1~50 之间'}), 400
    if not q:
        return jsonify({'results': [], 'query': q, 'mode': 'empty',
                        'count': 0, 'elapsed_ms': 0, 'cached': False})

    # 可选参数(向后兼容): slim=1 精简返回, max_text 限制片段长度,
    # nocache=1 跳过查询缓存, min_sim/min_bm25 覆盖相关性阈值。
    slim = (request.args.get('slim') or '').lower() in ('1', 'true', 'yes', 'on')
    nocache = (request.args.get('nocache') or '').lower() in ('1', 'true', 'yes', 'on')
    try:
        max_text = int(request.args.get('max_text', 1200))
    except (TypeError, ValueError):
        max_text = 1200
    max_text = max(100, min(4000, max_text))
    try:
        min_sim = request.args.get('min_sim')
        min_sim = float(min_sim) if min_sim not in (None, '') else None
        min_bm25 = request.args.get('min_bm25')
        min_bm25 = float(min_bm25) if min_bm25 not in (None, '') else None
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'min_sim/min_bm25 必须是数字'}), 400

    t = time.time()
    cached = False
    bm25_ready = False
    reason = None
    try:
        import hybrid_search
        meta = hybrid_search.search_hybrid_ex(q, k, min_sim=min_sim,
                                             min_bm25=min_bm25,
                                             use_cache=not nocache)
        r = meta['results']
        cached = bool(meta.get('cached'))
        bm25_ready = bool(meta.get('bm25_ready'))
        reason = meta.get('reason')
        mode = 'hybrid'
    except Exception as e:
        ru.log.warning('混合检索失败, 回退向量检索: %s', e)
        r = wiki.search(q, k)
        # 回退路径同样做相关性过滤, 保证无结果时返回空
        threshold = 0.20 if min_sim is None else min_sim
        filtered = []
        for item in r:
            try:
                sim = 1.0 - float(item.get('score') or 0)
            except (TypeError, ValueError):
                sim = 0.0
            if sim >= threshold:
                item = dict(item)
                item['vec_score'] = round(sim, 4)
                item['kw_score'] = 0.0
                item['matched'] = '向量'
                filtered.append(item)
        r = filtered
        mode = 'vector'

    if slim:
        r = [{'source': x.get('source'),
              'text': (x.get('text') or '')[:max_text],
              'score': x.get('score'),
              'vec_score': x.get('vec_score'),
              'kw_score': x.get('kw_score'),
              'matched': x.get('matched'),
              'exact': x.get('exact', False)} for x in r]

    payload = {'query': q, 'results': r, 'mode': mode, 'count': len(r),
               'reason': reason,
               'elapsed_ms': round((time.time() - t) * 1000, 1),
               'cached': cached, 'bm25_ready': bm25_ready}
    resp = jsonify(payload)
    resp.headers['X-KB-Cache'] = 'HIT' if cached else 'MISS'
    return resp


@app.route('/api/get')
def api_get():
    """按来源取文档全文（供外部 Agent / MCP 集成使用）。

    GET /api/get?source=<来源路径>&max_chars=20000
    与 api_server.py 的同名接口保持兼容，使 8765 端口成为单点接入面。
    """
    src = (request.args.get('source') or '').strip()
    if not src or len(src) > 500:
        return jsonify({'ok': False, 'error': 'source 非法'}), 400
    try:
        max_chars = int(request.args.get('max_chars', 20000))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'max_chars 必须是整数'}), 400
    max_chars = max(500, min(200000, max_chars))
    import wiki_tools
    t = time.time()
    content = wiki_tools.wiki_get(src, max_chars=max_chars)
    return jsonify({'ok': True, 'source': src, 'found': bool(content),
                    'chars': len(content or ''), 'content': content or '',
                    'elapsed_ms': round((time.time() - t) * 1000, 1)})


@app.route('/api/search/stats')
def api_search_stats():
    """检索索引/缓存状态, 供运维与验证脚本取证。"""
    try:
        import hybrid_search
        return jsonify({'ok': True, 'index': hybrid_search.index_info(),
                        'cache': hybrid_search.cache_stats()})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500



@app.route('/api/docs')
def api_docs():
    st = wiki.stats()
    srcs = wiki.all_sources()
    # 文档状态统计(供前端状态卡实时展示)
    # 状态口径统一到 insights.inventory()（它会扫 workdocs 并按入库/编译状态归类），
    # 不再用 wiki.stats（那里根本没有 doc_status，以前一直在走「completed = 来源数」
    # 的兜底，导致页面上永远是「已完成 8,8xx / 待处理 0 / 异常 0」的假数据）。
    counts = {'completed': 0, 'processing': 0, 'pending': 0, 'failed': 0}
    workdocs_total = 0
    kpage_covered = kpage_total = 0
    status_by_path = {}
    try:
        inv = insights.inventory()
        counts = {k: int((inv.get('counts') or {}).get(k, 0)) for k in counts}
        workdocs_total = int(inv.get('total') or 0)
        kpage_covered = int(inv.get('kpage_covered') or 0)
        kpage_total = int(inv.get('kpage_total') or 0)
        status_by_path = {str(d.get('path') or ''): d.get('status')
                          for d in (inv.get('docs') or [])}
    except Exception:
        ru.log.exception('文档状态统计失败')
    # 知识页覆盖率只用 insights.inventory() 的路径口径（相对路径匹配），
    # 以前这里按 basename 匹配，会把同名文件/对话页算进来，数字比实际高。
    # 分页/筛选
    q = (request.args.get('q') or '').strip().lower()
    status = (request.args.get('status') or '').strip()
    try:
        limit = max(1, min(500, int(request.args.get('limit', 50))))
    except Exception:
        limit = 50
    try:
        offset = max(0, int(request.args.get('offset', 0)))
    except Exception:
        offset = 0
    rows = srcs
    if q:
        rows = [x for x in rows if q in x.lower()]
    if status:
        # 状态筛选统一走 inventory 的路径状态：以前 completed 用向量来源、failed
        # 用 night_state 的 basename，设置页说异常 0、这里能筛出 85 条（DATA-05）。
        if status in ('completed', 'processing', 'pending', 'failed'):
            rows = [x for x in rows if status_by_path.get(x) == status]
        else:
            rows = []
    total_f = len(rows)
    page = rows[offset:offset+limit]
    return jsonify({
        'total': len(srcs), 'filtered': total_f,
        'chunks': st.get('chunks', 0),
        'counts': counts, 'workdocs_total': workdocs_total,
        'kpage_covered': kpage_covered, 'kpage_total': kpage_total,
        'index_sources': len(srcs),
        'offset': offset, 'limit': limit,
        'workdocs': workdocs_total,
        'list': page
    })


@app.route('/api/conversations')
def api_convs():
    src = (request.args.get('source') or '').strip()
    if src and src not in conv_sources.KEYS:
        return jsonify({'ok': False, 'error': '未知来源'}), 400
    return jsonify(conv_summary(src or None))


@app.route('/api/topics')
def api_topics():
    g = get_graph()
    deg = {}
    for e in g['edges']:
        deg[e['from']] = deg.get(e['from'], 0) + 1
    topics = []
    for nid, n in g['nodes'].items():
        if n.get('type') == 'concept':
            topics.append({'name': n.get('label', ''), 'count': deg.get(nid, 0)})
    topics.sort(key=lambda x: -x['count'])
    return jsonify({'topics': topics[:20]})


def _kpage_files():
    return sorted(glob.glob(KPAGE_GLOB))


def _kpage_signature():
    files = _kpage_files()
    mtimes = []
    for f in files:
        try:
            mtimes.append(os.stat(f).st_mtime_ns)
        except OSError:
            pass
    return (len(files), max(mtimes) if mtimes else 0)


@app.route('/api/kpages')
def api_kpages():
    pages = insights.load_kpages()
    stats = insights.kpage_summary()
    category = (request.args.get('category') or '').strip()
    q = (request.args.get('q') or '').strip().lower()
    scope = (request.args.get('scope') or '').strip()
    rows = pages
    all_total = len(pages)
    if scope == 'private':
        # Wiki「私有文档库」的页面目录必须和库统计同一口径：只含有效资料的
        # 知识页，不要再混进对话归档与素材/成稿页（它们各有自己的库）。
        try:
            inv = insights.inventory()
            doc_paths = {str(d.get('path') or '') for d in (inv.get('docs') or [])}
            rows = [p for p in rows if str(p.get('source') or '') in doc_paths]
        except Exception:
            ru.log.exception('私有库知识页过滤失败，退回按文档后缀判断')
            rows = [p for p in rows if insights.is_document_path(p.get('source'))]
        all_total = len(rows)
    if category:
        rows = [p for p in rows if (p.get('category') or '其他') == category]
    if q:
        rows = [p for p in rows if q in str(p.get('title', '')).lower()
                or q in str(p.get('summary', '')).lower()
                or any(q in str(t).lower() for t in (p.get('tags') or []))]
    total = len(rows)
    # 2026-12-15：知识星图侧栏只需要最新 9 页做样本，全量 6,127 页响应 14.7MB，
    # 首屏白等还拖慢 NAS。limit 只截返回条目，total/all_total 仍报真实总量；
    # 不传 limit 的老调用行为不变。
    try:
        limit = int(request.args.get('limit', 0))
    except (TypeError, ValueError):
        limit = 0
    if limit > 0:
        rows = rows[:limit]
    return jsonify({'total': total, 'all_total': all_total, 'pages': rows,
                    'categories': stats['categories'], 'stats': stats})


@app.route('/api/kpages/<path:page_id>')
def api_kpage_detail(page_id):
    safe = os.path.basename(page_id)
    f = os.path.join(config.KPAGE_DIR, safe + '.json')
    d = ru.read_json(f, None)
    if not isinstance(d, dict):
        return jsonify({'ok': False, 'error': '知识页不存在'}), 404
    src = d.get('source')
    d['source_exists'] = bool(src and os.path.isfile(docroots.abs_of(src)))
    return jsonify({'ok': True, 'page': d})


@app.route('/api/eval')
def api_eval():
    try:
        if request.args.get('refresh') == '1':
            with insights._lock:
                insights._eval_cache['data'] = None
        d = insights.compute_eval()
    except Exception as e:
        ru.log.exception('评估指标计算失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500
    # 兼容第一阶段字段
    facts = d.get('facts') or {}
    return jsonify({
        'ok': True,
        'total_score': d['total_score'], 'grade': d['grade'],
        'metrics': d['metrics'], 'weights': d['weights'],
        'risks': d['risks'], 'bench': d['bench'],
        'problem_docs': d['problem_docs'], 'missing_kpages': d['missing_kpages'],
        'facts': facts,
        'total_nodes': facts.get('nodes', 0), 'edges': facts.get('edges', 0),
        'density': facts.get('density', 0), 'kpages': facts.get('kpages', 0),
        'docs': facts.get('ingested', 0), 'workdocs': facts.get('docs', 0),
        'conv': facts.get('conv_msgs', 0),
        'generated_at': d['generated_at'],
    })


@app.route('/api/upload', methods=['POST'])
def api_upload():
    # 上传已改为"只入队"的轻操作, 限流可放宽: 30/min 会误伤批量切段上传(约 30 个/分)。
    if not _rate_ok('upload:' + (request.remote_addr or '?'), limit=120, window=60):
        return jsonify({'ok': False, 'error': '上传过于频繁, 请稍后再试'}), 429
    import upload_handler as uh
    files = request.files.getlist('files') or request.files.getlist('file')
    files = [f for f in files if f and f.filename]
    if not files:
        return jsonify({'ok': False, 'error': '没有文件'}), 400
    folder = (request.form.get('folder') or request.form.get('path') or '').strip()
    saved, rejected = [], []
    for f in files:
        try:
            dst = uh.save_upload_fileobj(f.filename, f.stream, folder=folder)
            saved.append({'name': os.path.basename(dst), 'size': os.path.getsize(dst),
                          'folder': folder or ''})
        except ValueError as e:
            rejected.append({'name': f.filename, 'error': str(e)})
        except Exception as e:
            ru.log.exception('保存上传失败 %s', f.filename)
            rejected.append({'name': f.filename, 'error': '保存失败'})
    if not saved:
        return jsonify({'ok': False, 'error': '没有文件通过校验', 'rejected': rejected}), 400
    # 2026-12-05 事故后: 默认只入队并立即返回, 入库在后台单线程串行跑。
    # 同步模式(?sync=1)保留给"传完即要结果"的脚本, 但会占用请求线程。
    sync = (request.args.get('sync') or '').strip().lower() in ('1', 'true', 'yes')
    if sync:
        res = uh.process_inbox()
        return jsonify({'ok': True, 'saved': saved, 'rejected': rejected, 'processed': res})
    q = uh.trigger_ingest(background=True)
    return jsonify({'ok': True, 'saved': saved, 'rejected': rejected,
                    'queued': True, 'ingest': q})


# ── 文档库的文件级操作（目录树 / 上传 / 新建 / 改名 / 移动） ──────────────
# 文档管理的对象是「文件」，不是文件内容：这组接口只搬文件、改名、加删，
# 不动正文。改名/移动后同步改索引里的 source（不重新解析，否则 8.5k 份要几小时）。
@app.route('/api/fs/list')
def api_fs_list():
    import fileops
    try:
        try:
            limit = int(request.args.get('limit') or 200)
        except (TypeError, ValueError):
            limit = 200
        try:
            offset = int(request.args.get('offset') or 0)
        except (TypeError, ValueError):
            offset = 0
        d = fileops.list_dir(request.args.get('path') or '',
                             request.args.get('q') or '',
                             request.args.get('status') or '',
                             limit=limit, offset=offset)
        # 上传去向：前端要在页脚和上传面板上显示「传到哪」，不猜路径。
        try:
            import upload_handler as uh
            where = uh.upload_where(request.args.get('path') or '')
        except Exception:
            where = None
        return jsonify({'ok': True, **d, 'where': where})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:
        ru.log.exception('列目录失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/fs/queue')
def api_fs_queue():
    """收件箱排队情况：上传面板靠它显示「已传完、后台还在搬」的进度。"""
    try:
        import upload_handler as uh
        return jsonify({'ok': True, 'pending': uh.pending_count(),
                        'ingesting': bool(uh._q_running)})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:120]}), 500


@app.route('/api/fs/tree')
def api_fs_tree():
    """整棵目录树（左侧导航用）。一次返回，前端展开/折叠不再发请求。"""
    import docindex
    try:
        return jsonify({'ok': True, **docindex.tree()})
    except Exception as e:
        ru.log.exception('读取目录树失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/fs/upload', methods=['POST'])
def api_fs_upload():
    """上传文件/整个文件夹。前端按文件发 paths[]（相对路径，含子目录），
    这里逐份落到收件箱对应子目录，再交给既有的入库流水线（保留层级）。"""
    if not _rate_ok('fsup:' + (request.remote_addr or '?'), limit=200, window=60):
        return jsonify({'ok': False, 'error': '上传过于频繁，请稍后再试'}), 429
    import upload_handler as uh
    files = request.files.getlist('files') or request.files.getlist('file')
    files = [f for f in files if f and f.filename][:400]
    if not files:
        return jsonify({'ok': False, 'error': '没有文件'}), 400
    base = (request.form.get('dir') or '').strip()
    try:
        raw_paths = json.loads(request.form.get('paths') or '[]')
    except Exception:
        raw_paths = []
    if not isinstance(raw_paths, list):
        raw_paths = []
    saved, rejected = [], []
    for i, f in enumerate(files):
        rel = ''
        if i < len(raw_paths) and isinstance(raw_paths[i], str) and raw_paths[i].strip():
            rel = raw_paths[i].strip().replace('\\', '/')
        if not rel:
            rel = f.filename.replace('\\', '/')
        # 只取最后两段以上的相对路径，去掉可能带的盘符/绝对前缀
        parts = [p for p in rel.split('/') if p not in ('', '.', '..')]
        rel = '/'.join(parts[-6:]) if parts else ''
        full = '/'.join([p for p in (base.strip('/'), rel) if p])
        try:
            folder = os.path.dirname(full)
            # 走文件对象边读边落盘：1GB 单文件不再整份进内存
            dst = uh.save_upload_fileobj(os.path.basename(full), f.stream, folder=folder)
            saved.append({'path': full, 'size': os.path.getsize(dst),
                          'name': os.path.basename(dst),
                          'dir': uh._rel_to_base(os.path.dirname(dst))})
        except ValueError as e:
            rejected.append({'path': full or f.filename, 'error': str(e)})
        except Exception as e:
            ru.log.exception('保存上传失败 %s', f.filename)
            rejected.append({'path': full or f.filename, 'error': '保存失败'})
    if saved:
        try:
            uh.trigger_ingest(background=True)
        except Exception:
            pass
        try:
            import fileops
            fileops.invalidate()
        except Exception:
            pass
        with _LIB_LOCK:
            _LIB_CACHE['ts'] = 0.0
    if not saved:
        return jsonify({'ok': False, 'error': '没有文件通过校验', 'rejected': rejected,
                        'where': uh.upload_where(base)}), 400
    return jsonify({'ok': True, 'saved': saved, 'rejected': rejected,
                    'where': uh.upload_where(base),
                    'note': '已入队，后台逐份解析入库'})


@app.route('/api/fs/dupes')
def api_fs_dupes():
    """查重：默认只查「当前目录（含子目录）」。

    参数：
        path   查哪个目录（空 = 整个知识库）
        deep   1/0，是否含子目录（默认 1）
        refresh 1 = 重新扫描（重建快照，哈希仍走缓存）
    返回每组：kind(identical/version)、safe、keep、remove、members、reasons。
    """
    import docindex
    try:
        refresh = (request.args.get('refresh') or '') in ('1', 'true')
        deep = (request.args.get('deep') or '1') not in ('0', 'false')
        scope = (request.args.get('path') or '').strip()
        d = docindex.find_dupes(max_groups=400, refresh=refresh, scope=scope, deep=deep)
        return jsonify({'ok': True, **d})
    except Exception as e:
        ru.log.exception('查重失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/docs/reindex', methods=['POST'])
def api_docs_reindex():
    """删完/整理完以后「更新知识库」：清掉这些来源的旧块与旧知识页，再重新入库。"""
    d = request.get_json(silent=True) or {}
    paths = d.get('paths')
    if not isinstance(paths, list):
        paths = []
    paths = [str(p).strip() for p in paths if str(p or '').strip()][:500]
    try:
        limit = max(1, min(int(d.get('limit', 100)), 500))
    except (TypeError, ValueError):
        limit = 100
    dropped = 0
    for rel in paths:
        try:
            wiki.delete_source(rel)
            dropped += 1
        except Exception:
            pass
    # 清掉对应知识页，让 LLM 重新生成
    removed_kp = 0
    if paths:
        kp_by_source = {}
        for f in glob.glob(KPAGE_GLOB):
            kd = ru.read_json(f, None)
            if isinstance(kd, dict):
                kp_by_source.setdefault(str(kd.get('source') or ''), []).append(f)
        for rel in paths:
            for f in kp_by_source.get(rel, []):
                try:
                    os.remove(f)
                    removed_kp += 1
                except OSError:
                    pass
    details = []
    try:
        import fileops as _fo
        _fo.invalidate()
    except Exception:
        pass
    if dropped:
        log_path = os.path.join(config.LOG_DIR, 'manual_task.log')
        try:
            os.makedirs(config.LOG_DIR, exist_ok=True)
            with open(log_path, 'ab') as logf:
                p = subprocess.Popen([sys.executable, 'knot.py', str(limit)], cwd=BASE,
                                     stdout=logf, stderr=subprocess.STDOUT,
                                     start_new_session=True)
            details.append(f'知识页编译已启动 PID {p.pid}')
        except Exception as e:
            details.append(f'启动编译失败: {e}')
    with _LIB_LOCK:
        _LIB_CACHE['ts'] = 0.0
    return jsonify({'ok': True, 'dropped': dropped, 'kpages_removed': removed_kp,
                    'details': details})


@app.route('/api/fs/mkdir', methods=['POST'])
def api_fs_mkdir():
    import fileops
    d = request.get_json(silent=True) or {}
    try:
        return jsonify({'ok': True, **fileops.mkdir(d.get('path'))})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400


def _fs_after_change(old, new, is_dir):
    """改名/移动后：把索引里的 source 改掉，并让各处缓存失效。"""
    import fileops
    out = {'retag': None, 'graph': 0}
    try:
        if is_dir:
            out['retag'] = fileops.retag_tree(old, new)
        else:
            fileops._retag(old, new)
            out['retag'] = {'retagged': 1}
    except Exception:
        ru.log.exception('同步索引 source 失败 %s -> %s', old, new)
    # 图谱里文档节点的路径和名字也跟着改。2026-12-07 审计：以前只改向量库、知识页和编译状态，
    # 图谱不改 —— 改名/移动之后，图谱节点就指向一个已经不存在的文件。
    # 编译进程正忙时这里只记一条待办，由它下一批开头执行（必须排在对账前面）。
    try:
        import graph_tools as _gt
        out['graph'] = _gt.notify_moved(old, new)
    except Exception:
        ru.log.exception('同步图谱文档路径失败 %s -> %s', old, new)
    try:
        import unlisted as _unl
        lst = _unl.load(force=True)
        if old in lst:
            _unl.remove([old])
            if not is_dir:
                _unl.add([new], by='改名同步')
    except Exception:
        pass
    try:
        insights.inventory(force=True)
        insights._cache['ts'] = 0
    except Exception:
        pass
    with _LIB_LOCK:
        _LIB_CACHE['ts'] = 0.0
    return out


@app.route('/api/fs/rename', methods=['POST'])
def api_fs_rename():
    import fileops
    d = request.get_json(silent=True) or {}
    try:
        r = fileops.rename(d.get('path'), d.get('name'))
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    sync = _fs_after_change(r['old'], r['new'], r['is_dir'])
    return jsonify({'ok': True, **r, 'sync': sync})


@app.route('/api/fs/move', methods=['POST'])
def api_fs_move():
    import fileops
    d = request.get_json(silent=True) or {}
    paths = d.get('paths')
    if not isinstance(paths, list):
        paths = [d.get('path')] if d.get('path') else []
    try:
        r = fileops.move(paths, d.get('to') or '')
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    synced = []
    for item in r['moved']:
        synced.append(_fs_after_change(item['old'], item['new'],
                                       os.path.isdir(os.path.join(config.WORKDOCS_DIR,
                                                                  item['new']))))
    return jsonify({'ok': True, **r, 'sync': synced})


@app.route('/api/ingest/status')
def api_ingest_status():
    import upload_handler as uh
    return jsonify(uh.ingest_status())


@app.route('/api/ingest/progress')
def api_ingest_progress():
    """入库进度全景：首页那条进度条的唯一数据源。

    与「文档管理」页同源（insights.inventory），所以两处数字永远一致；
    运行态（当前文件/温度/速度/ETA）来自 bulk_ingest 的状态文件。
    自带 8s 缓存，前端 10s 轮询不会反复扫目录。
    """
    import ingest_progress as ip
    force = request.args.get('force') in ('1', 'true', 'yes')
    return jsonify(ip.snapshot(force=force))


@app.route('/api/ingest/trigger', methods=['POST', 'GET'])
def api_ingest_trigger():
    """外部采集器把文件投进 inbox 后, 用它触发入库。

    入库只由主服务(单进程、带内存闸门)执行, 采集器自己不跑 ingest,
    避免两个进程同时吃内存把机器顶爆。
    """
    import upload_handler as uh
    r = uh.trigger_ingest(background=True)
    return jsonify({'ok': True, **r})



@app.route('/api/inbox')
def api_inbox():
    import upload_handler as uh
    return jsonify({'files': uh.list_inbox()})


# ── NAS 目录同步（系统设置 → 目录同步）─────────────────────────────────
# 2026-12-13 用户：上传不能只有文件，要能「指定 NAS 目录」（可多个）；
# 电脑里的目录叫「文件夹上传」，走 /api/fs/upload，两件事分开。
# 配置与清单在 data/dirsync/，扫描逻辑全在 dirsync.py，这里只做收参数与回包。
@app.route('/api/dirsync')
def api_dirsync_get():
    import dirsync as ds
    return jsonify(ds.status())


@app.route('/api/dirsync/browse')
def api_dirsync_browse():
    import dirsync as ds
    try:
        return jsonify({'ok': True, **ds.browse(request.args.get('path') or '')})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:  # noqa: BLE001
        ru.log.exception('目录浏览失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/dirsync/add', methods=['POST'])
def api_dirsync_add():
    if not _rate_ok('ds:' + (request.remote_addr or '?'), limit=30, window=60):
        return jsonify({'ok': False, 'error': '操作过于频繁'}), 429
    d = request.get_json(silent=True) or {}
    import dirsync as ds
    try:
        src = ds.add_source(
            d.get('path') or '', label=d.get('label') or '',
            recursive=d.get('recursive', True),
            recheck_min=d.get('recheck_min', 60),
            auto_ingest=d.get('auto_ingest', True),
            keep_original=d.get('keep_original', True))
        return jsonify({'ok': True, 'source': src, **ds.status()})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception:  # noqa: BLE001
        ru.log.exception('添加同步目录失败')
        return jsonify({'ok': False, 'error': '添加失败'}), 500


@app.route('/api/dirsync/update', methods=['POST'])
def api_dirsync_update():
    d = request.get_json(silent=True) or {}
    import dirsync as ds
    try:
        src = ds.update_source(str(d.get('id') or ''), **{
            k: d[k] for k in ('label', 'recursive', 'recheck_min', 'auto_ingest',
                              'keep_original', 'enabled') if k in d})
        return jsonify({'ok': True, 'source': src, **ds.status()})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400


@app.route('/api/dirsync/remove', methods=['POST'])
def api_dirsync_remove():
    d = request.get_json(silent=True) or {}
    import dirsync as ds
    try:
        ds.remove_source(str(d.get('id') or ''))
        return jsonify({'ok': True, **ds.status()})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400


@app.route('/api/dirsync/scan', methods=['POST'])
def api_dirsync_scan():
    if not _rate_ok('dsscan:' + (request.remote_addr or '?'), limit=20, window=60):
        return jsonify({'ok': False, 'error': '操作过于频繁'}), 429
    d = request.get_json(silent=True) or {}
    import dirsync as ds
    sid = str(d.get('id') or '').strip()
    ids = [sid] if sid else None
    try:
        return jsonify(ds.start_scan(ids=ids))
    except Exception:  # noqa: BLE001
        ru.log.exception('启动目录同步失败')
        return jsonify({'ok': False, 'error': '启动失败'}), 500


@app.route('/api/dirsync/status')
def api_dirsync_status():
    import dirsync as ds
    return jsonify(ds.status())


@app.route('/api/config')
def api_config_get():
    import config_manager as cm
    return jsonify(cm.load())


@app.route('/api/config', methods=['POST'])
def api_config_set():
    if not _rate_ok('config:' + (request.remote_addr or '?'), limit=60, window=60):
        return jsonify({'ok': False, 'error': '操作过于频繁'}), 429
    import config_manager as cm
    d = request.get_json(silent=True)
    if d is None:
        return jsonify({'ok': False, 'error': '请求体必须是 JSON'}), 400
    try:
        cfg = cm.apply_patch(d)
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception:
        ru.log.exception('写配置失败')
        return jsonify({'ok': False, 'error': '配置写入失败'}), 500
    return jsonify({'ok': True, 'config': cfg})


@app.route('/api/doc_inventory')
def api_doc_inventory():
    """全量 7,650 份文档清单: 状态/类型/业务域/搜索/分页。"""
    return jsonify(insights.query_docs(
        q=request.args.get('q', ''), status=request.args.get('status', ''),
        dtype=request.args.get('type', ''), domain=request.args.get('domain', ''),
        page=request.args.get('page', 1), page_size=request.args.get('page_size', 50),
        sort=request.args.get('sort', 'updated'), order=request.args.get('order', 'desc')))


@app.route('/api/doc_inventory/refresh')
def api_doc_inventory_refresh():
    return jsonify(insights.query_docs(page_size=20, sort='updated'))


@app.route('/api/graph/node')
@app.route('/api/graph/node/<path:node_id>')
def api_graph_node(node_id=None):
    nid = node_id or request.args.get('id') or ''
    if not nid or len(nid) > 300:
        return jsonify({'ok': False, 'error': '缺少节点 id'}), 400
    d = insights.node_detail(nid)
    if not d:
        return jsonify({'ok': False, 'error': '节点不存在'}), 404
    return jsonify({'ok': True, **d})


@app.route('/api/agent/ask', methods=['POST'])
def api_agent_ask():
    if not _rate_ok('ask:' + (request.remote_addr or '?'), limit=40, window=60):
        return jsonify({'ok': False, 'error': '提问过于频繁, 请稍后再试'}), 429
    body = request.get_json(silent=True) or {}
    q = str(body.get('q') or '').strip()
    if not q:
        return jsonify({'ok': False, 'error': '问题不能为空'}), 400
    if len(q) > 300:
        return jsonify({'ok': False, 'error': '问题过长(最多300字)'}), 400
    try:
        k = int(body.get('k', 6))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'k 必须是整数'}), 400
    k = max(1, min(k, 12))
    t = time.time()
    # 「派活」和「提问」分开走：派活进六步流水线（不许直接吐一段稿子），
    # 提问仍走原来的 RAG 问答，一行不改。
    try:
        import writing_v2.intent as WI
        _kind = WI.classify(q)
    except Exception:  # noqa: BLE001
        _kind = {'is_task': False}
    if _kind.get('is_task') and body.get('writing', True) is not False:
        try:
            import writing_v2.pipeline as WPL
            rep = WPL.run_task(q)
            d = _writing_answer(rep, q)
            d['elapsed_ms'] = round((time.time() - t) * 1000, 1)
            return jsonify(d)
        except Exception as e:  # noqa: BLE001 流水线炸了也要给个说法
            ru.log.warning('写作流水线失败，回退问答: %s', e)
    d = insights.agent_answer(q, k)
    d['elapsed_ms'] = round((time.time() - t) * 1000, 1)
    return jsonify(d)


@app.route('/api/settings/status')
def api_settings_status():
    try:
        import config_manager as cm
        cfg = cm.load()
        inv = insights.inventory()
        ks = insights.kpage_summary()
        gs = insights.graph_summary()
        svc = insights.service_status()
        sched = insights.scheduler_status()
        task = ru.read_json(os.path.join(config.DATA_DIR, 'task_state.json'), {}) or {}
        running = {}
        for name, st in task.items():
            if not isinstance(st, dict) or not st.get('pid'):
                continue
            try:
                os.kill(int(st['pid']), 0)
                running[name] = st
            except (OSError, ValueError):
                pass
        return jsonify({
            'ok': True, 'inventory': {'total': inv['total'], 'counts': inv['counts'],
                                       'size': inv['total_size_text'],
                                       'kpage_covered': inv['kpage_covered'],
                                       'kpage_total': inv['kpage_total']},
            'kpages': ks, 'graph': gs, 'services': svc, 'scheduler': sched,
            'running_tasks': running, 'uptime_s': round(time.time() - START_TIME, 1),
            'effects': cm.effects(),
            'config_saved_at': cfg.get('_saved_at'),
            'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        })
    except Exception as e:
        ru.log.exception('设置状态读取失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/model/status')
def api_model_status():
    try:
        return jsonify({'ok': True, **insights.model_status()})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


# ---------- 多模型服务管理 ----------
@app.route('/api/models', methods=['GET'])
def api_models_list():
    """列出所有模型服务(key 脱敏)。"""
    try:
        import model_manager as mm
        return jsonify({'ok': True, **mm.list_providers()})
    except Exception as e:
        ru.log.exception('读取模型服务配置失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/models', methods=['POST'])
def api_models_upsert():
    """添加/更新模型服务。apiKey 可明文提交, 落盘前加密; 留空/•••••••• 则不修改。"""
    if not _rate_ok('models:' + (request.remote_addr or '?'), limit=60, window=60):
        return jsonify({'ok': False, 'error': '操作过于频繁'}), 429
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({'ok': False, 'error': '请求体必须是 JSON 对象'}), 400
    try:
        import model_manager as mm
        prov = mm.upsert(body)
        insights.invalidate_model_status()
        data = mm.list_providers()
        return jsonify({'ok': True, 'provider': prov, **data})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception:
        ru.log.exception('保存模型服务失败')
        return jsonify({'ok': False, 'error': '模型服务保存失败'}), 500


@app.route('/api/models/<path:provider_id>', methods=['DELETE'])
def api_models_delete(provider_id):
    """删除模型服务。"""
    if not _rate_ok('models:' + (request.remote_addr or '?'), limit=60, window=60):
        return jsonify({'ok': False, 'error': '操作过于频繁'}), 429
    try:
        import model_manager as mm
        mm.delete(provider_id)
        insights.invalidate_model_status()
        data = mm.list_providers()
        return jsonify({'ok': True, 'deleted': provider_id, **data})
    except KeyError:
        return jsonify({'ok': False, 'error': '模型服务不存在'}), 404
    except Exception:
        ru.log.exception('删除模型服务失败')
        return jsonify({'ok': False, 'error': '删除失败'}), 500


@app.route('/api/models/test', methods=['POST'])
def api_models_test():
    """用给定/已存 key 真实调用一次服务商 API, 返回耗时与可用模型列表。"""
    if not _rate_ok('modeltest:' + (request.remote_addr or '?'), limit=20, window=60):
        return jsonify({'ok': False, 'error': '测试过于频繁, 请稍后再试'}), 429
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    if not isinstance(body, dict):
        return jsonify({'ok': False, 'error': '请求体必须是 JSON 对象'}), 400
    try:
        import model_manager as mm
        out = mm.test_provider(body)
        insights.invalidate_model_status()
        return jsonify(out)
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception:
        ru.log.exception('模型连接测试失败')
        return jsonify({'ok': False, 'error': '连接测试失败'}), 500


@app.route('/api/conversations/<day>')
def api_conversation_day(day):
    src = (request.args.get('source') or '').strip()
    if src and src not in conv_sources.KEYS:
        return jsonify({'ok': False, 'error': '未知来源'}), 400
    d = conv_sources.detail(day, src or None)
    if not d:
        return jsonify({'ok': False, 'error': '对话不存在'}), 404
    return jsonify({'ok': True, **d})


@app.route('/convfile/<path:rel>')
def convfile(rel):
    """巴比对话里产生的文件（PPT/PDF/表格/图）就地预览或下载。

    只放行 sources/workdocs/对话/xiaomi/附件/ 下的文件：路径先归一化，
    再确认没跳出这个根，避免被拿来做目录穿越。
    """
    root = os.path.realpath(os.path.join(BASE, 'sources/workdocs/对话/xiaomi/附件'))
    path = os.path.realpath(os.path.join(root, rel))
    if not (path == root or path.startswith(root + os.sep)) or not os.path.isfile(path):
        return jsonify({'ok': False, 'error': '文件不存在'}), 404
    dl = (request.args.get('download') or '') == '1'
    return send_file(path, as_attachment=dl,
                     download_name=os.path.basename(path))


@app.route('/api/task_status')
def api_task_status():
    task = ru.read_json(os.path.join(config.DATA_DIR, 'task_state.json'), {}) or {}
    out = {}
    for name, st in task.items():
        if not isinstance(st, dict):
            continue
        try:
            os.kill(int(st.get('pid')), 0)
            alive = True
        except (OSError, ValueError, TypeError):
            alive = False
        out[name] = {**st, 'alive': alive}
    rs = ru.read_json(os.path.join(config.DATA_DIR, 'reprocess_state.json'), {}) or {}
    return jsonify({'ok': True, 'tasks': out, 'reprocess': rs})


@app.route('/api/reprocess', methods=['POST'])
def api_reprocess():
    """异常文档重新处理: 后台运行, 重置失败计数并重新解析/入库/生成知识页。"""
    if not _rate_ok('reprocess:' + (request.remote_addr or '?'), limit=10, window=60):
        return jsonify({'ok': False, 'error': '操作过于频繁'}), 429
    body = request.get_json(silent=True) or {}
    rel = str(body.get('path') or '').strip()
    if not rel:
        return jsonify({'ok': False, 'error': '缺少文档路径'}), 400
    try:
        # 多目录（docroots）：附加来源里的文档也要能重处理，所以不能只拼主目录
        full = docroots.abs_of(rel)
        if '..' in rel.split('/') or not full:
            raise ValueError(rel)
    except (ValueError, OSError):
        return jsonify({'ok': False, 'error': '非法路径'}), 400
    if not os.path.isfile(full):
        return jsonify({'ok': False, 'error': '文档不存在'}), 404
    try:
        log_path = os.path.join(config.LOG_DIR, 'reprocess.log')
        os.makedirs(config.LOG_DIR, exist_ok=True)
        with open(log_path, 'ab') as logf:
            p = subprocess.Popen([sys.executable, 'reprocess_one.py', rel], cwd=BASE,
                                 stdout=logf, stderr=subprocess.STDOUT,
                                 start_new_session=True)
        return jsonify({'ok': True, 'path': rel, 'pid': p.pid})
    except Exception as e:
        ru.log.exception('启动重新处理失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


TASKS = {
    'sync_conv': [sys.executable, 'conv_realtime.py', 'sync'],
    'process_inbox': [sys.executable, 'upload_handler.py', 'process'],
}


@app.route('/api/run_task', methods=['POST'])
def api_run_task():
    if not _rate_ok('task:' + (request.remote_addr or '?'), limit=20, window=60):
        return jsonify({'ok': False, 'error': '任务启动过于频繁'}), 429
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return jsonify({'ok': False, 'error': '请求体必须是 JSON'}), 400
    task = d.get('task')
    try:
        limit = int(d.get('limit', 20))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'limit 必须是整数'}), 400
    limit = max(1, min(limit, 500))
    cmd = TASKS.get(task)
    if task == 'gen_kpages':
        cmd = [sys.executable, 'knot.py', str(limit)]
    elif task == 'compile_docs':
        # 快速编译器: 跳过 OCR/旧版 doc, 3 线程并行, 30 分钟上限
        cmd = [sys.executable, 'fast_compile.py', str(limit), '30']
    if not cmd:
        return jsonify({'ok': False, 'error': '未知任务'}), 400

    state_file = os.path.join(config.DATA_DIR, 'task_state.json')
    state = ru.read_json(state_file, {}) or {}
    prev = state.get(task) or {}
    if prev.get('pid'):
        try:
            os.kill(int(prev['pid']), 0)
            return jsonify({'ok': False, 'error': f'任务 {task} 正在运行 (PID {prev["pid"]})'}), 409
        except (OSError, ValueError):
            pass
    try:
        log_path = os.path.join(config.LOG_DIR, 'manual_task.log')
        os.makedirs(config.LOG_DIR, exist_ok=True)
        with open(log_path, 'ab') as logf:
            p = subprocess.Popen(cmd, cwd=BASE, stdout=logf,
                                 stderr=subprocess.STDOUT, start_new_session=True)
        state[task] = {'pid': p.pid, 'started': time.strftime('%Y-%m-%d %H:%M:%S'),
                       'cmd': cmd}
        ru.write_json(state_file, state)
        return jsonify({'ok': True, 'task': task, 'pid': p.pid})
    except Exception as e:
        ru.log.exception('启动任务失败 %s', task)
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


# ── 知识库（Library）总览 ────────────────────────────────────────────────
# 「知识库」= 一套独立的检索空间 + 它在 Wiki 里的页面。当前四套:
#   private 私有文档库   LanceDB documents 表 (上传/同步的原始文件编译而成)
#   std     行业标准库   extlib ext_std (外部采集)
#   lit     学术文献库   extlib ext_lit (外部采集)
#   conv    对话记录库   豆包/巴比/DSH 的对话归档
# Wiki 首页据此渲染「知识库列表」，每张卡带规模/更新时间/刷新入口。
_LIB_CACHE = {'ts': 0.0, 'data': None}
_LIB_LOCK = threading.Lock()
WORK_SRC_PREFIX = '素材与成稿/'
LIB_TTL = 60.0
LIB_RUN_FILE = os.path.join(config.DATA_DIR, 'library_run.json')


def _pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def _lib_runs():
    d = ru.read_json(LIB_RUN_FILE, {}) or {}
    return d if isinstance(d, dict) else {}


def _save_lib_run(key, payload):
    d = _lib_runs()
    d[key] = payload
    ru.write_json(LIB_RUN_FILE, d)


def _extlib_state():
    try:
        import extlib.config as ec
        import extlib.store as es
        return es.stats() or {}, ec.load_state() or {}
    except Exception:
        return {}, {}


def _library_items():
    now = time.time()
    with _LIB_LOCK:
        if _LIB_CACHE['data'] and now - _LIB_CACHE['ts'] < LIB_TTL:
            return _LIB_CACHE['data']
    runs = _lib_runs()
    out = []

    # 1) 私有文档库
    pages, inv = [], {}
    try:
        pages = insights.load_kpages()
        inv = insights.inventory()
    except Exception:
        ru.log.exception('私有库统计失败')
    counts = (inv.get('counts') or {})
    # 私有库只算有效资料（和文档管理同一份清单）。向量库里另有对话/素材/生成页
    # 来源，不能算成「私有文档」；本库知识块/页面也只算属于这些有效资料的。
    doc_paths = {str(d.get('path') or '') for d in (inv.get('docs') or [])}
    private_pages = [p for p in pages if str(p.get('source') or '') in doc_paths]
    try:
        private_chunks = int(wiki.chunk_count(exclude_prefixes=('对话/', WORK_SRC_PREFIX)))
    except Exception:
        private_chunks = 0
    last = ''
    for p in private_pages:
        c = str(p.get('created') or '')
        if c > last:
            last = c
    out.append({
        'key': 'private', 'name': '私有文档库', 'kind': 'local', 'badge': '内部',
        'desc': '上传/同步进来的原始文件：解析切块入库，再编译成知识页。问答默认先查这里。',
        'docs': int(inv.get('total') or 0),
        'ingested': int(counts.get('completed') or 0),
        'files': int(inv.get('total') or 0),
        'chunks': private_chunks, 'pages': len(private_pages),
        'detail': {'completed': counts.get('completed', 0),
                   'processing': counts.get('processing', 0),
                   'pending': counts.get('pending', 0),
                   'failed': counts.get('failed', 0),
                   # 覆盖率与设置页/文档页同一口径（按相对路径匹配知识页）
                   'kpage_covered': int(inv.get('kpage_covered') or 0),
                   'kpage_total': int(inv.get('kpage_total') or len(pages))},
        'last': last, 'enabled': True, 'can_edit': True,
        'enter': 'pages', 'refresh_hint': '让 LLM 把新文档编译成知识页',
    })

    # 2) 对话记录库（本地会话归档）
    try:
        cs = conv_summary()
        conv_days = cs.get('days') or []
        conv_srcs = cs.get('sources') or []
        conv_total = sum(int(s.get('count') or 0) for s in conv_srcs)
        conv_last = max([d.get('day', '') for d in conv_days] or [''])
        conv_detail = {s['key']: s.get('count', 0) for s in conv_srcs}
    except Exception:
        conv_days, conv_total, conv_last, conv_detail = [], 0, '', {}
    # 2.5) 素材与成稿库（资料提供区的材料 + 生成的稿子）
    wl_name = '素材与成稿'
    try:
        import work_library as WL
        ws = WL.stats()
        wl_name = WL.LIB
    except Exception:                            # noqa: BLE001
        ru.log.exception('素材库统计失败')
        ws = {'docs': 0, 'chunks': 0, 'materials': 0, 'outputs': 0, 'works': 0, 'last': ''}
    out.append({
        'key': 'work', 'name': wl_name, 'kind': 'local', 'badge': '素材+成稿',
        'desc': '你在资料提供区上传/粘贴的材料，以及它据此写出的成稿：都可以检索，'
                '材料和成稿互相挂关联，能顺着找出「这份稿子依据了哪几份材料」。',
        'docs': ws['docs'], 'chunks': ws['chunks'], 'pages': ws['docs'],
        'detail': {'素材': ws['materials'], '成稿': ws['outputs'], '写作工作': ws['works']},
        'last': ws['last'], 'enabled': True, 'can_edit': True,
        'enter': 'pages', 'refresh_hint': '按工作归类，重新统计材料与成稿的关联',
    })

    out.append({
        'key': 'conv', 'name': '对话记录库', 'kind': 'local', 'badge': '会话',
        'desc': '豆包 / 巴比 / DSH 的对话归档，按天成页，可被知识中枢检索与引用。',
        'docs': len(conv_days), 'chunks': conv_total, 'pages': len(conv_days),
        'detail': conv_detail, 'last': conv_last, 'enabled': True, 'can_edit': True,
        'enter': 'pages', 'refresh_hint': '重新同步三个来源的对话并重新归类',
    })

    # 3) 外部采集库（extlib）
    estats, estate = _extlib_state()
    ext_meta = {
        'std': ('行业标准库', '国家/行业标准正文与元数据，采集后自动切块入库。'),
        'lit': ('学术文献库', '论文与研究报告，按主题采集，保留出处链接。'),
        'law': ('法律法规库', '法律、行政法规、部门规章与政策文件，按发文机关归档。'),
        'spec': ('技术规范库', '技术规范、设计规程、验收导则，条目带标准号与实施日期。'),
    }
    last_run = (estate.get('last_run') or {})
    for key, (name, desc) in ext_meta.items():
        s = estats.get(key) or {}
        enabled = bool((estate.get(key) or {}).get('enabled', True))
        out.append({
            'key': key, 'name': name, 'kind': 'external', 'badge': '外部',
            'desc': desc,
            'docs': int(s.get('docs') or 0), 'chunks': int(s.get('chunks') or 0),
            'pages': int(s.get('docs') or 0),
            'detail': {'current': s.get('current', 0), 'pending': s.get('pending', 0),
                       'superseded': s.get('superseded', 0)},
            'last': str(last_run.get('started') or ''), 'enabled': enabled,
            'can_edit': False, 'enter': 'pages',
            'refresh_hint': '立即采集一批新条目（走采集器，非 LLM）',
        })
    for it in out:
        if it.get('kind') == 'external':
            it['settings_url'] = 'extlib'

    for it in out:
        r = runs.get(it['key']) or {}
        pids = [p for p in (r.get('pids') or ([r.get('pid')] if r.get('pid') else [])) if p]
        it['running'] = any(_pid_alive(p) for p in pids)
        it['run'] = {k: r.get(k) for k in ('started', 'mode', 'pid')} if r else None
    with _LIB_LOCK:
        _LIB_CACHE.update({'ts': now, 'data': out})
    return out


@app.route('/api/libraries')
def api_libraries():
    try:
        items = _library_items()
        return jsonify({'ok': True, 'libraries': items,
                        'total_docs': sum(int(i.get('docs') or 0) for i in items),
                        'total_pages': sum(int(i.get('pages') or 0) for i in items)})
    except Exception as e:
        ru.log.exception('知识库列表失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


LIB_REFRESH = {
    # key: [(cmd..., 说明)]
    'private': [
        ('compile', None),
    ],
    'conv': [
        ('sync', [sys.executable, 'dsh_conv_sync.py', '--quiet']),
        ('import', [sys.executable, 'conv_import_doubao.py']),
    ],
    # 每个外部库只采自己那一类，且单源限量 3 条：页面上的「立即采集」是
    # 补几条新鲜内容，不是全量抓取（全量由定时任务跑）。
    'std': [
        ('collect', [sys.executable, '-c',
                     'import extlib.collector as c; '
                     'c.run(trigger="manual", categories=["std"], limit_per_source=3)']),
    ],
    'lit': [
        ('collect', [sys.executable, '-c',
                     'import extlib.collector as c; '
                     'c.run(trigger="manual", categories=["lit"], limit_per_source=3)']),
    ],
    'law': [
        ('collect', [sys.executable, '-c',
                     'import extlib.collector as c; '
                     'c.run(trigger="manual", categories=["law"], limit_per_source=3)']),
    ],
    'spec': [
        ('collect', [sys.executable, '-c',
                     'import extlib.collector as c; '
                     'c.run(trigger="manual", categories=["spec"], limit_per_source=3)']),
    ],
}
LIB_LINKS = {
    'private': [sys.executable, 'knowledge_evolve.py'],
    'conv': [sys.executable, 'conv_graph.py'],
}


@app.route('/api/libraries/refresh', methods=['POST'])
def api_libraries_refresh():
    if not _rate_ok('librefresh:' + (request.remote_addr or '?'), limit=30, window=60):
        return jsonify({'ok': False, 'error': '刷新过于频繁，请稍后再试'}), 429
    d = request.get_json(silent=True) or {}
    key = str(d.get('key') or '').strip()
    mode = str(d.get('mode') or 'update').strip()
    known = {'private', 'conv', 'std', 'lit', 'law', 'spec'}
    if key not in known:
        return jsonify({'ok': False, 'error': '未知知识库'}), 400
    if mode not in ('update', 'links'):
        return jsonify({'ok': False, 'error': '未知刷新方式'}), 400
    if mode == 'links' and key not in LIB_LINKS:
        return jsonify({'ok': False, 'error': '该库不支持重建关联'}), 400
    try:
        limit = max(1, min(int(d.get('limit', 30)), 300))
    except (TypeError, ValueError):
        limit = 30

    runs = _lib_runs()
    prev = runs.get(key) or {}
    if prev.get('pid') and _pid_alive(prev['pid']):
        return jsonify({'ok': False, 'error': '该库正在更新中，请等它跑完'}), 409

    try:
        log_dir = config.LOG_DIR
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, 'library_refresh.log')
        pids = []
        with open(log_path, 'ab') as logf:
            if mode == 'links':
                cmd = LIB_LINKS[key]
                p = subprocess.Popen(cmd, cwd=BASE, stdout=logf,
                                     stderr=subprocess.STDOUT, start_new_session=True)
                pids.append(p.pid)
            elif key == 'private':
                cmd = [sys.executable, 'knot.py', str(limit)]
                p = subprocess.Popen(cmd, cwd=BASE, stdout=logf,
                                     stderr=subprocess.STDOUT, start_new_session=True)
                pids.append(p.pid)
            else:
                for _name, cmd in LIB_REFRESH.get(key) or []:
                    if not cmd:
                        continue
                    p = subprocess.Popen(cmd, cwd=BASE, stdout=logf,
                                         stderr=subprocess.STDOUT, start_new_session=True)
                    pids.append(p.pid)
        _save_lib_run(key, {'pid': pids[-1] if pids else None, 'pids': pids,
                            'mode': mode, 'limit': limit,
                            'started': time.strftime('%Y-%m-%d %H:%M:%S')})
        with _LIB_LOCK:
            _LIB_CACHE['ts'] = 0.0
        return jsonify({'ok': True, 'key': key, 'mode': mode, 'pids': pids,
                        'log': 'logs/library_refresh.log'})
    except Exception as e:
        ru.log.exception('知识库刷新启动失败 %s', key)
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/library/ext_doc')
def api_library_ext_doc():
    """外部库单篇正文（按块拼回），供 Wiki 页阅读与溯源。"""
    cat = (request.args.get('cat') or '').strip()
    doc_id = (request.args.get('id') or '').strip()
    if cat not in ('std', 'lit', 'law', 'spec') or not doc_id:
        return jsonify({'ok': False, 'error': '参数不完整'}), 400
    try:
        import extlib.store as es
        tbl = es._open(cat)
        if tbl is None:
            return jsonify({'ok': False, 'error': '该库暂无数据'}), 404
        rows = es._scan(tbl, where='id = ' + es._q(doc_id), limit=200)
        if not rows:
            return jsonify({'ok': False, 'error': '文档不存在'}), 404
        rows.sort(key=lambda r: int(r.get('chunk_idx') or 0))
        text = '\n\n'.join(str(r.get('text') or '') for r in rows if r.get('text'))
        head = rows[0]
        doc = {k: head.get(k) for k in
               ('id', 'title', 'std_no', 'publisher', 'source_url', 'source_name',
                'pub_date', 'impl_date', 'version', 'status', 'ingested_at')}
        doc['chunks'] = len(rows)
        doc['chars'] = len(text)
        doc['cat'] = cat
        return jsonify({'ok': True, 'doc': doc, 'text': text[:20000]})
    except Exception as e:
        ru.log.exception('外部库正文读取失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.route('/api/docs/delete', methods=['POST'])
def api_docs_delete():
    """从私有知识库下架文档：删向量块 + 删知识页 + 清编译状态。
    默认只下架、不动原始文件；delete_files=true 时才连文件一起删。"""
    if not _rate_ok('docdel:' + (request.remote_addr or '?'), limit=20, window=60):
        return jsonify({'ok': False, 'error': '删除过于频繁，请稍后再试'}), 429
    d = request.get_json(silent=True) or {}
    paths = d.get('paths')
    if not isinstance(paths, list):
        paths = [d.get('path')] if d.get('path') else []
    paths = [str(p).strip() for p in paths if str(p or '').strip()][:200]
    if not paths:
        return jsonify({'ok': False, 'error': '未指定文档'}), 400
    delete_files = bool(d.get('delete_files'))
    # 路径解析统一走 docroots：主目录之外还有只读来源（见 docroots 头注释）
    # 允许传目录：递归展开成它下面的文件（目录本身随后按需删除）
    dirs = []
    expanded = []
    for rel in paths:
        try:
            if rel.startswith('/') or '..' in rel.split('/'):
                expanded.append(rel)
                continue
            ap = docroots.abs_of(rel)
            if os.path.isdir(ap):
                dirs.append(rel)
                for dp, _dns, fns in os.walk(ap):
                    for fn in fns:
                        if fn.startswith(('~$', '.')):
                            continue
                        r2 = docroots.rel_of(os.path.join(dp, fn))
                        if r2:
                            expanded.append(r2)
            else:
                expanded.append(rel)
        except OSError:
            expanded.append(rel)
    paths = expanded[:2000]
    done, failed, skipped_files = [], [], []
    # 知识页按 source 反查，一次性建索引，避免逐条扫 800+ 个 JSON
    kp_by_source = {}
    for f in glob.glob(KPAGE_GLOB):
        kd = ru.read_json(f, None)
        if isinstance(kd, dict):
            kp_by_source.setdefault(str(kd.get('source') or ''), []).append(f)
    # 编译状态（night_state 记的是绝对路径）
    ns_path = os.path.join(config.DATA_DIR, 'night_state.json')
    ns = ru.read_json(ns_path, {}) or {}
    ns_changed = False
    for rel in paths:
        if rel.startswith('/') or '..' in rel.split('/'):
            failed.append({'path': rel, 'error': '路径不合法'})
            continue
        try:
            wiki.delete_source(rel)
        except Exception as e:
            failed.append({'path': rel, 'error': '删索引失败: %s' % str(e)[:80]})
            continue
        for f in kp_by_source.get(rel, []):
            try:
                os.remove(f)
            except OSError:
                pass
        abs_path = docroots.abs_of(rel)
        for bucket in ('compiled', 'failed'):
            lst = ns.get(bucket) or []
            keep = [x for x in lst if os.path.abspath(str(x)) != os.path.abspath(abs_path)]
            if len(keep) != len(lst):
                ns[bucket] = keep
                ns_changed = True
        if delete_files and docroots.is_extra(rel):
            # 附加来源是用户自己的文件夹，只读：下架只从库里摘掉，绝不删用户的原文件
            skipped_files.append(rel)
        elif delete_files:
            try:
                if os.path.isfile(abs_path):
                    os.remove(abs_path)
            except OSError as e:
                failed.append({'path': rel, 'error': '删文件失败: %s' % str(e)[:80]})
        done.append(rel)
    # 落「下架名单」：否则分片入库下一轮按「库里没有 → 重新入库」把它灌回来
    try:
        import unlisted as _unl
        if done:
            _unl.add(done, by='网页·文档管理')
    except Exception:
        ru.log.exception('写下架名单失败')
    # 图谱跟着摘。2026-12-07 审计：以前下架只删向量块和知识页，图谱里的节点还在；
    # 编译器也不认下架名单，夜里还会把它重新编回来（night_worker.collect_docs 已一并修）。
    # 编译进程正忙时这里只记一条待办，由它下一批开头执行，最晚几分钟内生效。
    try:
        import graph_tools as _gt
        _gt.notify_removed(done)
    except Exception:
        ru.log.exception('图谱摘除已下架文档失败')
    # 失败计数也一并清掉，否则重新入库时会被历史次数卡住
    attempts = ns.get('failed_attempts')
    if isinstance(attempts, dict):
        for rel in done:
            abs_path = os.path.abspath(docroots.abs_of(rel))
            for k in [k for k in attempts if os.path.abspath(str(k)) == abs_path]:
                attempts.pop(k, None)
                ns_changed = True
    if ns_changed:
        ru.write_json(ns_path, ns)
    # 目录：文件都清完了再按需删空目录
    removed_dirs = []
    for rel in dirs:
        try:
            ap = docroots.abs_of(rel)
            if docroots.is_extra(rel):
                # 只读来源：目录本身和里面的文件一概不碰，只从库里摘掉
                removed_dirs.append(rel)
                continue
            if delete_files:
                shutil.rmtree(ap, ignore_errors=True)
                removed_dirs.append(rel)
            else:
                for dp, dns, fns in os.walk(ap, topdown=False):
                    if not dns and not fns:
                        try:
                            os.rmdir(dp)
                        except OSError:
                            pass
                removed_dirs.append(rel)
        except OSError as e:
            failed.append({'path': rel, 'error': '删目录失败: %s' % str(e)[:80]})
    try:
        import fileops as _fo
        _fo.invalidate()
    except Exception:
        pass
    try:
        insights.inventory(force=True)
        insights._cache['ts'] = 0
    except Exception:
        pass
    # 查询缓存里可能还留着命中已删文档的结果，顺手清掉
    try:
        import hybrid_search as _hs
        _hs.clear_cache()
    except Exception:
        pass
    with _LIB_LOCK:
        _LIB_CACHE['ts'] = 0.0
    return jsonify({'ok': True, 'deleted': len(done), 'paths': done,
                    'dirs': removed_dirs, 'failed': failed,
                    'files_kept': skipped_files,
                    'delete_files': delete_files})


@app.route('/api/docs/unlisted')
def api_docs_unlisted():
    """已下架清单：从知识库移出但文件还在盘上的来源。"""
    try:
        import unlisted as _unl
        rows = _unl.listing()
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500
    return jsonify({'ok': True, 'total': len(rows), 'rows': rows})


@app.route('/api/docs/restore', methods=['POST'])
def api_docs_restore():
    """恢复下架：移出名单，下一轮入库会自动重新收录。"""
    if not _rate_ok('docrestore:' + (request.remote_addr or '?'), limit=20, window=60):
        return jsonify({'ok': False, 'error': '操作过于频繁，请稍后再试'}), 429
    d = request.get_json(silent=True) or {}
    paths = d.get('paths')
    if not isinstance(paths, list):
        paths = [d.get('path')] if d.get('path') else []
    paths = [str(p).strip() for p in paths if str(p or '').strip()][:200]
    if not paths:
        return jsonify({'ok': False, 'error': '未指定文档'}), 400
    try:
        import unlisted as _unl
        r = _unl.remove(paths)
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500
    return jsonify({'ok': True, 'restored': r['removed'], 'left': r['total'],
                    'note': '文件还在盘上的会在下一轮入库重新收录'})


@app.route('/api/consistency')
def api_consistency():
    try:
        import audit_consistency
        if request.args.get('refresh') == '1':
            audit_consistency.REPORT_CACHE['ts'] = 0
        return jsonify(audit_consistency.report())
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@app.after_request
def _gzip_response(resp):
    """对 HTML/JSON/CSS/JS 做 gzip 传输压缩(跳过已压缩的图谱响应)。"""
    try:
        if resp.direct_passthrough or resp.status_code not in (200, 201):
            return resp
        if resp.headers.get('Content-Encoding'):
            return resp
        if resp.mimetype not in ('text/html', 'application/json', 'text/css',
                                 'application/javascript', 'text/javascript'):
            return resp
        if 'gzip' not in (request.headers.get('Accept-Encoding') or '').lower():
            return resp
        data = resp.get_data()
        if len(data) < 2048:
            return resp
        body = gzip.compress(data, 6)
        if len(body) >= len(data) * 0.94:
            return resp
        resp.set_data(body)
        resp.headers['Content-Encoding'] = 'gzip'
        resp.headers['Content-Length'] = str(len(body))
        resp.headers['Vary'] = 'Accept-Encoding'
    except Exception:
        pass
    return resp


@app.route('/favicon.ico')
def favicon():
    """浏览器默认会要 /favicon.ico；没有就 404，一周 262 条噪声把真 4xx 埋了（2026-12-12 审计）。"""
    return send_from_directory(os.path.join(BASE, 'static'), 'icon-192.png',
                               max_age=86400, conditional=True)


@app.route('/api/system/doctor')
def api_system_doctor():
    """最近一轮体检结论（仪表盘「系统体检」卡片读它）。

    为什么不在这里现跑一遍 doctor：一轮要连十几次本地服务，几秒起步；
    仪表盘多端轮询等于反复自检，把机器拖慢。结论由 cron 每 30 分钟落盘，
    这里只读文件 —— 顺带用「文件多久没更新」回答「体检自己还活着吗」。
    """
    from tools import doctor_report
    return jsonify(doctor_report.read())


@app.route('/donate/<path:fn>')
def donate_files(fn):
    """打赏二维码：直接用仓库里的 docs/donate/，README 与界面共用同一张图，避免两份漂移。"""
    resp = send_from_directory(os.path.join(BASE, 'docs/donate'), fn, max_age=3600, conditional=True)
    resp.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return resp


@app.route('/static/<path:fn>')
def static_files(fn):
    resp = send_from_directory(os.path.join(BASE, 'static'), fn, max_age=3600, conditional=True)
    # 页面级 HTML 不缓存：改版后浏览器还拿着上一版，会被当成「没部署/部署错了」
    if fn.endswith('.html'):
        resp.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return resp


MAIN_PAGE = ru.read_text(os.path.join(BASE, 'templates/main.html')) if os.path.exists(
    os.path.join(BASE, 'templates/main.html')) else '<h1>模板缺失</h1>'

def _warm_insights():
    try:
        t = time.time()
        insights.inventory()
        insights.compute_eval()
        ru.log.info('评估指标预热完成 %.1fs', time.time() - t)
    except Exception as e:
        ru.log.warning('评估指标预热失败: %s', e)


def _warm_all():
    """后台预热：模型 / LanceDB / BM25 / 评估指标 / 回灌线程。

    2026-12-05 改动（ADR-66）：以前这些全在 app.run() 之前同步跑完，端口要
    25-35s 才打开。于是每次重启都是一段"连接被拒"的空窗，用户正好在这几秒
    点进来就看到"打不开" —— 当天 37 次重启，每次都是同一类投诉。

    现在先 bind 端口再预热：空窗从 30s+ 压到 1-2s。预热期间到达的请求不会
    读到半成品 —— get_model() 有 _model_lock，get_db() 是每线程独立连接，
    并发调用只会各自等一次，不会重复加载。
    """
    _t = time.time()
    # 图谱底稿单独开线程预热：它只依赖图数据（0.2s 读图 + 2s 聚合），
    # 和模型加载并行跑，既不拖慢「ready」，第一个访客也不用撞上冷底稿那 2 秒。
    try:
        import nebula_data
        threading.Thread(target=nebula_data.warm, name='nebula-warm', daemon=True).start()
    except Exception:
        ru.log.warning('图谱底稿预热失败', exc_info=True)
    # BM25 预热与模型加载并行: 服务开始监听时 BM25 通常已就绪,
    # 首个检索请求即可走混合模式, 不需要每次查询重建索引。
    try:
        import hybrid_search
        if hybrid_search.warm_async():
            ru.log.info('BM25 预热已启动(后台并行)')
    except Exception as e:
        ru.log.warning('BM25 预热启动失败: %s', e)
    try:
        wiki.get_model()
        # 真正跑一次前向：ONNX/iGPU 的 session 与 kernel 编译发生在首次推理，
        # 不预热的话这个 6~10 秒会砸在用户的第一条检索上。
        try:
            wiki.get_model().encode(['预热'], batch_size=1, show_progress_bar=False)
        except Exception as e:      # noqa: BLE001
            ru.log.warning('编码器预热前向失败: %s', e)
        wiki.get_db()
    except Exception:
        # 预热失败不影响监听；首个真实请求会自己再试一次。
        ru.log.exception('模型/索引预热失败, 首个请求会重试')
    print(f'[app] ready {time.time() - _t:.1f}s', flush=True)
    threading.Thread(target=_warm_insights, daemon=True).start()
    # 知识回灌：对话与附件自动沉进知识库（T3.8）。失败不影响主服务。
    try:
        from agent import kb_sync
        if kb_sync.start_daemon():
            ru.log.info('知识回灌后台线程已启动（每 90 秒一轮，业务时段限速）')
    except Exception:
        ru.log.exception('知识回灌线程启动失败')

    # 关键词索引（BM25）定时增量刷新：入库/重刷后索引会过期，原先要等到凌晨
    # 才重建，白天新入库的资料检索不到。这里每 30 分钟看一眼，过期就增量重建
    # （只重切变化的块，实测 40 秒，比全量 400 秒快一个数量级），机器忙就跳过。
    def _bm25_refresh_loop():
        import time as _t
        # 2026-12-15（B8）：旧循环先睡 30 分钟、再每 30 分钟看一次，新入库的块
        # 在检索里最长半小时搜不到；现在 2 分钟后开始，每 5 分钟看一眼，索引过期
        # （并按 5 分钟最小年龄防抖）就在后台重建；机器忙/入库中照旧跳过。
        _t.sleep(120)
        while True:
            try:
                import hybrid_search
                hybrid_search.maybe_refresh(min_age=300)
            except Exception:
                pass
            _t.sleep(300)

    try:
        threading.Thread(target=_bm25_refresh_loop, name='bm25-refresh',
                         daemon=True).start()
        ru.log.info('BM25 定时增量刷新线程已启动（每 30 分钟检查一次）')
    except Exception:
        ru.log.exception('BM25 刷新线程启动失败')


if __name__ == '__main__':
    print('[app] bind first, warm up in background...', flush=True)
    threading.Thread(target=_warm_all, daemon=True).start()
    if not ru.auth_enabled() and config.HOST not in ('127.0.0.1', 'localhost'):
        ru.log.warning('服务监听 %s 且未启用认证; 可设置 RAG_AUTH_USER/RAG_AUTH_PASS 开启 Basic Auth',
                       config.HOST)
    app.run(host=config.HOST, port=config.PORT, threaded=True)
