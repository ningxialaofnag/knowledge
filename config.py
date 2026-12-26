"""全局配置 - 所有可外部覆盖的路径集中于此。

优先级: 环境变量 > 默认值。硬编码路径仅作为本机默认，便于其他环境部署。
"""
import os
import time as _time_mod

BASE = os.path.dirname(os.path.abspath(__file__))

import storage_root as _storage_root


def _kr_paths():
    root = _storage_root.configured_root()
    return root, (_storage_root.paths(root) if root else {})


KNOWLEDGE_ROOT, _KR = _kr_paths()


def _env(name, default):
    v = os.environ.get(name)
    return v if v not in (None, '') else default


# ---- 目录 ----
# 设了知识存储根目录后，知识数据全部跟根走（S-616）；没设时保持原布局不动。
DATA_DIR = _KR['data'] if KNOWLEDGE_ROOT else _env('RAG_DATA_DIR', os.path.join(BASE, 'data'))
SOURCES_DIR = _KR['sources'] if KNOWLEDGE_ROOT else _env('RAG_SOURCES_DIR', os.path.join(BASE, 'sources'))


def _workdocs_from_list(data_dir, explicit=''):
    """``知识库位置.txt`` 第一行是用户选定的工作目录（安装器/设置页写它）。"""
    path = (explicit or '').strip()
    if not path:
        path = os.path.join(os.path.dirname(os.path.abspath(data_dir)), '知识库位置.txt')
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                raw = line.strip()
                if raw and not raw.startswith('#'):
                    return os.path.realpath(os.path.expanduser(raw))
    except OSError:
        pass
    return ''


_WORKDOCS_SAVED = _workdocs_from_list(
    DATA_DIR,
    (_KR.get('workdocs_list') if KNOWLEDGE_ROOT else '') or
    os.environ.get('RAG_WORKDOCS_LIST') or os.environ.get('KB_WORKDOCS_LIST') or '')
WORKDOCS_DIR = (_WORKDOCS_SAVED or _KR['workdocs']) if KNOWLEDGE_ROOT else (_WORKDOCS_SAVED or _env(
    'KB_WORKDOCS_DIR', _env('RAG_WORKDOCS_DIR', os.path.join(SOURCES_DIR, 'workdocs'))))
WIKI_DIR = _KR['wiki'] if KNOWLEDGE_ROOT else _env('RAG_WIKI_DIR', os.path.join(BASE, 'wiki'))
CONV_DIR = _KR['conv'] if KNOWLEDGE_ROOT else _env('RAG_CONV_DIR', os.path.join(DATA_DIR, 'conversations'))
KPAGE_DIR = _env('RAG_KPAGE_DIR', os.path.join(DATA_DIR, 'knowledge_pages'))
DB_DIR = _env('RAG_DB_DIR', os.path.join(DATA_DIR, 'lancedb'))
LOG_DIR = _KR['logs'] if KNOWLEDGE_ROOT else _env('RAG_LOG_DIR', os.path.join(BASE, 'logs'))
INBOX_DIR = _KR['inbox'] if KNOWLEDGE_ROOT else _env('RAG_INBOX_DIR', os.path.join(BASE, 'inbox'))
MODEL_PATH = _env('RAG_MODEL_PATH',
                  os.path.join(BASE, 'models/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master'))
# ONNX Runtime FP32 编码器（与 MODEL_PATH 逐位一致的向量，CPU 上快 1.5-2×）
ONNX_MODEL_PATH = _env('RAG_ONNX_MODEL',
                       os.path.join(BASE, 'models/onnx/bge-small-zh-v1.5.onnx'))

# ---- 外部系统 ----
# 2026-12-06 已彻底移除 OpenClaw：不再有任何运行期依赖。
# 旧对话库只作历史存档保留在 backups/legacy-agent-archive/（只读，不再增量同步）。
LLM_CONFIG = _env('RAG_LLM_CONFIG', os.path.join(DATA_DIR, 'config', 'models.json'))
VAULT_DIR = _env('RAG_VAULT_DIR', os.path.join(DATA_DIR, 'wiki'))
MINERU_BIN = _env('RAG_MINERU_BIN', os.path.join(BASE, 'venv/bin/mineru'))

