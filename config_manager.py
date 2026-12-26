#!/usr/bin/env python3
"""系统配置管理 - 可调参数持久化 + 写入白名单校验 + 生效状态说明。"""
import os, json, sys, time
import config
import rag_utils as ru

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(config.DATA_DIR, 'config/system.json')

DEFAULT = {
    'upload': {
        'inbox_dir': config.INBOX_DIR,
        'doc_dir': config.WORKDOCS_DIR,
        'auto_ingest': True,
        'keep_original': True,
    },
    'schedule': {
        'night_start': '18:00',
        'night_end': '08:30',
        'kpage_batch': 100,
        'doc_batch': 50,
        'enable_night': True,
        'enable_kpage': True,
    },
    'graph': {
        'auto_link': True,
        'link_threshold': 0.72,
        'max_nodes_display': 0,
        'refresh_interval': 8000,
    },
    'ai': {
        'model': 'deepseek-flash',
        'temperature': 0.2,
        'max_tokens': 4000,
        'points_per_page': 6,
    },
    'conversation': {
        'auto_sync': True,
        'sync_interval_min': 30,
        'extract_decisions': True,
        'extract_ideas': True,
    },
}


# ---- 校验器 -------------------------------------------------------------
def _bool(v):
    if isinstance(v, bool):
        return v
    raise ValueError('需要布尔值')


def _int(lo, hi):
    def f(v):
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError('需要整数')
        if not (lo <= v <= hi):
            raise ValueError(f'整数需在 {lo}~{hi} 之间')
        return v
    return f


