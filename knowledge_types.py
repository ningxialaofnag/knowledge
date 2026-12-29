"""知识中枢“认识的文件类型”唯一清单（S-621）。

只管理、只复制这些：
- Word：.docx .doc .wps
- PDF：.pdf
- 演示：.pptx
- 表格：.xlsx
- 文本：.md .markdown .txt .csv .html .htm

不认识、不复制：压缩包（zip/rar/7z）、程序/脚本、INI/CONF/LOG、数据库、音视频、
图片等。系统运行必需的数据（索引、config、对话 JSON、采集状态/台账）不在此列，
它们按“系统数据”整类迁移，不算知识文件整理范围。
"""
from __future__ import annotations

KNOWLEDGE_EXTS = (
    '.docx', '.doc', '.wps', '.pdf',
    '.pptx', '.ppt', '.xlsx', '.xls',
    '.md', '.markdown', '.txt', '.csv', '.html', '.htm',
)

# 直接复制时跳过的垃圾/临时文件（不是知识资料）
JUNK_NAMES = {'.DS_Store', 'Thumbs.db', 'desktop.ini', '.localized'}
JUNK_PREFIXES = ('~$', '.~lock.', '.kb-organizing-', '.kb-migrating-')
JUNK_SUFFIXES = ('.tmp', '.part', '.crdownload')


def is_knowledge_file(name: str) -> bool:
    """按现存文件名（不是目录）判断是否属于知识中枢管理的资料。"""
    base = str(name or '').replace('\\', '/').rsplit('/', 1)[-1]
    lower = base.lower()
    if not base or base in JUNK_NAMES or lower.startswith(JUNK_PREFIXES):
        return False
    if lower.endswith(JUNK_SUFFIXES):
        return False
    return lower.endswith(KNOWLEDGE_EXTS)