# ---- 兄弟应用（三套系统按同级目录部署，不写死 /vol2）----
# 目录约定：BASE = <apps_root>/<kb_app>/rag-stack，故 apps_root 取 BASE 的上两级。
# 只要三个应用目录还并排放在同一个父目录下，整套搬到任何位置都能互相找到；
# 换了布局就用 RAG_APPS_ROOT / RAG_DSH_* / RAG_WB_* 覆盖，不必改代码。
APPS_ROOT = _env('RAG_APPS_ROOT', os.path.dirname(os.path.dirname(BASE)))
DSH_APP = _env('RAG_DSH_APP', os.path.join(APPS_ROOT, 'trim.dsh', 'app'))
DSH_HOME = _env('RAG_DSH_HOME', os.path.join(APPS_ROOT, 'trim.dsh', 'home'))
DSH_BIN = _env('RAG_DSH_BIN', os.path.join(DSH_APP, 'node_modules', '.bin', 'dsh'))
# DSH 的 API Key：优先环境变量，其次这份 env 文件（fnOS 应用配置目录，缺失则跳过）
DSH_ENV_FILE = _env('RAG_DSH_ENV_FILE',
                    os.path.join(APPS_ROOT, os.pardir, '@appconf', 'trim.dsh', 'dsh-web.env'))
WB_APP = _env('RAG_WB_APP', os.path.join(APPS_ROOT, 'trim.wb', 'app'))
WB_BUS_LOG = _env('RAG_WB_BUS_LOG',
                  os.path.join(WB_APP, 'bridge', 'state', 'messages.jsonl'))
# WorkBuddy 客户端（外部应用）的数据目录，名字带中文，只能用约定+可覆盖
XIAOMI_OPS = _env('RAG_XIAOMI_OPS',
                  os.path.join(APPS_ROOT, 'workbuddy', 'workbuddy', '我的助手', 'ops'))
# 投递目录（原 kb-drop）收进 KB 自己的 tree，随 KB 一起搬
KB_DROP = _KR['drop'] if KNOWLEDGE_ROOT else _env('RAG_KB_DROP', os.path.join(BASE, 'inbox', 'drop'))


def to_rel(p):
    """入库/落盘用：把 BASE 内的绝对路径转成相对路径（跨机器可移植）。

    不在 BASE 内的路径原样返回 —— 外部目录没法相对化，保留绝对路径是唯一选择。
    """
    try:
        r = os.path.relpath(os.path.abspath(p), BASE)
    except (ValueError, TypeError):
        return p
    return p if r.startswith(os.pardir) else r


def to_abs(p):
    """读取用：相对路径还原成绝对路径；已是绝对路径的原样返回（兼容旧数据）。"""
    if not p:
        return p
    return p if os.path.isabs(p) else os.path.join(BASE, p)


# ---- 办公智能体（agent/ 与 tools/）----
AGENT_HOME = _KR['agent'] if KNOWLEDGE_ROOT else _env('RAG_AGENT_HOME', os.path.join(DATA_DIR, 'agent'))
AGENT_STATE_DB = _env('RAG_AGENT_STATE_DB', os.path.join(AGENT_HOME, 'agent.db'))
AGENT_ATTACH_DIR = _env('RAG_AGENT_ATTACH_DIR', os.path.join(AGENT_HOME, 'attachments'))
AGENT_DOC_TEMPLATES = _env('RAG_AGENT_DOC_TEMPLATES', os.path.join(BASE, 'doc_templates'))
# IM 通道：用户发来的文件落这里；通道服务自己的状态放 CHANNEL_HOME
AGENT_IM_INBOX = _env('RAG_AGENT_IM_INBOX', os.path.join(AGENT_HOME, 'im_inbox'))
CHANNEL_HOME = _env('RAG_CHANNEL_HOME', os.path.join(AGENT_HOME, 'channel'))
CHANNEL_HEALTH_PORT = int(_env('RAG_CHANNEL_HEALTH_PORT', '8767'))
# 热上下文预算：送模型的历史最多占多少 token，超了把最老轮次换成摘要
AGENT_CONTEXT_TOKENS = int(_env('RAG_AGENT_CONTEXT_TOKENS', '24000'))
AGENT_MAX_STEPS = int(_env('RAG_AGENT_MAX_STEPS', '12'))
# 单轮输出上限。工具参数（尤其 doc_long_write 的 outline）本身就是几段 JSON，
# 4000 会在第 4 章被截断，参数变成非法 JSON，整次调用白跑（2026-12-05 实测）
AGENT_MAX_TOKENS = int(_env('RAG_AGENT_MAX_TOKENS', '8000'))
# 一轮对话的总时限。一份完整招标文件 6 章、上万字，串行写要 6-9 分钟，
# 600 秒会在最后一章前把它掐掉（2026-12-05 实测）。
AGENT_RUN_TIMEOUT = int(_env('RAG_AGENT_RUN_TIMEOUT', '1200'))

