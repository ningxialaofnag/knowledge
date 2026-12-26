"""kb_core 配置：知识数据根 / 产品代码根 / 交付目录分离。

优先使用新环境变量（KB_*），并兼容旧部署仍在使用的 RAG_* 变量。
本模块只算路径与读取环境，不启动服务、不读模型凭据。
"""
from __future__ import annotations

import glob
import os


def _env(*names: str, default=None):
    for name in names:
        value = os.environ.get(name)
        if value not in (None, ""):
            return value
    return default


# kb-next 仓库根。kb_core 位于 <repo>/src/kb_core。
CODE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 知识数据根；生产切换时可指向旧 0.0.109 仓库根，只读复用 lancedb / graph / kpages。
KB_ROOT = _env("KB_ROOT", default=CODE_ROOT)


def _knowledge_root() -> str:
    """S-616 统一知识存储根：优先环境变量，其次应用级指针文件；没配返回空串。"""
    for name in ("KB_KNOWLEDGE_ROOT", "KB_STORAGE_ROOT"):
        value = (os.environ.get(name) or "").strip()
        if value:
            return os.path.realpath(os.path.abspath(os.path.expanduser(value)))
    pointer = (os.environ.get("KB_STORAGE_ROOT_FILE") or "").strip()
    if not pointer:
        pointer = os.path.join(os.path.dirname(CODE_ROOT), "知识存储位置.txt")
    try:
        with open(pointer, encoding="utf-8") as f:
            for line in f:
                value = line.strip()
                if value and not value.startswith("#"):
                    return os.path.realpath(os.path.abspath(os.path.expanduser(value)))
    except OSError:
        pass
    return ""


KNOWLEDGE_ROOT = _knowledge_root()
_KR = {}
if KNOWLEDGE_ROOT:
    _KR = {
        "data": os.path.join(KNOWLEDGE_ROOT, "系统数据"),
        "sources": os.path.join(KNOWLEDGE_ROOT, "原件库"),
        "workdocs": os.path.join(KNOWLEDGE_ROOT, "原件库", "我的文档"),
        "workdocs_list": os.path.join(KNOWLEDGE_ROOT, "知识库位置.txt"),
        "conv": os.path.join(KNOWLEDGE_ROOT, "对话记录"),
        "inbox": os.path.join(KNOWLEDGE_ROOT, "收件箱"),
        "logs": os.path.join(KNOWLEDGE_ROOT, "日志"),
        "output": os.path.join(KNOWLEDGE_ROOT, "导出"),
        "agent": os.path.join(KNOWLEDGE_ROOT, "系统数据", "agent"),
        "wiki": os.path.join(KNOWLEDGE_ROOT, "系统数据", "wiki"),
        "config": os.path.join(KNOWLEDGE_ROOT, "系统数据", "config"),
    }

KB_DATA_ROOT = _KR["data"] if KNOWLEDGE_ROOT else _env(
    "KB_DATA_DIR", "KB_DATA_ROOT", "RAG_DATA_DIR", default=os.path.join(KB_ROOT, "data"))
KB_SOURCES_ROOT = _KR["sources"] if KNOWLEDGE_ROOT else _env(
    "KB_SOURCES_DIR", "KB_SOURCES_ROOT", "RAG_SOURCES_DIR", default=os.path.join(KB_ROOT, "sources"))


def _workdocs_from_list(data_dir: str, explicit: str = "") -> str:
    """``知识库位置.txt`` 第一行是用户选定的工作目录（安装器/设置页写它）。"""
    path = (explicit or "").strip()
    if not path:
        path = os.path.join(os.path.dirname(os.path.abspath(data_dir)), "知识库位置.txt")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                raw = line.strip()
                if raw and not raw.startswith("#"):
                    return os.path.realpath(os.path.expanduser(raw))
    except OSError:
        pass
    return ""


_WORKDOCS_SAVED = _workdocs_from_list(
    KB_DATA_ROOT,
    (_KR.get("workdocs_list", "") if KNOWLEDGE_ROOT else "")
    or os.environ.get("RAG_WORKDOCS_LIST") or os.environ.get("KB_WORKDOCS_LIST") or "",
)
KB_WORKDOCS_DIR = (_WORKDOCS_SAVED or _KR["workdocs"]) if KNOWLEDGE_ROOT else (
    _WORKDOCS_SAVED or _env(
        "KB_WORKDOCS_DIR", "RAG_WORKDOCS_DIR", default=os.path.join(KB_SOURCES_ROOT, "workdocs")))
KB_INBOX_DIR = _KR["inbox"] if KNOWLEDGE_ROOT else _env(
    "KB_INBOX_DIR", "RAG_INBOX_DIR", default=os.path.join(KB_ROOT, "inbox"))
