from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# A-38：旧 LocalAgent 源码副本已移除（只留两个 manifest 文件），
# 不再把 localagent/ 注入 sys.path，避免测试误导入旧 pkg/rag.py。
_SRC = str(ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

# 任何 pytest 进程都不得读写生产知识数据。kb_core 在 import 时计算路径，
# 所以必须在测试模块导入前就把临时根固定下来。
#
# A-24：无论外部是否预设了 KB_TEST_ROOT，都要覆盖全部数据根；否则外部只给
# KB_TEST_ROOT 时，KB_ROOT/KB_DATA_DIR 等仍可能落到仓库或生产。
_root = Path(
    os.environ.get("KB_TEST_ROOT") or tempfile.mkdtemp(prefix="kb-next-test-")
).expanduser().resolve()
_root_s = str(_root)
_roots = {
    "KB_ROOT": _root,
    "KB_DATA_DIR": _root / "data",
    "KB_SOURCES_DIR": _root / "sources",
    "KB_WORKDOCS_DIR": _root / "sources" / "workdocs",
    "KB_INBOX_DIR": _root / "inbox",
    "KB_LOG_DIR": _root / "logs",
    "KB_CONV_DIR": _root / "data" / "conversations",
    "KB_KPAGE_DIR": _root / "data" / "knowledge_pages",
    "KB_DB_DIR": _root / "data" / "lancedb",
    "KB_VAULT_DIR": _root / "data" / "wiki",
    "KB_AGENT_HOME": _root / "data" / "agent",
    "KB_MATERIALS_DIR": _root / "data" / "agent_materials",
    "KB_OUTPUT_DIR": _root / "outputs",
    "KB_OUTPUT_DIR_FILE": _root / "data" / "config" / "output_dir.txt",
    # B-28：LangBot 数据根同样必须在测试根内，不能被外部生产值带入。
    "LANGBOT_DATA_ROOT": _root / "langbot-data",
}
os.environ["KB_TEST_ROOT"] = _root_s
for _name, _path in _roots.items():
    os.environ[_name] = str(_path)
    if _name == "KB_OUTPUT_DIR_FILE":
        _path.parent.mkdir(parents=True, exist_ok=True)
    else:
        _path.mkdir(parents=True, exist_ok=True)

# 这两个不是数据根，但旧值会让工具允许读取生产附件；测试中固定为空。
for _name in ("RAG_DATA_DIR", "RAG_SOURCES_DIR", "RAG_WORKDOCS_DIR",
              "RAG_INBOX_DIR", "RAG_LOG_DIR", "RAG_CONV_DIR", "RAG_KPAGE_DIR",
              "RAG_DB_DIR", "RAG_VAULT_DIR", "RAG_AGENT_HOME",
              "RAG_OUTPUT_DIR", "RAG_EXPORT_DIR", "RAG_OUTPUT_DIR_FILE",
              "RAG_AGENT_IM_INBOX", "RAG_AGENT_ATTACH_DIR"):
    os.environ.pop(_name, None)
os.environ["KB_AGENT_IM_INBOX"] = ""
os.environ["KB_AGENT_ATTACH_DIR"] = ""