# ---- 服务 ----
HOST = _env('RAG_HOST', '0.0.0.0')
PORT = int(_env('RAG_PORT', '8765'))
API_PORT = int(_env('RAG_API_PORT', '8766'))
# 单次 HTTP 请求总量上限（多文件/整文件夹上传共用）。单文件上限见 MAX_FILE_MB；
# 两者关系在 MAX_FILE_MB 之后统一夹紧（至少装得下一个单文件）。
MAX_UPLOAD_MB = int(_env('RAG_MAX_UPLOAD_MB', '4096'))
# 配额（T3.9 权限配额）：装在别人机器上必须能兜住磁盘，详见 quota.py
QUOTA_ATTACH_MB = int(_env('RAG_QUOTA_ATTACH_MB', _env('RAG_MAX_FILE_MB', '1024')))
QUOTA_INBOX_MB = int(_env('RAG_QUOTA_INBOX_MB', '20480'))
QUOTA_DATA_MB = int(_env('RAG_QUOTA_DATA_MB', '30720'))
QUOTA_MAX_SESSIONS = int(_env('RAG_QUOTA_MAX_SESSIONS', '2000'))
# 单文件上限。旧值 100MB 会把整本影印 PDF、压缩包、短视频直接挡在门外，
# 用户看到的是「没有文件通过校验」。收件箱总量仍由 QUOTA_INBOX_MB(20G) 兜底。
MAX_FILE_MB = int(_env('RAG_MAX_FILE_MB', '1024'))
# 请求总量必须 >= 单文件上限，否则 201MB~1GB 的单文件会先被 Flask 413 拦住。
MAX_UPLOAD_MB = max(MAX_UPLOAD_MB, MAX_FILE_MB)
# 交付文件目录 —— 用户 2026-12-12 定的硬规矩：**所有**生成的文件只能落在这里，
# 而且必须是共享盘里他自己能在「飞牛 · 文件管理」里点开的目录，不能藏在
# @appdata 的应用目录里（以前落在 rag-stack/exports，手机端只看到聊天，找不到文件）。
# 装到别人机器上不一定有 /vol2，所以不写死，按四级解析：
#   ① 环境变量 RAG_OUTPUT_DIR / RAG_EXPORT_DIR
#   ② 用户选过的路径 data/config/output_dir.txt（tools/output_dir.py set 写入）
#   ③ 自动探测共享盘 /vol<N>/<uid>/输出文件/知识中枢输出文件（本机 1000 优先）
#   ④ 随程序走 <BASE>/exports —— 任何机器都写得进去，至少不会写不出来
OUTPUT_DIR_FILE = (os.path.join(_KR['config'], 'output_dir.txt') if KNOWLEDGE_ROOT
                   else _env('RAG_OUTPUT_DIR_FILE', os.path.join(DATA_DIR, 'config', 'output_dir.txt')))
SHARED_OUTPUT_HINT = '知识中枢输出文件'