KB_LOG_DIR = _KR["logs"] if KNOWLEDGE_ROOT else _env(
    "KB_LOG_DIR", "RAG_LOG_DIR", default=os.path.join(KB_ROOT, "logs"))
KB_CONV_DIR = _KR["conv"] if KNOWLEDGE_ROOT else _env(
    "KB_CONV_DIR", "RAG_CONV_DIR", default=os.path.join(KB_DATA_ROOT, "conversations"))
KB_KPAGE_DIR = os.path.join(_KR["data"], "knowledge_pages") if KNOWLEDGE_ROOT else _env(
    "KB_KPAGE_DIR", "RAG_KPAGE_DIR", default=os.path.join(KB_DATA_ROOT, "knowledge_pages"))
KB_DB_DIR = os.path.join(_KR["data"], "lancedb") if KNOWLEDGE_ROOT else _env(
    "KB_DB_DIR", "RAG_DB_DIR", default=os.path.join(KB_DATA_ROOT, "lancedb"))
KB_VAULT_DIR = _KR["wiki"] if KNOWLEDGE_ROOT else _env(
    "KB_VAULT_DIR", "RAG_VAULT_DIR", default=os.path.join(KB_DATA_ROOT, "wiki"))
KB_AGENT_HOME = _KR["agent"] if KNOWLEDGE_ROOT else _env(
    "KB_AGENT_HOME", "RAG_AGENT_HOME", default=os.path.join(KB_DATA_ROOT, "agent"))
# 会话资料索引根。第 14 步起新产品使用 data/product/materials；未设置时沿用
# 旧口径 KB_DATA_ROOT/agent_materials，保证旧调用与回归测试兼容。
KB_MATERIALS_DIR = (os.path.join(_KR["data"], "agent_materials") if KNOWLEDGE_ROOT
                    else _env("KB_MATERIALS_DIR", default=os.path.join(KB_DATA_ROOT, "agent_materials")))

# IM 通道收到的图片/文件落盘目录（与旧通道行为一致，doc_read 可读）。
AGENT_IM_INBOX = _env("KB_AGENT_IM_INBOX", "RAG_AGENT_IM_INBOX", default="")
# Agent 会话附件目录（兼容旧 doc_read 允许根；新版未使用时可为空）。
AGENT_ATTACH_DIR = _env("KB_AGENT_ATTACH_DIR", "RAG_AGENT_ATTACH_DIR", default="")

KB_MODEL_PATH = _env(
    "KB_MODEL_PATH", "RAG_MODEL_PATH",
    default=os.path.join(
        CODE_ROOT, "models",
        "models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master",
    ),
)
KB_ONNX_MODEL_PATH = _env(
    "KB_ONNX_MODEL", "RAG_ONNX_MODEL",
    default=os.path.join(CODE_ROOT, "models/onnx/bge-small-zh-v1.5.onnx"),
)
KB_OCR_MAX_PAGES = int(_env("KB_OCR_MAX_PAGES", "RAG_OCR_MAX_PAGES", default="10"))

def find_resource(name: str, *, directory: bool = False) -> str:
    """A-48：在源码树/安装环境祖先目录里找顶层资源（builtin/、LICENSES/ 等）。

    源码运行：kb-next/src/kb_core/config.py 向上找到 kb-next/builtin；
    wheel 安装：site-packages/kb_core/config.py 向上找到安装前缀里的 builtin（或被
    打包进任意祖先目录的资源）。都没有时回退旧 CODE_ROOT 位置。
    """
    here = os.path.abspath(__file__)
    cur = os.path.dirname(here)
    for _ in range(10):
        candidate = os.path.join(cur, name)
        if os.path.isdir(candidate) if directory else os.path.isfile(candidate):
            return candidate
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return os.path.join(CODE_ROOT, name)


# 内置资源根；第 3 步先建立读取位置，第 9 步把 11 个 Skill / 8 模板 / 规则迁进来。
BUILTIN_DIR = _env("KB_BUILTIN_DIR", default=find_resource("builtin", directory=True))
KB_BUILTIN_SKILLS_DIR = _env("KB_BUILTIN_SKILLS_DIR",
                             default=os.path.join(BUILTIN_DIR, "skills"))
KB_USER_SKILLS_DIR = _env("KB_USER_SKILLS_DIR",
                          default=os.path.join(BUILTIN_DIR, "user_skills"))
KB_DOC_TEMPLATES_DIR = _env("KB_DOC_TEMPLATES_DIR",
                            default=os.path.join(BUILTIN_DIR, "doc_templates"))
KB_WRITING_RULES_DIR = _env("KB_WRITING_RULES_DIR",
                            default=os.path.join(BUILTIN_DIR, "writing_rules"))

