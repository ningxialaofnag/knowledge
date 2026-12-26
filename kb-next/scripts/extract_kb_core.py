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
        ("fileops.py", "knowledge/fileops.py"),
        ("unlisted.py", "knowledge/unlisted.py"),
        ("ingest_progress.py", "knowledge/ingest_progress.py"),
    ]
    for name in (
        "doc_check", "doc_image", "doc_read", "doc_render", "doc_revise",
        "doc_rules", "doc_skill", "doc_template", "doc_write", "kb_ingest",
        "kb_search", "long_doc", "pdf_write", "ppt_write", "profile",
        "std_check", "xlsx_write", "diagram", "docx_kit", "naming",
        "output_dir", "ocr_eta", "pdf_textfix", "compact_db",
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
    (re.compile(r"^import docindex\b"), "from kb_core.knowledge import docindex"),
    (re.compile(r"^import docroots\b"), "from kb_core.knowledge import docroots"),
    (re.compile(r"^import unlisted\b"), "from kb_core.knowledge import unlisted"),
    (re.compile(r"^import fileops\b"), "from kb_core.knowledge import fileops"),
    (re.compile(r"^import wiki_compiler(?: as (\w+))?\b"),
     lambda m: "from kb_core.knowledge import wiki_compiler as "
               + (m.group(1) or "wiki_compiler")),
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
    "LOG_DIR": "KB_LOG_DIR",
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


def _replace_once(text: str, old: str, new: str, src: str, label: str) -> str:
    """按精确片段替换；旧仓库源码变化时立刻失败，避免抽取结果悄悄漂移。"""
    count = text.count(old)
    if count != 1:
        raise SystemExit(
            f"抽取后处理失配：{src} · {label}（命中 {count} 处）；"
            f"旧仓库源码已变化，请更新 scripts/extract_kb_core.py"
        )
    return text.replace(old, new, 1)


def postprocess_step5(text: str, src: str) -> str:
    """第 5 步收口（t4）：模型端口失败、doc_render 产物路径、网络失败口径。

    kb_core 由本脚本生成，不手改；以上行为差异都在抽取后处理里落地。
    """
    if src == "tools/doc_revise.py":
        text = _replace_once(
            text,
            "    for bi, batch in enumerate(batches, 1):\n"
            "        try:\n"
            "            got = _ask_batch(ins, batch, title)\n"
            "        except Exception:\n"
            "            got = []\n"
            "        for c in got:\n",
            "    for bi, batch in enumerate(batches, 1):\n"
            "        try:\n"
            "            got = _ask_batch(ins, batch, title)\n"
            "        except Exception as e:  # noqa: BLE001 模型端口未配置或调用失败必须如实报错\n"
            "            raise ToolError(\n"
            "                f'模型调用失败，改稿没有完成：{type(e).__name__}: {e}') from e\n"
            "        for c in got:\n",
            src,
            "模型失败不得吞成无改动",
        )
    elif src == "agent/workflows/long_doc.py":
        text = _replace_once(
            text,
            "def generate(topic: str, *, template_id: str | None = None,\n",
            "def _spec_has_content(spec: dict) -> bool:\n"
            "    \"\"\"确认单至少要有实质内容，模型返回全空字段时视为不可用。\"\"\"\n"
            "    if not spec:\n"
            "        return False\n"
            "    text_keys = ('doctype', 'template', 'subject', 'title', 'audience', 'purpose')\n"
            "    return any(str(spec.get(k) or '').strip() for k in text_keys) or any(\n"
            "        spec.get(k) for k in ('constraints', 'assumptions', 'clarify'))\n"
            "\n"
            "\n"
            "def generate(topic: str, *, template_id: str | None = None,\n",
            src,
            "need_only 判定规格是否为空",
        )
        text = _replace_once(
            text,
            "        try:\n"
            "            raw = _llm(system, user, max_tokens=cap, temperature=temperature)\n"
            "        except Exception as e:  # noqa: BLE001\n"
            "            _log(f'ERROR llm_json cap={cap} {type(e).__name__}: {e}')\n"
            "            raw = ''\n",
            "        try:\n"
            "            raw = _llm(system, user, max_tokens=cap, temperature=temperature)\n"
            "        except model_port.ModelPortNotConfigured:\n"
            "            raise\n"
            "        except Exception as e:  # noqa: BLE001\n"
            "            _log(f'ERROR llm_json cap={cap} {type(e).__name__}: {e}')\n"
            "            raw = ''\n",
            src,
            "_llm_json 不得吞 ModelPortNotConfigured",
        )
        text = _replace_once(
            text,
            "            try:\n"
            "                spec = NS.parse_need(topic, template_hint=(template_id or ''))\n"
            "            except Exception as e:  # noqa: BLE001\n"
            "                _log(f'ERROR parse_need {type(e).__name__}: {e}')\n"
            "                spec = {}\n"
            "    if need_only:\n"
            "        return {'ok': True, 'spec': spec, 'report': NS.render_card(spec),\n"
            "                'note': '确认无误就再次调用并传 need_spec（可改），'\n"
            "                        '或直接说「开始写」；不对的地方改完再传回来。'}\n",
            "            try:\n"
            "                spec = NS.parse_need(topic, template_hint=(template_id or ''))\n"
            "            except model_port.ModelPortNotConfigured as e:\n"
            "                _log(f'ERROR parse_need {type(e).__name__}: {e}')\n"
            "                raise ToolError(\n"
            "                    f'模型端口尚未配置，无法解析需求并生成确认单：{e}') from e\n"
            "            except Exception as e:  # noqa: BLE001\n"
            "                _log(f'ERROR parse_need {type(e).__name__}: {e}')\n"
            "                spec = {}\n"
            "    if need_only:\n"
            "        if not spec or not _spec_has_content(spec):\n"
            "            raise ToolError('没能解析出需求规格（模型不可用或未返回有效结果），'\n"
            "                            '无法生成确认单；请稍后重试，或直接传 need_spec。')\n"
            "        return {'ok': True, 'spec': spec, 'report': NS.render_card(spec),\n"
            "                'note': '确认无误就再次调用并传 need_spec（可改），'\n"
            "                        '或直接说「开始写」；不对的地方改完再传回来。'}\n",
            src,
            "parse_need 无模型端口必须报错；need_only 不返回空确认单",
        )
    elif src == "tools/doc_render.py":
        text = _replace_once(
            text,
            "    if not facts:\n"
            "        return '排版预检没跑起来：' + '；'.join(p['text'] for p in res.get('problems') or [])\n",
            "    if not facts:\n"
            "        texts = [p['text'] for p in res.get('problems') or []]\n"
            "        if len(texts) == 1 and texts[0].startswith('排版预检没跑起来'):\n"
            "            return texts[0]\n"
            "        return '排版预检没跑起来：' + '；'.join(texts)\n",
            src,
            "预检失败文案不重复前缀",
        )
        text = _replace_once(
            text,
            "    lines = [f\"渲染成 PDF：{facts.get('pages')} 页，\"\n"
            "             f\"{facts.get('chars')} 字\"\n"
            "             + (f\"，渲染引擎 {res.get('backend')}\" if res.get('backend') else '')]\n",
            "    lines = [f\"渲染成 PDF：{facts.get('pages')} 页，\"\n"
            "             f\"{facts.get('chars')} 字\"\n"
            "             + (f\"，渲染引擎 {res.get('backend')}\" if res.get('backend') else '')]\n"
            "    if res.get('pdf'):\n"
            "        lines.append(f\"PDF 文件：{res['pdf']}\")\n",
            src,
            "成功报告带 PDF 路径",
        )
        text = _replace_once(
            text,
            "    def doc_render(path: str, out_dir: str = '') -> str:\n"
            "        from kb_core.tools.doc_read import safe_path\n"
            "        p = safe_path(path)\n"
            "        res = render_and_inspect(p, out_dir=out_dir or os.path.dirname(p))\n"
            "        return format_report(res)\n",
            "    def doc_render(path: str, out_dir: str = '') -> str:\n"
            "        from kb_core.tools.doc_read import safe_path\n"
            "        from kb_core.tools.registry import ToolError\n"
            "        p = safe_path(path)\n"
            "        res = render_and_inspect(p, out_dir=out_dir or os.path.dirname(p))\n"
            "        if not res.get('ok') and not res.get('skipped'):\n"
            "            raise ToolError(format_report(res))\n"
            "        return format_report(res)\n",
            src,
            "渲染失败抛 ToolError",
        )
    elif src == "tools/std_check.py":
        text = _replace_once(
            text,
            "    except Exception as e:  # noqa: BLE001\n"
            "        res['note'] = f'查询失败（{type(e).__name__}），不当作引用错误'\n"
            "        return res\n",
            "    except Exception as e:  # noqa: BLE001\n"
            "        res['note'] = f'查询失败（{type(e).__name__}），不当作引用错误'\n"
            "        res['net_error'] = type(e).__name__\n"
            "        return res\n",
            src,
            "标记网络失败（与平台不收录/查无区分）",
        )
        text = _replace_once(
            text,
            "    checked = [lookup(it['code'], it.get('year'), timeout=timeout)\n"
            "               for it in uniq[:max(0, limit)]]\n"
            "    bad = [c for c in checked if c['state'] in ('废止', '被代替', '查无')]\n"
            "    return {'total': len(uniq), 'checked': len(checked), 'items': checked,\n"
            "            'ok': not bad, 'problems': bad,\n"
            "            'offline': bool(checked) and all(c['source'] == '' for c in checked)}\n",
            "    checked = [lookup(it['code'], it.get('year'), timeout=timeout)\n"
            "               for it in uniq[:max(0, limit)]]\n"
            "    bad = [c for c in checked if c['state'] in ('废止', '被代替', '查无')]\n"
            "    net_failed = [c for c in checked if c.get('net_error')]\n"
            "    return {'total': len(uniq), 'checked': len(checked), 'items': checked,\n"
            "            'ok': not bad, 'problems': bad,\n"
            "            'offline': bool(checked) and len(net_failed) == len(checked),\n"
            "            'network_failed': len(net_failed),\n"
            "            'unverified': bool(checked) and all(c['source'] == '' for c in checked)}\n",
            src,
            "offline/network_failed/unverified 分离",
        )
        text = _replace_once(
            text,
            "def note(res: dict) -> str:\n"
            "    \"\"\"一行中文结论，给交付报告用。\"\"\"\n"
            "    if not res or not res.get('items'):\n"
            "        return ''\n"
            "    if res.get('offline'):\n"
            "        return f'标准核验：联网不通，{res[\"total\"]} 个标准号未核实'\n"
            "    bad = res.get('problems') or []\n"
            "    parts = []\n"
            "    for b in bad[:4]:\n"
            "        parts.append(f'{b.get(\"label\") or b[\"code\"]} {b[\"state\"]}'\n"
            "                     + (f'→{b[\"current\"]}' if b.get('current') else ''))\n"
            "    if not bad:\n"
            "        return f'标准核验：{res[\"checked\"]}/{res[\"total\"]} 个标准号均为现行'\n"
            "    return (f'标准核验：{len(bad)} 个有问题（' + '；'.join(parts)\n"
            "            + f'），共核 {res[\"checked\"]} 个')\n",
            "def note(res: dict) -> str:\n"
            "    \"\"\"一行中文结论，给交付报告用。\"\"\"\n"
            "    if not res or not res.get('items'):\n"
            "        return ''\n"
            "    if res.get('offline'):\n"
            "        return f'标准核验：联网不通，{res[\"total\"]} 个标准号未核实'\n"
            "    nf = res.get('network_failed') or 0\n"
            "    bad = res.get('problems') or []\n"
            "    parts = []\n"
            "    for b in bad[:4]:\n"
            "        parts.append(f'{b.get(\"label\") or b[\"code\"]} {b[\"state\"]}'\n"
            "                     + (f'→{b[\"current\"]}' if b.get('current') else ''))\n"
            "    if not bad:\n"
            "        if not any(it.get('source') for it in res.get('items') or []):\n"
            "            return f'标准核验：{res[\"checked\"]} 个标准号平台不收录，未核实（不是网络故障）'\n"
            "        tail = f'（另有 {nf} 个因网络失败未核实）' if nf else ''\n"
            "        return f'标准核验：{res[\"checked\"] - nf}/{res[\"total\"]} 个标准号均为现行{tail}'\n"
            "    tail = f'（另有 {nf} 个因网络失败未核实）' if nf else ''\n"
            "    return (f'标准核验：{len(bad)} 个有问题（' + '；'.join(parts)\n"
            "            + f'），共核 {res[\"checked\"] - nf} 个{tail}')\n",
            src,
            "note 区分未核实与断网",
        )
        text = _replace_once(
            text,
            "        codes = [c.strip() for c in re.split(r'[,，、;；\\n]+', code) if c.strip()] if code else None\n"
            "        res = verify(text=text, codes=codes, limit=limit)\n"
            "        # verify() 的 ok=「没有问题」，但注册表把 ok=False 当成工具执行失败。\n"
            "        # 这里改名，避免「查出废止」被模型理解成「工具挂了」。\n"
            "        res['all_current'] = res.pop('ok', True)\n",
            "        codes = [c.strip() for c in re.split(r'[,，、;；\\n]+', code) if c.strip()] if code else None\n"
            "        res = verify(text=text, codes=codes, limit=limit)\n"
            "        if res.get('network_failed'):\n"
            "            from kb_core.tools.registry import ToolError\n"
            "            raise ToolError('联网核验失败：' + (note(res) or '网络不可用'))\n"
            "        # verify() 的 ok=「没有问题」，但注册表把 ok=False 当成工具执行失败。\n"
            "        # 这里改名，避免「查出废止」被模型理解成「工具挂了」。\n"
            "        res['all_current'] = res.pop('ok', True) and not res.get('unverified')\n",
            src,
            "std_check 断网抛 ToolError；未核实不算全现行",
        )
        text = _replace_once(
            text,
            "    def web_search(query: str, top_k: int = 5) -> dict:\n"
            "        return search(query, top_k=top_k)\n",
            "    def web_search(query: str, top_k: int = 5) -> dict:\n"
            "        res = search(query, top_k=top_k)\n"
            "        if res.get('error'):\n"
            "            from kb_core.tools.registry import ToolError\n"
            "            raise ToolError('联网检索失败，未能查到资料：' + str(res['error']))\n"
            "        return res\n",
            src,
            "web_search 断网抛 ToolError",
        )
    elif src == "tools/doc_check.py":
        text = _replace_once(
            text,
            "    res['verified'] = not res.get('offline')\n",
            "    res['verified'] = (not res.get('offline') and not res.get('network_failed')\n"
            "                       and not res.get('unverified'))\n",
            src,
            "同口径更新 doc_check 的 verified",
        )
    return text


def postprocess_step9_skills(text: str, src: str) -> str:
    """第 9 步：Skill 运行期快照、新 frontmatter 与用户 Skill 目录。

    这些行为属于新产品的 Skill 仓库语义，旧 `agent/skills.py` 没有；留在抽取
    后处理里，避免重跑本脚本时把第 9 步改动抹掉。
    """
    if src != "agent/skills.py":
        return text

    text = _replace_once(
        text,
        "import tempfile\nimport time\nimport zipfile\n",
        "import tempfile\nimport threading\nimport time\nimport zipfile\nfrom contextlib import contextmanager\n",
        src,
        "第 9 步运行时快照所需导入",
    )
    text = _replace_once(
        text,
        "_STATE_LOCK = None\n",
        "_STATE_LOCK = None\n"
        "_RUNTIME_CATALOG = threading.local()\n"
        "\n"
        "\n"
        "def _runtime_catalog() -> dict | None:\n"
        '    """Return the product runtime snapshot installed by the host tool loader."""\n'
        "    catalog = getattr(_RUNTIME_CATALOG, 'catalog', None)\n"
        "    return catalog if isinstance(catalog, dict) else None\n"
        "\n"
        "\n"
        "@contextmanager\n"
        "def using_catalog(catalog: dict | None):\n"
        '    """Temporarily read skills from a frozen product SkillRepository snapshot.\n'
        "\n"
        "    The product runs Skill tools on a worker thread, where the caller installs\n"
        "    the snapshot captured at run start.  Tests and legacy callers keep the\n"
        "    filesystem source when no snapshot is active.\n"
        '    """\n'
        "    previous = getattr(_RUNTIME_CATALOG, 'catalog', None)\n"
        "    _RUNTIME_CATALOG.catalog = catalog\n"
        "    try:\n"
        "        yield\n"
        "    finally:\n"
        "        _RUNTIME_CATALOG.catalog = previous\n",
        src,
        "运行时 Skill 快照上下文",
    )
    text = _replace_once(
        text,
        "    for d in (config.KB_BUILTIN_SKILLS_DIR,\n"
        "              os.path.join(config.KB_AGENT_HOME, 'skills')):\n",
        "    for d in (config.KB_BUILTIN_SKILLS_DIR,\n"
        "              config.KB_USER_SKILLS_DIR,\n"
        "              os.path.join(config.KB_AGENT_HOME, 'skills')):\n",
        src,
        "用户 Skill 源目录",
    )
    text = _replace_once(
        text,
        "    return [x.strip() for x in re.split(r'[,，、;；]', v or '') if x.strip()]\n"
        "\n"
        "\n"
        "def _parse_meta(text: str) -> dict:\n",
        "    return [x.strip() for x in re.split(r'[,，、;；]', v or '') if x.strip()]\n"
        "\n"
        "\n"
        "def _default_enabled(value) -> bool:\n"
        "    if isinstance(value, bool):\n"
        "        return value\n"
        "    return str(value or '').strip().lower() not in ('false', '0', 'no', 'off')\n"
        "\n"
        "\n"
        "def _parse_meta(text: str) -> dict:\n",
        src,
        "enabled 布尔兜底",
    )
    text = _replace_once(
        text,
        "    if not m:\n        return {}\n    meta: dict = {}\n",
        "    if not m:\n        return {}\n"
        "    try:\n"
        "        import yaml\n"
        "\n"
        "        loaded = yaml.safe_load(m.group(1))\n"
        "        if isinstance(loaded, dict):\n"
        "            meta = dict(loaded)\n"
        "            for key in ('triggers', 'tools'):\n"
        "                if key in meta:\n"
        "                    value = meta[key]\n"
        "                    if isinstance(value, str):\n"
        "                        meta[key] = _split_list(value)\n"
        "                    elif isinstance(value, list):\n"
        "                        meta[key] = [str(x).strip() for x in value if str(x).strip()]\n"
        "            return meta\n"
        "    except Exception:  # noqa: BLE001 - malformed YAML falls back to the flat reader\n"
        "        pass\n"
        "    meta = {}\n",
        src,
        "frontmatter 优先按 YAML 解析",
    )
    text = _replace_once(
        text,
        "    name = (meta.get('name') or sid).strip()\n"
        "    return {\n"
        "        'id': sid,\n"
        "        'name': name,\n",
        "    name = (meta.get('display_name') or meta.get('name') or sid).strip()\n"
        "    return {\n"
        "        'id': sid,\n"
        "        'name': name,\n",
        src,
        "单文件 Skill display_name",
    )
    text = _replace_once(
        text,
        "        'id': sid,\n"
        "        'name': (meta.get('name') or sid).strip(),\n"
        "        'kind': (meta.get('kind') or 'writing').strip(),\n",
        "        'id': sid,\n"
        "        'name': (meta.get('display_name') or meta.get('name') or sid).strip(),\n"
        "        'kind': (meta.get('kind') or 'writing').strip(),\n",
        src,
        "Skill 包 display_name",
    )
    text = _replace_once(
        text,
        "        'package': False,\n"
        "        'dir': '',\n"
        "        'files': [],\n"
        "        'default_enabled': meta.get('enabled', '').lower() not in ('false', '0', 'no'),\n",
        "        'package': False,\n"
        "        'dir': '',\n"
        "        'files': [],\n"
        "        'default_enabled': _default_enabled(meta.get('enabled')),\n"
        "        'legacy_id': str(meta.get('legacy_id') or '').strip(),\n"
        "        'aliases': [str(meta.get('legacy_id')).strip()] if meta.get('legacy_id') else [],\n",
        src,
        "单文件 enabled/legacy_id/aliases 记录",
    )
    text = _replace_once(
        text,
        "        'package': True,\n"
        "        'dir': path,\n"
        "        'files': files,\n"
        "        'default_enabled': meta.get('enabled', '').lower() not in ('false', '0', 'no'),\n",
        "        'package': True,\n"
        "        'dir': path,\n"
        "        'files': files,\n"
        "        'default_enabled': _default_enabled(meta.get('enabled')),\n"
        "        'legacy_id': str(meta.get('legacy_id') or '').strip(),\n"
        "        'aliases': [str(meta.get('legacy_id')).strip()] if meta.get('legacy_id') else [],\n",
        src,
        "包 enabled/legacy_id/aliases 记录",
    )
    text = _replace_once(
        text,
        "    if os.path.basename((rel or '').replace('\\\\', '/')).lower() in SKILL_FILE_NAMES:\n"
        "        return ''            # 入口文件用 skill_load 读，资源入口只给附件\n"
        "    p = _safe_rel(s['dir'], rel)\n",
        "    if os.path.basename((rel or '').replace('\\\\', '/')).lower() in SKILL_FILE_NAMES:\n"
        "        return ''            # 入口文件用 skill_load 读，资源入口只给附件\n"
        "    normalized = (rel or '').replace('\\\\', '/').lstrip('/')\n"
        "    runtime = _runtime_catalog()\n"
        "    if runtime is not None:\n"
        "        if os.path.splitext(normalized)[1].lower() not in ('.md', '.markdown', '.txt', '.csv'):\n"
        "            return ''\n"
        "        content = (s.get('contents') or {}).get(normalized)\n"
        "        return str(content or '')[:limit]\n"
        "    p = _safe_rel(s['dir'], rel)\n",
        src,
        "运行时章节读取",
    )
    text = _replace_once(
        text,
        "def all_skills(*, include_disabled: bool = False) -> dict[str, dict]:\n"
        '    """id -> 记录。同名 id 用户目录覆盖内置。"""\n'
        "    state = _load_state()\n",
        "def all_skills(*, include_disabled: bool = False) -> dict[str, dict]:\n"
        '    """id -> 记录。同名 id 用户目录覆盖内置。"""\n'
        "    catalog = _runtime_catalog()\n"
        "    if catalog is not None:\n"
        "        out = {str(k): dict(v) for k, v in catalog.items()}\n"
        "        if not include_disabled:\n"
        "            out = {k: v for k, v in out.items() if v.get('enabled', True)}\n"
        "        return out\n"
        "    state = _load_state()\n",
        src,
        "运行时 Skill 目录读取",
    )
    text = _replace_once(
        text,
        "    for k, v in alls.items():\n"
        "        if k.lower() == low or v['name'] == sid:\n"
        "            return v\n"
        "    for k, v in alls.items():\n",
        "    for k, v in alls.items():\n"
        "        if k.lower() == low or v['name'] == sid:\n"
        "            return v\n"
        "    for k, v in alls.items():\n"
        "        aliases = [str(x).strip() for x in (v.get('aliases') or []) if str(x).strip()]\n"
        "        legacy = str(v.get('legacy_id') or '').strip()\n"
        "        if sid == legacy or sid in aliases:\n"
        "            return v\n"
        "        if any(alias.lower() == low for alias in aliases):\n"
        "            return v\n"
        "    for k, v in alls.items():\n",
        src,
        "旧 id 别名查询",
    )
    return text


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

    # 4b) 写作运行记录允许产品层重定向到产品数据根，避免写旧知识数据根。
    if src == "writing_v2/pack.py":
        text = text.replace(
            "         audit_result: dict, revise_res: dict, out_dir: str | None = None) -> dict:",
            "         audit_result: dict, revise_res: dict, out_dir: str | None = None,\n"
            "         run_root: str | None = None) -> dict:",
        )
        text = text.replace(
            "    os.makedirs(RUN_ROOT, exist_ok=True)",
            "    run_root = run_root or RUN_ROOT\n    os.makedirs(run_root, exist_ok=True)",
        )
        text = text.replace(
            "    run_json = os.path.join(RUN_ROOT, '%s.json' % run_id)",
            "    run_json = os.path.join(run_root, '%s.json' % run_id)",
        )
        text = text.replace(
            "    for r in draft_res.get('gate_failed') or []:\n"
            "        n += 1\n"
            "        lines.append('%d. **起草门禁未过**：%s  \\n   - 处理：已照常出稿，请在定稿里补足该项'\n"
            "                     % (n, str(r)[:160]))",
            "    for r in draft_res.get('gate_failed') or []:\n"
            "        n += 1\n"
            "        lines.append('%d. **起草门禁未过**：%s  \\n   - 处理：已照常出稿，请在定稿里补足该项'\n"
            "                     % (n, str(r)[:160]))\n"
            "    for w in draft_res.get('gate_warns') or []:\n"
            "        n += 1\n"
            "        lines.append('%d. **起草门禁警告**：%s  \\n   - 处理：已照常出稿，请在定稿里核对'\n"
            "                     % (n, str(w)[:160]))",
        )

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
        # 旧仓库 rag_utils 后来改成直接读 config.LOG_DIR；抽取后 BASE 仍必须
        # 指向 kb_core 的 KB_ROOT（而不是 kb-next/src/kb_core 源码目录）。
        text = text.replace(
            "BASE = os.path.dirname(os.path.abspath(__file__))\n"
            "LOG_DIR = config.KB_LOG_DIR",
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

    # 8) 第 5 步收口（t4）：模型端口失败、渲染产物路径、网络失败口径。
    text = postprocess_step5(text, src)
    text = postprocess_step9_skills(text, src)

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
    ap.add_argument(
        "--only",
        default="",
        help="只重抽指定文件（逗号分隔的目标相对路径或源文件名），用于旧仓库删掉部分源码之后",
    )
    args = ap.parse_args()
    source = Path(args.source).resolve()
    target = Path(args.target).resolve()
    pairs = _pairs(source)
    if args.only:
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}
        pairs = [(src_rel, dst_rel) for src_rel, dst_rel in pairs
                 if src_rel in wanted or dst_rel in wanted]
        if not pairs:
            raise SystemExit(f"--only 没有命中任何抽取项：{args.only}")
        missing = [src_rel for src_rel, _ in pairs if not (source / src_rel).is_file()]
        if missing:
            raise SystemExit(f"缺少抽取源文件：{missing}")
    elif not (source / "qa_engine.py").exists():
        raise SystemExit(f"旧仓库不存在或不完整：{source}")
    if args.check:
        print(f"旧仓库：{source}")
        print(f"目标：{target}")
        return 0

    written = []
    for src_rel, dst_rel in pairs:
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