def _shared_output_candidates() -> list[str]:
    """共享盘上的交付目录候选（本机约定排第一，其余按卷/用户目录顺序）。"""
    parents = ['/vol2/1000/输出文件']
    try:
        import glob
        for p in sorted(glob.glob('/vol[0-9]*/*/输出文件')):
            if p not in parents:
                parents.append(p)
    except Exception:
        pass
    return [os.path.join(p, SHARED_OUTPUT_HINT) for p in parents]


def resolve_output_dir(env=None, choices=None, isdir=None) -> tuple[str, str]:
    """解析交付目录，返回 (目录, 来源说明)。

    参数可注入（env / 候选目录 / isdir），为了让测试能在「没有 /vol2 的机器」上
    验证降级路径，而不是只在本机能过。
    """
    env = os.environ if env is None else env
    isdir = os.path.isdir if isdir is None else isdir
    if KNOWLEDGE_ROOT:
        return _KR['output'], '知识存储根目录'
    for name in ('RAG_OUTPUT_DIR', 'RAG_EXPORT_DIR'):
        v = (env.get(name) or '').strip()
        if v:
            return v, f'环境变量 {name}'
    chosen = ''
    try:
        with open(OUTPUT_DIR_FILE, encoding='utf-8') as f:
            chosen = f.read().strip()
    except OSError:
        chosen = ''
    if chosen and os.path.isabs(chosen):
        return chosen, f'配置文件 {OUTPUT_DIR_FILE}'
    for p in (choices if choices is not None else _shared_output_candidates()):
        # 共享盘目录本身可以按需创建，但父目录（用户建的「输出文件」）必须真在；
        # 不在就是这台机器没有共享盘 —— 别跑到根目录去瞎建。
        if isdir(os.path.dirname(p)):
            return p, '共享盘自动探测'
    return os.path.join(BASE, 'exports'), '随程序目录（本机未找到共享盘）'


OUTPUT_DIR, OUTPUT_DIR_SOURCE = resolve_output_dir()
EXPORT_DIR = OUTPUT_DIR


def output_dir_info() -> dict:
    """给 doctor / 设置页看：用的哪个目录、为什么是它、能不能写。"""
    return {
        'dir': EXPORT_DIR,
        'source': OUTPUT_DIR_SOURCE,
        'exists': os.path.isdir(EXPORT_DIR),
        'writable': os.access(EXPORT_DIR, os.W_OK) if os.path.isdir(EXPORT_DIR) else False,
        'config_file': OUTPUT_DIR_FILE,
    }


def set_output_dir(path: str) -> str:
    """记住用户选定的交付目录（写 data/config/output_dir.txt），**重启后生效**。

    先写探针再落盘：选到不可写的目录要当场报错，不能等用户写完稿才发现。
    """
    raw = str(path or '').strip()
    if not raw:
        raise ValueError('交付目录不能为空')
    path = os.path.abspath(os.path.expanduser(raw))
    os.makedirs(path, exist_ok=True)
    probe = os.path.join(path, '.write_probe')
    try:
        with open(probe, 'w', encoding='utf-8') as f:
            f.write('ok')
    finally:
        try:
            os.remove(probe)
        except OSError:
            pass
    os.makedirs(os.path.dirname(OUTPUT_DIR_FILE), exist_ok=True)
    tmp = OUTPUT_DIR_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(path + '\n')
    os.replace(tmp, OUTPUT_DIR_FILE)
    return path


def ensure_output_dir() -> str:
    """交付目录必须存在且可写；建不出来就直接报错，不许悄悄写到别处。"""
    os.makedirs(EXPORT_DIR, exist_ok=True)
    probe = os.path.join(EXPORT_DIR, '.write_probe')
    try:
        with open(probe, 'w', encoding='utf-8') as f:
            f.write('ok')
        os.remove(probe)
    except OSError as e:
        raise RuntimeError(f'交付目录不可写：{EXPORT_DIR}（{e}）') from e
    return EXPORT_DIR