# 旧 doc_render 工具只用它找本机的 LibreOffice 命令行；缺失时工具会如实报错。
_APPS_ROOT = os.path.dirname(CODE_ROOT)
KB_DSH_APP = _env("KB_DSH_APP", "RAG_DSH_APP",
                  default=os.path.join(_APPS_ROOT, "trim.dsh", "app"))

# 交付目录（用户能在文件管理里点开的目录）。
KB_OUTPUT_DIR_FILE = (os.path.join(_KR["config"], "output_dir.txt") if KNOWLEDGE_ROOT else _env(
    "KB_OUTPUT_DIR_FILE", "RAG_OUTPUT_DIR_FILE",
    default=os.path.join(KB_DATA_ROOT, "config", "output_dir.txt")))
SHARED_OUTPUT_HINT = "知识中枢输出文件"


def to_rel(path: str) -> str:
    """入库/落盘用：把 KB_ROOT 内的绝对路径转成相对路径。"""
    try:
        rel = os.path.relpath(os.path.abspath(path), KB_ROOT)
    except (ValueError, TypeError):
        return path
    return path if rel.startswith(os.pardir) else rel


def to_abs(path: str) -> str:
    """读取用：相对路径按 KB_ROOT 还原。"""
    if not path:
        return path
    return path if os.path.isabs(path) else os.path.join(KB_ROOT, path)


def _shared_output_candidates() -> list[str]:
    parents = ["/vol2/1000/输出文件"]
    try:
        for p in sorted(glob.glob("/vol[0-9]*/*/输出文件")):
            if p not in parents:
                parents.append(p)
    except Exception:  # noqa: BLE001
        pass
    return [os.path.join(p, SHARED_OUTPUT_HINT) for p in parents]


def resolve_output_dir(env=None, choices=None, isdir=None) -> tuple[str, str]:
    env = os.environ if env is None else env
    isdir = os.path.isdir if isdir is None else isdir
    if KNOWLEDGE_ROOT:
        return _KR["output"], "知识存储根目录"
    for name in ("KB_OUTPUT_DIR", "KB_OUTPUT_ROOT", "RAG_OUTPUT_DIR", "RAG_EXPORT_DIR"):
        value = (env.get(name) or "").strip()
        if value:
            return value, f"环境变量 {name}"
    chosen = ""
    try:
        with open(KB_OUTPUT_DIR_FILE, encoding="utf-8") as f:
            chosen = f.read().strip()
    except OSError:
        chosen = ""
    if chosen and os.path.isabs(chosen):
        return chosen, f"配置文件 {KB_OUTPUT_DIR_FILE}"
    for p in (choices if choices is not None else _shared_output_candidates()):
        if isdir(os.path.dirname(p)):
            return p, "共享盘自动探测"
    return os.path.join(KB_ROOT, "exports"), "随知识数据根（本机未找到共享盘）"


KB_OUTPUT_ROOT, KB_OUTPUT_ROOT_SOURCE = resolve_output_dir()


def output_dir_info() -> dict:
    return {
        "dir": KB_OUTPUT_ROOT,
        "source": KB_OUTPUT_ROOT_SOURCE,
        "exists": os.path.isdir(KB_OUTPUT_ROOT),
        "writable": os.access(KB_OUTPUT_ROOT, os.W_OK) if os.path.isdir(KB_OUTPUT_ROOT) else False,
        "config_file": KB_OUTPUT_DIR_FILE,
    }


def set_output_dir(path: str) -> str:
    path = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not path:
        raise ValueError("交付目录不能为空")
    os.makedirs(path, exist_ok=True)
    probe = os.path.join(path, ".write_probe")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
    finally:
        try:
            os.remove(probe)
        except OSError:
            pass
    os.makedirs(os.path.dirname(KB_OUTPUT_DIR_FILE), exist_ok=True)
    tmp = KB_OUTPUT_DIR_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(path + "\n")
    os.replace(tmp, KB_OUTPUT_DIR_FILE)
    return path


def ensure_output_dir() -> str:
    os.makedirs(KB_OUTPUT_ROOT, exist_ok=True)
    probe = os.path.join(KB_OUTPUT_ROOT, ".write_probe")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
    except OSError as e:
        raise RuntimeError(f"交付目录不可写：{KB_OUTPUT_ROOT}（{e}）") from e
    return KB_OUTPUT_ROOT


def in_output_dir(path: str) -> bool:
    try:
        real = os.path.realpath(path)
        root = os.path.realpath(KB_OUTPUT_ROOT)
    except Exception:
        return False
    return real == root or real.startswith(root + os.sep)


os.environ.setdefault("HF_HUB_OFFLINE", "1")