def _float(lo, hi):
    def f(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError('需要数字')
        v = float(v)
        if not (lo <= v <= hi):
            raise ValueError(f'数值需在 {lo}~{hi} 之间')
        return v
    return f


def _str(maxlen=120):
    def f(v):
        if not isinstance(v, str) or not v.strip():
            raise ValueError('需要非空字符串')
        if len(v) > maxlen:
            raise ValueError(f'字符串超长(>{maxlen})')
        if any(ch in v for ch in '\x00\r\n'):
            raise ValueError('字符串包含非法字符')
        return v.strip()
    return f


def _time(v):
    if not isinstance(v, str):
        raise ValueError('时间需要 HH:MM 字符串')
    try:
        h, m = v.split(':')
        h, m = int(h), int(m)
    except Exception:
        raise ValueError('时间格式应为 HH:MM')
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError('时间超出范围')
    return f'{h:02d}:{m:02d}'


# 上传目录只允许落在用户数据区；代码、模板、配置、运行/备份/日志等目录
# 以及 BASE 根都不得作为收件箱或文档库（A-22）。自定义顶层目录（如“收件箱”）
# 仍可用，所以这里用受保护顶层目录集合，而不是只放行 inbox/sources。
PROTECTED_UPLOAD_TOP = {
    'backups', 'data', 'deploy', 'dist', 'docs', 'extlib', 'kb-next',
    'kb-next-dev', 'logs', 'mac', 'models', 'run', 'runtime', 'scripts',
    'shots', 'static', 'templates', 'tests', 'tools', 'venv', '__pycache__',
}


def validate_upload_dir(v):
    if not isinstance(v, str) or not v.strip():
        raise ValueError('目录不能为空')
    p = os.path.realpath(os.path.abspath(os.path.expanduser(v.strip())))
    if os.path.exists(p) and not os.path.isdir(p):
        raise ValueError('上传目录必须是文件夹')
    base = os.path.realpath(os.path.abspath(BASE))
    work = os.path.realpath(os.path.abspath(os.path.expanduser(str(config.WORKDOCS_DIR or ''))))

    def under(path, root):
        try:
            return os.path.commonpath([path, root]) == root
        except ValueError:
            return False

    # S-605：S-589 起工作目录可以是用户选的任意本机目录/移动盘。上传文档库
    # 既允许在程序目录内，也允许在工作目录内；不能因为工作目录在 BASE 外就
    # 每次读取都判非法、静默回退（日志里会反复出现“配置目录非法”）。
    if under(p, base):
        rel = os.path.relpath(p, base)
        if rel == '.':
            raise ValueError('上传目录不能是项目根目录')
        top = rel.replace(os.sep, '/').split('/')[0]
        if top in PROTECTED_UPLOAD_TOP or top.startswith('.'):
            raise ValueError(f'上传目录不能指向代码/模板/配置/运行目录: {p}')
    else:
        kr = getattr(config, 'KNOWLEDGE_ROOT', '') or ''
        if not ((work and under(p, work)) or (kr and under(p, kr))):
            raise ValueError(f'路径越界: {p} 不在 {BASE}、知识根或当前工作目录内')
    return p


def upload_dirs_overlap(a, b):
    """两个目录是否相同或互为父子；用于拒绝收件箱/文档库重叠。"""
    ra = os.path.realpath(os.path.abspath(str(a)))
    rb = os.path.realpath(os.path.abspath(str(b)))
    return ra == rb or ra.startswith(rb + os.sep) or rb.startswith(ra + os.sep)


def validate_upload_pair(inbox, doc):
    pi = validate_upload_dir(inbox)
    pd = validate_upload_dir(doc)
    if upload_dirs_overlap(pi, pd):
        raise ValueError('收件箱与文档库不能相同，也不能互为子目录')
    return pi, pd


SPEC = {
    'upload.inbox_dir': validate_upload_dir,
    'upload.doc_dir': validate_upload_dir,
    'upload.auto_ingest': _bool,
    'upload.keep_original': _bool,
    'schedule.night_start': _time,
    'schedule.night_end': _time,
    'schedule.kpage_batch': _int(1, 1000),
    'schedule.doc_batch': _int(1, 1000),
    'schedule.enable_night': _bool,
    'schedule.enable_kpage': _bool,
    'graph.auto_link': _bool,
    'graph.link_threshold': _float(0.0, 1.0),
    'graph.max_nodes_display': _int(0, 100000),
    'graph.refresh_interval': _int(1000, 3600000),
    'ai.model': _str(80),
    'ai.temperature': _float(0.0, 2.0),
    'ai.max_tokens': _int(100, 32000),
    'ai.points_per_page': _int(1, 20),
    'conversation.auto_sync': _bool,
    'conversation.sync_interval_min': _int(1, 1440),
    'conversation.extract_decisions': _bool,
    'conversation.extract_ideas': _bool,
}

# 每个配置项的真实消费位置。level:
#   effective = 已接入后端/前端, 下次任务或刷新即生效
#   restart   = 需要重启服务
#   display   = 仅保存/展示, 无消费方
EFFECTS = {
    'ai.model': {'level': 'effective', 'consumer': 'llm_client._provider → data/config/models.json',
                 'note': '下一次生成/问答立即使用新模型'},
    'ai.temperature': {'level': 'effective', 'consumer': 'knot.py:gen_page / night_worker.py:compile_one',
                       'note': '下次生成知识页/编译文档时读取'},
    'ai.max_tokens': {'level': 'effective', 'consumer': 'knot.py:gen_page / night_worker.py:compile_one',
                      'note': '下次生成时作为 max_tokens 传入'},
    'ai.points_per_page': {'level': 'effective', 'consumer': 'knot.py:gen_page',
                           'note': '下次生成知识页时截取要点数量'},
    'schedule.night_start': {'level': 'effective', 'consumer': 'auto_worker.in_window / insights.scheduler_status / night_run.sh',
                             'note': '下一轮调度即按新窗口判断'},
    'schedule.night_end': {'level': 'effective', 'consumer': 'auto_worker.in_window / insights.scheduler_status / night_run.sh',
                           'note': '下一轮调度即按新窗口判断'},
    'schedule.doc_batch': {'level': 'effective', 'consumer': 'auto_worker._main → night_worker.py 第1参数 / night_run.sh',
                           'note': '下一轮夜间任务按新批大小取文档'},
    'schedule.kpage_batch': {'level': 'effective', 'consumer': 'auto_worker._main → knot.py 参数 / night_run.sh',
                             'note': '下一轮夜间任务按新数量生成知识页'},
    'schedule.enable_night': {'level': 'effective', 'consumer': 'auto_worker._main / night_run.sh',
                              'note': '关闭后 auto_worker 直接跳过夜间编译'},
    'schedule.enable_kpage': {'level': 'effective', 'consumer': 'auto_worker._main / night_run.sh',
                              'note': '关闭后夜间不再生成知识页'},
    'graph.auto_link': {'level': 'effective', 'consumer': 'knowledge_evolve._main',
                        'note': '关闭后不再新增跨页/相似关联'},
    'graph.link_threshold': {'level': 'effective', 'consumer': 'knowledge_evolve.find_similar_page_links',
                             'note': '下一次 knowledge_evolve 用新阈值计算相似关联'},
    'graph.max_nodes_display': {'level': 'effective', 'consumer': 'templates/main.html:loadGraph/renderGraph',
                                'note': '刷新图谱页后只渲染度数最高的 N 个节点(0=不限)'},
    'graph.refresh_interval': {'level': 'effective', 'consumer': 'templates/main.html:graphPoll',
                               'note': '停留在图谱页时按该间隔增量刷新'},
    'upload.inbox_dir': {'level': 'effective', 'consumer': 'upload_handler._inbox',
                         'note': '下次上传/处理收件箱使用新目录'},
    'upload.doc_dir': {'level': 'effective', 'consumer': 'upload_handler._docdir',
                       'note': '下次处理收件箱时移动到新文档目录'},
    'upload.auto_ingest': {'level': 'effective', 'consumer': 'upload_handler.process_inbox / auto_worker',
                           'note': '关闭后只移动文件不自动向量入库'},
    'upload.keep_original': {'level': 'effective', 'consumer': 'upload_handler.process_inbox → doc_pipeline.ingest_file',
                             'note': '控制入库后是否在 sources/年月 保留原件副本'},
    'conversation.auto_sync': {'level': 'effective', 'consumer': 'dsh_conv_sync._auto_gate / auto_worker._main',
                               'note': '关闭后自动任务不再同步对话'},
    'conversation.sync_interval_min': {'level': 'effective', 'consumer': 'dsh_conv_sync._auto_gate / auto_worker._sync_due',
                                       'note': '距上次同步不足该分钟数时跳过'},
    'conversation.extract_decisions': {'level': 'effective', 'consumer': 'conv_graph:kind filter',
                                       'note': '关闭后对话图谱不生成决策节点'},
    'conversation.extract_ideas': {'level': 'effective', 'consumer': 'conv_graph:kind filter',
                                   'note': '关闭后对话图谱不生成想法节点'},
}


def effects():
    """返回每个配置项的当前值与生效状态, 供设置页状态标签展示。"""
    cfg = load()
    out = {}
    for path, meta in EFFECTS.items():
        cur = cfg
        for part in path.split('.'):
            cur = cur.get(part) if isinstance(cur, dict) else None
        out[path] = {**meta, 'value': cur}
    return out


def _deep_merge(dst, src):
    """把 src 中的缺失项补到 dst, 不覆盖 dst 已有值(默认值只用于补全)。"""
    for k, v in src.items():
        if k in dst and isinstance(dst[k], dict) and isinstance(v, dict):
            _deep_merge(dst[k], v)
        elif k not in dst:
            dst[k] = v
    return dst


def load():
    d = ru.read_json(CFG, None)
    if isinstance(d, dict):
        cfg = _deep_merge(d, json.loads(json.dumps(DEFAULT)))
    else:
        cfg = json.loads(json.dumps(DEFAULT))
    # S-616：知识根模式下列表/收件箱也以根为准，旧 system.json 里指向程序目录的
    # 上传目录不能把新资料偷偷写回旧位置。
    if getattr(config, 'KNOWLEDGE_ROOT', ''):
        up = cfg.setdefault('upload', {})
        up['inbox_dir'] = config.INBOX_DIR
        up['doc_dir'] = config.WORKDOCS_DIR
    # S-599：用户通过「更换工作目录」选定新目录后，config.WORKDOCS_DIR 来自
    # 知识库位置.txt；旧 data/config/system.json 里的 upload.doc_dir 往往还记着
    # 出厂默认目录（最初 init 持久化下来的）。不跟随会让目录同步/上传解析继续
    # 写入旧工作目录。工作目录是唯一用户入口，选定后文档库目录以它为准。
    if getattr(config, '_WORKDOCS_SAVED', ''):
        try:
            target = os.path.realpath(config.WORKDOCS_DIR)
            inbox = str((cfg.get('upload') or {}).get('inbox_dir') or config.INBOX_DIR)
            if not upload_dirs_overlap(inbox, target):
                cfg.setdefault('upload', {})['doc_dir'] = target
        except Exception:
            pass
    return cfg


def save(cfg):
    if not isinstance(cfg, dict):
        raise ValueError('配置必须是对象')
    cfg['_saved_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    ru.write_json(CFG, cfg, indent=2)
    try:
        os.chmod(CFG, 0o600)
    except OSError:
        pass
    return True


def follow_workdir(old_dir, new_dir):
    """切换工作目录时，把仍指向旧目录的 upload.doc_dir 一并改到新目录。

    只改“当前值正好等于旧工作目录”的情况；若用户在底层配置里专门把文档库
    指向了别的目录，不在这里覆盖。校验绕过 validate_upload_dir 的 BASE 限制，
    因为新工作目录按 S-589 本来就可以是本机任意位置/移动盘。
    """
    old = os.path.realpath(os.path.abspath(os.path.expanduser(str(old_dir or ''))))
    new = os.path.realpath(os.path.abspath(os.path.expanduser(str(new_dir or ''))))
    cfg = load()
    up = cfg.get('upload') if isinstance(cfg.get('upload'), dict) else {}
    cur = os.path.realpath(os.path.abspath(os.path.expanduser(str(up.get('doc_dir') or ''))))
    if not new or cur != old:
        return False
    inbox = str(up.get('inbox_dir') or config.INBOX_DIR)
    if upload_dirs_overlap(inbox, new):
        raise ValueError('新工作目录与收件箱重叠')
    cfg.setdefault('upload', {})['doc_dir'] = new
    save(cfg)
    return True


def get(path, default=None):
    """按点路径取值 config.get('schedule.night_start')"""
    cur = load()
    for p in str(path).split('.'):
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return default
    return cur


def set(path, value):
    """设置单个配置项(带校验)。"""
    parts = str(path).split('.')
    if len(parts) != 2 or path not in SPEC:
        raise ValueError(f'未知配置项: {path}')
    c = load()
    c.setdefault(parts[0], {})[parts[1]] = SPEC[path](value)
    if path in ('upload.inbox_dir', 'upload.doc_dir'):
        validate_upload_pair(c['upload']['inbox_dir'], c['upload']['doc_dir'])
    save(c)
    return True


def apply_patch(patch):
    """校验并合并前端提交的配置补丁, 未知键或非法值直接拒绝。"""
    if not isinstance(patch, dict):
        raise ValueError('配置补丁必须是 JSON 对象')
    cfg = load()
    touched_dirs = False
    for section, vals in patch.items():
        if section not in DEFAULT:
            raise ValueError(f'未知配置分组: {section}')
        if not isinstance(vals, dict):
            raise ValueError(f'配置分组 {section} 必须是对象')
        for key, val in vals.items():
            full = f'{section}.{key}'
            if full not in SPEC:
                raise ValueError(f'未知配置项: {full}')
            cfg.setdefault(section, {})[key] = SPEC[full](val)
            if full in ('upload.inbox_dir', 'upload.doc_dir'):
                touched_dirs = True
    if touched_dirs:
        validate_upload_pair(cfg['upload']['inbox_dir'], cfg['upload']['doc_dir'])
    save(cfg)
    return cfg


def init():
    os.makedirs(os.path.dirname(CFG), exist_ok=True)
    if not os.path.exists(CFG):
        save(json.loads(json.dumps(DEFAULT)))
    return load()


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'init':
        print(json.dumps(init(), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(load(), ensure_ascii=False, indent=2))