def in_output_dir(path: str) -> bool:
    """这个路径是否在交付目录里（realpath 归一后比前缀，防 ../ 绕过）。"""
    try:
        real = os.path.realpath(path)
        root = os.path.realpath(EXPORT_DIR)
    except Exception:
        return False
    return real == root or real.startswith(root + os.sep)
OCR_MAX_PAGES = int(_env('RAG_OCR_MAX_PAGES', '10'))
OCR_TIMEOUT = int(_env('RAG_OCR_TIMEOUT', '180'))

os.environ.setdefault('HF_HUB_OFFLINE', '1')


# ==================== 版权与归属（2026-12-12 用户要求）====================
# 用户原话：「整个系统没有相关的产权信息，我费这么大劲做这么个系统，最后连我的名字都没有，
# 这也不合适啊……在很多地方是不是都应该加上我的版权信息？」
#
# 归属只认这一处：页脚、关于卡片、Office 文档属性、/api/health 都从这里取。
# 换交付人/换单位只改环境变量，别去模板里逐处替换（KB_OWNER / KB_ORG / KB_VERSION）。
# 2026-12-12 一度把默认值清空（"开源代码里不留个人署名"）；
# 2026-12-13 作者要求恢复：安装包、页脚、关于页都要署他的名，LICENSE 里本来也就是他。
# 落回默认值，两个安装包（macOS / 飞牛）就只有一个署名来源，不用每次构建传环境变量。
OWNER = _env('KB_OWNER', '方志宁')
ORG = _env('KB_ORG', '')
WECHAT = _env('KB_WECHAT', '')
MOBILE = _env('KB_MOBILE', '')
PRODUCT = '知识中枢'
VERSION = _env('KB_VERSION', '2.0.34')
# 许可：仓库 LICENSE 是 MIT；换许可只改这里一处，关于页与 /api/about 都跟着变。
LICENSE = _env('KB_LICENSE', 'MIT')
COPYRIGHT = (f'© {_time_mod.strftime("%Y")} {OWNER} · {PRODUCT}' if OWNER
             else f'© {_time_mod.strftime("%Y")} {PRODUCT}')
LICENSE_TEXT = (f'{LICENSE} 许可' if LICENSE.upper() == 'MIT'
                else (LICENSE or '保留所有权利'))


def contact_text() -> str:
    """联系方式一行：默认微信；配了手机号就一起写。"""
    parts = []
    if WECHAT:
        parts.append(f'微信 {WECHAT}')
    if MOBILE:
        parts.append(f'手机 {MOBILE}')
    return ' · '.join(parts)


def copyright_text(with_version: bool = True, with_contact: bool = False) -> str:
    """一行版权串：页脚、文档页脚、关于卡片共用。"""
    out = f'{COPYRIGHT} v{VERSION}' if with_version else COPYRIGHT
    c = contact_text() if with_contact else ''
    return f'{out} · {c}' if c else out


def owner_line() -> str:
    """带单位的署名：没配署名就退回产品名，不让界面出现空署名。"""
    if not OWNER:
        return PRODUCT
    return f'{OWNER}（{ORG}）' if ORG else OWNER


def stamp_office_props(obj, title: str = '') -> None:
    """把作者/版权写进 Word / PPT 的「文档属性」（核心属性），导出物不管转到谁手里都留得住名字。

    属性名按 python-docx / python-pptx 的 core_properties 来；哪个字段不支持就跳过，
    绝不因为写属性失败而让文档生成失败。
    """
    cp = getattr(obj, 'core_properties', None)
    if cp is None:
        return
    vals = {
        'author': OWNER,
        'last_modified_by': OWNER,
        'comments': f'由 {PRODUCT} 生成 · {copyright_text(with_contact=True)}',
        'category': PRODUCT,
        'keywords': f'{PRODUCT},{OWNER}',
    }
    if title:
        vals['title'] = title[:200]
    for k, v in vals.items():
        try:
            setattr(cp, k, v)
        except Exception:  # noqa: BLE001 某些实现没有该字段
            pass
    try:
        import datetime as _dt
        cp.created = cp.modified = _dt.datetime.now()
    except Exception:  # noqa: BLE001
        pass
