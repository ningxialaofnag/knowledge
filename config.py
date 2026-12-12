"""全局配置 - 所有可外部覆盖的路径集中于此。

优先级: 环境变量 > 默认值。硬编码路径仅作为本机默认，便于其他环境部署。
"""
import os

BASE = os.path.dirname(os.path.abspath(__file__))


def _env(name, default):
    v = os.environ.get(name)
    return v if v not in (None, '') else default


# ---- 目录 ----
DATA_DIR = _env('RAG_DATA_DIR', os.path.join(BASE, 'data'))
SOURCES_DIR = _env('RAG_SOURCES_DIR', os.path.join(BASE, 'sources'))
WORKDOCS_DIR = _env('RAG_WORKDOCS_DIR', os.path.join(SOURCES_DIR, 'workdocs'))
WIKI_DIR = _env('RAG_WIKI_DIR', os.path.join(BASE, 'wiki'))
CONV_DIR = _env('RAG_CONV_DIR', os.path.join(DATA_DIR, 'conversations'))
KPAGE_DIR = _env('RAG_KPAGE_DIR', os.path.join(DATA_DIR, 'knowledge_pages'))
DB_DIR = _env('RAG_DB_DIR', os.path.join(DATA_DIR, 'lancedb'))
LOG_DIR = _env('RAG_LOG_DIR', os.path.join(BASE, 'logs'))
INBOX_DIR = _env('RAG_INBOX_DIR', os.path.join(BASE, 'inbox'))
MODEL_PATH = _env('RAG_MODEL_PATH',
                  os.path.join(BASE, 'models/models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master'))
# ONNX Runtime FP32 编码器（与 MODEL_PATH 逐位一致的向量，CPU 上快 1.5-2×）
ONNX_MODEL_PATH = _env('RAG_ONNX_MODEL',
                       os.path.join(BASE, 'models/onnx/bge-small-zh-v1.5.onnx'))

# ---- 外部系统 ----
# 2026-12-06 已彻底移除 OpenClaw：不再有任何运行期依赖。
# 旧对话库只作历史存档保留在 backups/legacy-agent-archive/（只读，不再增量同步）。
AGENT_DB = _env('RAG_AGENT_DB', os.path.join(BASE, 'backups', 'legacy-agent-archive', 'legacy-conv.sqlite'))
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
KB_DROP = _env('RAG_KB_DROP', os.path.join(BASE, 'inbox', 'drop'))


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
AGENT_HOME = _env('RAG_AGENT_HOME', os.path.join(DATA_DIR, 'agent'))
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
MAX_UPLOAD_MB = int(_env('RAG_MAX_UPLOAD_MB', '200'))
# 配额（T3.9 权限配额）：装在别人机器上必须能兜住磁盘，详见 quota.py
QUOTA_ATTACH_MB = int(_env('RAG_QUOTA_ATTACH_MB', _env('RAG_MAX_FILE_MB', '1024')))
QUOTA_INBOX_MB = int(_env('RAG_QUOTA_INBOX_MB', '20480'))
QUOTA_DATA_MB = int(_env('RAG_QUOTA_DATA_MB', '30720'))
QUOTA_MAX_SESSIONS = int(_env('RAG_QUOTA_MAX_SESSIONS', '2000'))
# 单文件上限。旧值 100MB 会把整本影印 PDF、压缩包、短视频直接挡在门外，
# 用户看到的是「没有文件通过校验」。收件箱总量仍由 QUOTA_INBOX_MB(20G) 兜底。
MAX_FILE_MB = int(_env('RAG_MAX_FILE_MB', '1024'))
# 交付文件目录 —— 用户 2026-12-12 定的硬规矩：**所有**生成的文件只能落在这里，
# 而且必须是共享盘里他自己能在「飞牛 · 文件管理」里点开的目录，不能藏在
# @appdata 的应用目录里（以前落在 rag-stack/exports，手机端只看到聊天，找不到文件）。
# 卷只有 /vol2（本机没有 /vol1）；/vol2/1000/输出文件 是用户建的共享文件夹。
# 环境变量 RAG_EXPORT_DIR 仍然可覆盖（测试/试跑用它指到临时目录，别往共享盘倒垃圾）。
OUTPUT_DIR = _env('RAG_EXPORT_DIR', '/vol2/1000/输出文件/知识中枢输出文件')
EXPORT_DIR = OUTPUT_DIR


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
