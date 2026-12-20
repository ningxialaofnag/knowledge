# 由 scripts/extract_kb_core.py 从 rag-stack/tools/naming.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""naming.py — 交付文件名净化（Q-57）。

为什么单独抽一个模块：docx / xlsx / pptx / pdf 四个写文件工具各有一份 `_safe()`，
都只做了「去非法字符 + 去扩展名」。2026-12-06 实测：没配单位信息时，模型把发文
机关写成「××公司」，标题于是成了《××公司关于开展冬季设备安全检查的通知》，
用户收到文件叫：

    ××公司关于开展冬季设备安全检查的通知_改稿_20261206_114712.docx

文件在手机上一列出来就是「××公司…」，谁都看得出是模板。占位记号是给正文用的，
不该进文件名。
"""
from __future__ import annotations

import re

_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')

# 开头的占位记号：××公司、×××电力有限公司、XX集团、某某公司、＿＿单位、纯 ××××
_PH_PREFIX = re.compile(
    r'^\s*(?:'
    r'[×xX＿_]{2,}[^ 　]{0,12}?(?:公司|集团|单位|部门|局|厂|院|所|中心|部)'
    r'|某某?(?:公司|集团|单位|部门)'
    r'|[×xX＿_]{2,}'
    r')\s*')


def strip_placeholder(name: str) -> str:
    """去掉文件名开头的「××公司」「某某集团」这类占位前缀。

    只动开头、只动明确的占位写法：正文里出现的 `600×800`、`第×条` 不受影响
    （它们在中间，且不在开头）。循环剥是因为可能粘两层（「××公司××部门…」）。
    """
    n = (name or '').strip()
    prev = None
    while n and n != prev:
        prev = n
        n = _PH_PREFIX.sub('', n).lstrip(' _-、，。')
    return n


def safe_name(name: str, default: str = '未命名文档', exts=()) -> str:
    """非法字符 → `_`；去掉扩展名；剥占位前缀；压空白；限长。"""
    n = _BAD.sub('_', (name or '').strip()).strip('. ')
    low = n.lower()
    for e in exts:
        if low.endswith(e):
            n = n[:-len(e)].rstrip('. ')
            break
    n = strip_placeholder(n)
    n = re.sub(r'\s+', ' ', n).strip()
    return (n or default)[:80]
