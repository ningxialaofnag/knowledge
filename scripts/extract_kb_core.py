#!/usr/bin/env python3
"""第 3 步：从旧 rag-stack 抽出纯知识内核 kb_core。

这是构建期工具，不在运行期引用旧仓库。它可以重复执行；每次只重写下列映射内的
文件，`config.py` / `model_port.py` / `stats.py` / `workflow_config.py` /
`ingest.py` / `__init__.py` 等产品手写文件不在此脚本内。

用法：
    python scripts/extract_kb_core.py \
        --source ../rag-stack --target src/kb_core
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = (
    "# 由 scripts/extract_kb_core.py 从 rag-stack/{src} 抽出；"
    "不要直接改，改脚本后重跑。\n"
)


def _pairs(source: Path) -> list[tuple[str, str]]:
    pairs = [
        ("rag_utils.py", "rag_utils.py"),
        ("hybrid_search.py", "retrieval.py"),
        ("embed_onnx.py", "embedding.py"),
        ("bm25_fast.py", "bm25.py"),
        ("bm25_build.py", "bm25_build.py"),
        ("wiki_engine.py", "wiki_engine.py"),
        ("qa_engine.py", "qa.py"),
        ("agent_materials.py", "materials.py"),
        ("work_library.py", "work_library.py"),
        ("agent/skills.py", "skills.py"),
        ("agent/profile.py", "profile.py"),
        ("agent/delivery.py", "delivery.py"),
        ("agent/workflows/long_doc.py", "workflows/long_doc.py"),
        ("agent/workflows/need_spec.py", "workflows/need_spec.py"),
        ("graph_tools.py", "knowledge/graph_tools.py"),
        ("wiki_compiler.py", "knowledge/wiki_compiler.py"),
        ("docindex.py", "knowledge/docindex.py"),
        ("docroots.py", "knowledge/docroots.py"),
    ]
    for name in (
        "doc_check", "doc_image", "doc_read", "doc_render", "doc_revise",
        "doc_rules", "doc_skill", "doc_template", "doc_write", "kb_ingest",
        "kb_search", "long_doc", "pdf_write", "ppt_write", "profile",
        "std_check", "xlsx_write", "diagram", "docx_kit", "naming",
        "output_dir", "ocr_eta", "pdf_textfix",
    ):
        pairs.append((f"tools/{name}.py", f"tools/{name}.py"))
    pairs.append(("tools/registry.py", "tools/registry.py"))
    for name in (
        "agents", "audit", "convfetch", "draft", "intent", "pack", "pipeline",
        "revise", "router", "spec", "timefocus", "workflows",
    ):
        pairs.append((f"writing_v2/{name}.py", f"writing/{name}.py"))
    return pairs


IMPORT_REWRITES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^import config as (\w+)\b"), r"from kb_core import config as \1"),
    (re.compile(r"^import config\b"), "from kb_core import config"),
    (re.compile(r"^import rag_utils(?: as (\w+))?\b"),
     lambda m: "from kb_core import rag_utils as " + (m.group(1) or "rag_utils")),
    (re.compile(r"^import llm_client\b"), "from kb_core import model_port"),
    (re.compile(r"^import qa_engine\b"), "from kb_core import qa as qa_engine"),
    (re.compile(r"^import hybrid_search(?: as (\w+))?\b"),
     lambda m: "from kb_core import retrieval as " + (m.group(1) or "hybrid_search")),
    (re.compile(r"^import wiki_engine(?: as (\w+))?\b"),
     lambda m: "from kb_core import wiki_engine as " + (m.group(1) or "wiki_engine")),
    (re.compile(r"^import bm25_fast\b"), "from kb_core import bm25 as bm25_fast"),
    # 旧 embed_onnx.py 在新仓库改名为 kb_core.embedding；函数内的延迟导入也要改。
    (re.compile(r"^from embed_onnx import (.+)$"), r"from kb_core.embedding import \1"),
    (re.compile(r"^import embed_onnx(?: as (\w+))?\b"),
     lambda m: "from kb_core import embedding" + (f" as {m.group(1)}" if m.group(1) else "")),
    (re.compile(r"^import workflow_config(?: as (\w+))?\b"),
     lambda m: "from kb_core import workflow_config as " + (m.group(1) or "workflow_config")),
    (re.compile(r"^import insights\b"), "from kb_core import stats"),
    (re.compile(r"^import agent_materials as (\w+)\b"),
     r"from kb_core import materials as \1"),
    (re.compile(r"^import work_library(?: as (\w+))?\b"),
     lambda m: "from kb_core import work_library as " + (m.group(1) or "work_library")),
    (re.compile(r"^import upload_handler as (\w+)\b"),
     r"from kb_core import ingest as \1"),
    (re.compile(r"^from agent import (profile|skills)(?: as (\w+))?\b"),
     lambda m: "from kb_core import " + m.group(1) + (f" as {m.group(2)}" if m.group(2) else "")),
    (re.compile(r"^from agent\.workflows import (\w+)(?: as (\w+))?\b"),
     lambda m: "from kb_core.workflows import " + m.group(1)
               + (f" as {m.group(2)}" if m.group(2) else "")),
    (re.compile(r"^from agent\.workflows\.([\w.]+) import (.+)$", re.M),
     lambda m: "from kb_core.workflows." + m.group(1) + " import " + m.group(2)),
    (re.compile(r"^from tools import (\w+)(?: as (\w+))?\b"),
     lambda m: "from kb_core.tools import " + m.group(1)
               + (f" as {m.group(2)}" if m.group(2) else "")),
    (re.compile(r"^from tools\.([\w.]+) import (.+)$", re.M),
     lambda m: "from kb_core.tools." + m.group(1) + " import " + m.group(2)),
    (re.compile(r"^from writing_v2 import (.+)$", re.M),
     lambda m: "from kb_core.writing import " + m.group(1)),
    (re.compile(r"^from writing_v2\.([\w.]+) import (.+)$", re.M),
     lambda m: "from kb_core.writing." + m.group(1) + " import " + m.group(2)),
    (re.compile(r"^import writing_v2\.([\w.]+) as (\w+)$", re.M),
     lambda m: "from kb_core.writing import " + m.group(1) + " as " + m.group(2)),
]

ATTR_REWRITES = {
    "BASE": "KB_ROOT",
    "DATA_DIR": "KB_DATA_ROOT",
    "SOURCES_DIR": "KB_SOURCES_ROOT",
    "WORKDOCS_DIR": "KB_WORKDOCS_DIR",
    "EXPORT_DIR": "KB_OUTPUT_ROOT",
    "OUTPUT_DIR_FILE": "KB_OUTPUT_DIR_FILE",
    "DB_DIR": "KB_DB_DIR",
    "KPAGE_DIR": "KB_KPAGE_DIR",
    "AGENT_HOME": "KB_AGENT_HOME",
    "MODEL_PATH": "KB_MODEL_PATH",
    "ONNX_MODEL_PATH": "KB_ONNX_MODEL_PATH",
    "OCR_MAX_PAGES": "KB_OCR_MAX_PAGES",
    "DSH_APP": "KB_DSH_APP",
    "VAULT_DIR": "KB_VAULT_DIR",
}


def codemod(text: str, src: str) -> str:
    # 1) 顶层模块导入改成 kb_core.*，不留下依赖工作目录的裸 import。
    text = re.sub(r"(?m)^(\s*)from tools import \(", r"\1from kb_core.tools import (", text)
    new_lines = []
    for line in text.splitlines():
        indent = line[:len(line) - len(line.lstrip())]
        body = line.lstrip()
        if body.startswith(("import ", "from ")):
            for pattern, repl in IMPORT_REWRITES:
                new_body = pattern.sub(repl, body)
                if new_body != body:
                    body = new_body
                    break
        new_lines.append(indent + body)
    text = "\n".join(new_lines) + ("\n" if text.endswith("\n") else "")

    # 2) 进程内配置路径使用新仓库的公开名。
    for old, new in ATTR_REWRITES.items():
        text = re.sub(
            rf"\b(config|_config|_root|_cfg|_config)\.{old}\b",
            lambda m, n=new: f"{m.group(1)}.{n}",
            text,
        )

    # 3) 内置资源在 kb-next 仓库根，不在旧项目根；按目录名精确替换。
    text = text.replace("os.path.join(config.KB_ROOT, 'doc_templates')",
                        "config.KB_DOC_TEMPLATES_DIR")
    text = text.replace("os.path.join(config.KB_ROOT, 'writing', 'rules')",
                        "config.KB_WRITING_RULES_DIR")
    text = text.replace("os.path.join(config.KB_ROOT, 'writing', 'rules', 'master-style.md')",
                        "os.path.join(config.KB_WRITING_RULES_DIR, 'master-style.md')")
    text = text.replace("os.path.join(config.KB_ROOT, 'skills')",
                        "config.KB_BUILTIN_SKILLS_DIR")
    text = text.replace("os.path.join(config.KB_ROOT, 'logs')", "config.KB_LOG_DIR")
    text = text.replace("getattr(config, 'BASE', '')", "config.KB_ROOT")
    text = text.replace("getattr(config, 'EXPORT_DIR', '')", "config.KB_OUTPUT_ROOT")
    text = text.replace("getattr(config, 'WORKDOCS_DIR', '')", "config.KB_WORKDOCS_DIR")
    text = text.replace("getattr(config, 'INBOX_DIR', '')", "config.KB_INBOX_DIR")

    # 4) 旧 agent 运行时的仓库根/落盘目录改到 kb_core 的数据根。
    text = text.replace(
        "_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))",
        "_REPO = config.KB_ROOT",
    )
    text = text.replace("os.path.join(_REPO, 'logs')", "config.KB_LOG_DIR")
    text = text.replace("os.path.join(_REPO, 'logs',", "os.path.join(config.KB_LOG_DIR,")
    text = text.replace("os.path.join(_REPO, 'data', 'agent', 'drafts')",
                        "os.path.join(config.KB_AGENT_HOME, 'drafts')")

    # 5) 旧 Flask 通用安全安装只属于 HTTP 层，不进入 kb_core。
    if src == "rag_utils.py":
        marker = "# --------------------------------------------------------------------------\n" \
                 "# Flask 通用安全安装"
        if marker in text:
            text = text.split(marker, 1)[0].rstrip() + "\n"
        text = text.replace("import flask", "").replace("import flask_cors", "")
        text = text.replace(
            "本模块不依赖 Flask 以外的第三方库。",
            "本模块只用标准库，不依赖 Flask。",
        )
        text = text.replace(
            "BASE = os.path.dirname(os.path.abspath(__file__))\n"
            "LOG_DIR = os.path.join(BASE, 'logs')",
            "from kb_core import config\n"
            "BASE = config.KB_ROOT\n"
            "LOG_DIR = config.KB_LOG_DIR",
        )

    # agent/profile 旧版按文件位置自算 data 根；迁到 kb_core 后统一走 config。
    if src == "agent/profile.py":
        text = text.replace(
            "import config\n" if "import config" in text else "import tempfile",
            "import tempfile",
        )
        text = text.replace(
            "import tempfile\n",
            "import tempfile\n\nfrom kb_core import config\n",
            1,
        )
        text = text.replace(
            "BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n"
            "DATA = os.path.join(BASE, 'data', 'agent')\n"
            "PATH = os.path.join(DATA, 'profile.json')",
            "DATA = config.KB_AGENT_HOME\n"
            "PATH = os.path.join(DATA, 'profile.json')",
        )

    # 资料服务：新调用方拿 ProductFileService 的 artifact 引用，核心不再复制
    # 上传文件字节；旧 filename+bytes 入口保留给迁移期回归。
    if src == "agent_materials.py":
        start = text.index("def add_file(")
        end = text.index("def _insert(")
        text = text[:start] + ADD_FILE_ARTIFACT + "\n\n" + text[end:]
        text = text.replace(
            "def public(it: dict) -> dict:\n"
            "    return {k: it.get(k) for k in ('id', 'name', 'kind', 'ext', 'chars', 'created',\n"
            "                                   'enabled')}",
            "def public(it: dict) -> dict:\n"
            "    out = {k: it.get(k) for k in ('id', 'name', 'kind', 'ext', 'chars', 'created',\n"
            "                                  'enabled')}\n"
            "    if it.get('artifact_id'):\n"
            "        out['artifact_id'] = it['artifact_id']\n"
            "        out['mime'] = it.get('mime') or ''\n"
            "    return out",
        )

    # 第 3 步只迁落盘/排队，不迁旧后台入库 worker；工具回执必须如实说明。
    if src == "tools/kb_ingest.py":
        text = text.replace("        conn = None\n", "")
        text = text.replace(
            "入库走现有流水线（upload_handler.save_upload + trigger_ingest），\n"
            "不另建一套，免得两份解析逻辑漂移。",
            "第 3 步只迁落盘与排队信号；内容解析/向量化 worker 后由产品层接入。",
        )
        text = text.replace(
            "    return (f'已存入知识库：{dst}\\n'\n"
            "            f'分类：{folder}｜已提交后台向量化{\"（排队中）\" if queued else \"\"}。'\n"
            "            f'通常几十秒后可被检索到。')",
            "    state = '已登记待入库' if queued else '待后台任务接收'\n"
            "    return (f'已存入知识收件箱：{dst}\\n'\n"
            "            f'分类：{folder}｜{state}（后台解析/向量化 worker 尚未迁入本步）。')",
        )

    # 6) 旧 insights 的位置函数迁到 kb_core.stats。
    text = text.replace("insights.relevant_hits", "stats.relevant_hits")
    text = text.replace("insights.inventory", "stats.inventory")
    text = text.replace("insights.load_kpages", "stats.load_kpages")
    # 7) 模型调用统一走 kb_core.model_port，不再有 llm_client 这个执行入口。
    text = text.replace("llm_client.", "model_port.")

    return text


ADD_FILE_ARTIFACT = '''def add_file(sid: str, filename: str = '', data: bytes | None = None, *,
             artifact_id: str = '', name: str = '', mime: str = '',
             text: str = '') -> dict:
    """加入一份用户资料。

    新产品调用方传入 ArtifactService 的引用：
        add_file(sid, artifact_id=..., name=..., mime=..., text=...)
    核心只保存文本、元数据与 artifact_id，不复制文件字节；文件字节由
    ProductFileService 管理。缺少 artifact_id 时直接拒绝，不退回本地拷贝。
    """
    if not artifact_id:
        raise ValueError('add_file 需要 artifact_id；文件字节由 ProductFileService 管理')
    filename = os.path.basename(str(name or filename or 'unnamed'))
    ext = os.path.splitext(filename)[1].lower()
    d = _load(sid)
    iid = _new_id()

    parsed = str(text or '').strip()
    if not parsed:
        raise ValueError('artifact %s 没有解析文本，无法加入资料区' % artifact_id)
    if len(parsed) > MAX_ITEM_CHARS:
        parsed = parsed[:MAX_ITEM_CHARS]
    it = {
        'id': iid, 'name': filename, 'kind': classify(filename), 'ext': ext,
        'chars': len(parsed), 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'enabled': True, 'chunks': chunk_text(parsed),
        'path': 'artifact://' + artifact_id, 'artifact_id': artifact_id,
        'mime': mime or '', 'sha': hashlib.sha1(parsed.encode()).hexdigest()[:12],
    }
    it['sid'] = norm_sid(sid)
    out = _insert(sid, d, it)
    _archive(it, parsed)
    if _should_archive(sid):
        _to_worklib(it['name'], parsed, sid, ext=ext, origin='artifact')
    return out'''


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=os.environ.get("KB_LEGACY_ROOT", str(ROOT.parent / "rag-stack")))
    ap.add_argument("--target", default=str(ROOT / "src" / "kb_core"))
    ap.add_argument("--check", action="store_true", help="只检查目标是否存在，不写文件")
    args = ap.parse_args()
    source = Path(args.source).resolve()
    target = Path(args.target).resolve()
    if not (source / "qa_engine.py").exists():
        raise SystemExit(f"旧仓库不存在或不完整：{source}")
    if args.check:
        print(f"旧仓库：{source}")
        print(f"目标：{target}")
        return 0

    written = []
    for src_rel, dst_rel in _pairs(source):
        src = source / src_rel
        if not src.is_file():
            raise SystemExit(f"缺少抽取源文件：{src}")
        dst = target / dst_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        text = src.read_text(encoding="utf-8")
        text = HEADER.format(src=src_rel) + codemod(text, src_rel)
        dst.write_text(text, encoding="utf-8")
        written.append(dst_rel)

    for rel in ("knowledge", "workflows", "writing", "tools"):
        init = target / rel / "__init__.py"
        if not init.exists():
            init.write_text("", encoding="utf-8")
    ruff = ROOT / ".venv" / "bin" / "ruff"
    if ruff.exists():
        subprocess.run([str(ruff), "check", "--fix", str(target)],
                       check=False, stdout=subprocess.DEVNULL)
    print(f"已抽取 {len(written)} 个文件 → {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
