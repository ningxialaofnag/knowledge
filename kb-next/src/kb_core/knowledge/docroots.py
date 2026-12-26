# 由 scripts/extract_kb_core.py 从 rag-stack/docroots.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""docroots.py — 「原文件目录」可以不止一个：路径解析的唯一入口。

为什么要有这一层（用户 2026-12-13 原话）：
    「这个目录是源文件，不影响我们知识库的库文件，那我们就可以指定多个目录。」

约定（跟用户说清楚的三件事，代码里就按这三条来）：
1. **第一行是主目录**：上传进来的文档、网页上新建/改名/删除的文件，都只发生在它里面。
   其余的目录是**只读来源**：只读取、只提取，永不改名、不删除、不搬走。
2. **单个目录时 rel 与改造前完全一致**（就是 os.path.relpath(p, 主目录)），
   所以 NAS 上已有的库、已有的 20 万段索引不用迁移，也不用重算。
3. **多个目录时，附加来源的 rel 前面加一段「标签/」**：标签取目录名，
   与主目录里已有的文件夹重名时自动加 -2、-3。这样 rel 既唯一又可逆，
   库里存的还是相对路径，不依赖这台机器的绝对路径。

清单文件（安装器写、壳和本模块读，同一份）：
    一行一个目录，# 开头是注释。第一行 = 主目录。
    路径来自 RAG_WORKDOCS_LIST；没设时退到 data/ 的上一级里的 知识库位置.txt
    （macOS 安装包就是这个布局），都没有就只认 config.KB_WORKDOCS_DIR。
"""
from __future__ import annotations

import os

from kb_core import config

LIST_NAME = '知识库位置.txt'

# 清单文件很小，但 rel_of/abs_of 会被每个文件调用一次，所以按「文件 mtime+大小」缓存
_cache = {'key': None, 'roots': None}


# ---------------------------------------------------------------- 基础
def list_file() -> str:
    """目录清单的路径（可能不存在：那就是单目录模式）。"""
    v = (os.environ.get('RAG_WORKDOCS_LIST') or '').strip()
    if v:
        return os.path.abspath(os.path.expanduser(v))
    guess = os.path.join(os.path.dirname(os.path.abspath(config.KB_DATA_ROOT)), LIST_NAME)
    return guess if os.path.isfile(guess) else ''


def _abs(p: str) -> str:
    """统一成绝对、无符号链接的真实路径（macOS 上 /tmp -> /private/tmp 就靠这一步）。"""
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(p).strip())))


def _under(p: str, base: str) -> bool:
    return p == base or p.startswith(base + os.sep)


def _read_lines(path: str) -> list[str]:
    if not path:
        return []
    try:
        with open(path, encoding='utf-8') as f:
            raw = f.read()
    except OSError:
        return []
    out = []
    for ln in raw.splitlines():
        s = ln.strip()
        if not s or s.startswith('#'):
            continue
        out.append(os.path.expanduser(s))
    return out


def _top_names(primary: str) -> set[str]:
    try:
        return {n for n in os.listdir(primary) if not n.startswith('.')}
    except OSError:
        return set()


# ---------------------------------------------------------------- 清单
def _build() -> list[dict]:
    primary = _abs(config.KB_WORKDOCS_DIR)
    picked = [primary]
    # 清单第一行是「保存的工作目录」。进程重启前 config 还是旧主目录，
    # 第一行可能已是待生效的新目录，不能把它误当成只读附加来源。
    for p in _read_lines(list_file())[1:]:
        a = _abs(p)
        if a not in picked:
            picked.append(a)

    # 去掉与别处重叠的目录：父子同时被选中时，同一份文件会被提取两遍。
    # 主目录永远保留（它是写入位置），所以主目录在某个父目录里时，跳过那个父目录。
    keep = [primary]
    for p in picked[1:]:
        if _under(p, primary) or _under(primary, p):
            continue
        if any(_under(p, k) for k in keep[1:]):
            continue
        keep = [k for i, k in enumerate(keep) if i == 0 or not _under(k, p)]
        keep.append(p)

    used = _top_names(primary)
    out = [{'path': primary, 'label': '', 'primary': True}]
    for p in keep[1:]:
        base = os.path.basename(p.rstrip(os.sep)) or '根目录'
        base = base.strip() or '根目录'
        label, i = base, 2
        while label in used:
            label = f'{base}-{i}'
            i += 1
        used.add(label)
        out.append({'path': p, 'label': label, 'primary': False})
    return out


def roots() -> list[dict]:
    """[主目录, 附加来源...]；目录不存在也照样返回（调用方用 os.path.isdir 判活）。"""
    lf = list_file()
    stamp = None
    if lf:
        try:
            st = os.stat(lf)
            stamp = (st.st_mtime_ns, st.st_size)
        except OSError:
            stamp = None
    key = (_abs(config.KB_WORKDOCS_DIR), lf, stamp)
    if _cache['key'] == key and _cache['roots'] is not None:
        return _cache['roots']
    rs = _build()
    _cache['key'] = key
    _cache['roots'] = rs
    return rs


def reset() -> None:
    """测试/改完配置后强制作废缓存。"""
    _cache['key'] = None
    _cache['roots'] = None


def primary() -> str:
    return roots()[0]['path']


def extras() -> list[dict]:
    return roots()[1:]


def is_extra(rel: str) -> bool:
    """这个 rel 是不是来自只读来源（不是主目录）。"""
    s = str(rel or '').lstrip('/')
    for r in extras():
        if s.startswith(r['label'] + '/'):
            return True
    return False


# ---------------------------------------------------------------- 解析
def rel_of(abs_path) -> str | None:
    """绝对路径 -> 库里存的相对路径。不在任何目录里时返回 None。"""
    if not abs_path:
        return None
    p = os.path.abspath(os.path.expanduser(str(abs_path)))
    pr = None
    for r in roots():
        base = r['path']
        if _under(p, base):
            rel = os.path.relpath(p, base)
        else:
            if pr is None:
                pr = os.path.realpath(p)
            if not _under(pr, base):
                continue
            rel = os.path.relpath(pr, base)
        rel = rel.replace(os.sep, '/')
        if rel == '.':
            return '' if r['primary'] else r['label']
        return rel if r['primary'] else f"{r['label']}/{rel}"
    return None


def abs_of(rel) -> str:
    """库里存的相对路径 -> 本机绝对路径。

    先按主目录解释（旧库全部是这个形态），命不中再看附加来源的标签前缀。
    找不到文件也返回一个路径，由调用方 os.path.isfile 判断——不要在这里抛异常，
    因为调用方（扫描/统计）面对的就是"文件已经被用户挪走"这种正常情况。
    """
    s = str(rel or '').strip().replace('\\', '/').lstrip('/')
    rs = roots()
    cand = os.path.join(rs[0]['path'], s) if s else rs[0]['path']
    if not s or os.path.exists(cand):
        return cand
    for r in rs[1:]:
        if s == r['label'] or s.startswith(r['label'] + '/'):
            rest = s[len(r['label']):].lstrip('/')
            return os.path.join(r['path'], rest) if rest else r['path']
    return cand


class InvalidPath(ValueError):
    """有副作用的入口（删除/重处理等）使用的非法相对路径。"""


def _check_rel(rel) -> str:
    """把用户传入的相对路径收窄成安全形态；不合法直接抛 InvalidPath。

    abs_of 要兼容旧库和"文件已被挪走"的读路径，所以它不抛异常；
    写/删入口不能沿用那种宽容：必须拒绝绝对路径、反斜杠、盘符、空段和 . / ..
    （尤其不能用 "." 解析到主目录后整个删除）。
    """
    s = str(rel or '').strip()
    if not s:
        raise InvalidPath('路径为空')
    if '\x00' in s:
        raise InvalidPath('路径含 NUL')
    if '\\' in s:
        raise InvalidPath('路径含反斜杠')
    if s.startswith('/') or os.path.isabs(s):
        raise InvalidPath('不允许绝对路径')
    if len(s) >= 2 and s[1] == ':' and s[0].isalpha():
        raise InvalidPath('不允许盘符路径')
    if any(p in ('', '.', '..') for p in s.split('/')):
        raise InvalidPath('路径含空段/./..')
    return s


def safe_abs(rel) -> str:
    """安全解析用户传入的相对路径；解析结果必须落在主目录或对应附加来源内。

    与 abs_of 的区别：abs_of 查不到文件也返回候选路径（供扫描/统计），
    safe_abs 只给会写/删文件的入口用；不合法或 realpath 越界时抛 InvalidPath。
    """
    s = _check_rel(rel)
    rs = roots()
    cand = os.path.join(rs[0]['path'], s)
    base = rs[0]['path']
    if not os.path.exists(cand):
        for r in rs[1:]:
            if s == r['label'] or s.startswith(r['label'] + '/'):
                rest = s[len(r['label']):].lstrip('/')
                cand = os.path.join(r['path'], rest) if rest else r['path']
                base = r['path']
                break
    if not _under(os.path.realpath(cand), base):
        raise InvalidPath('路径超出允许目录')
    return cand


def walk():
    """遍历全部目录，产出 (绝对路径, 相对路径)。

    隐藏目录（. 和 _ 开头）、Office 临时文件（~$）一律不产出：
    这些是各调用方原来各写一遍的同一套规则，收口到这里免得越改越不一致。
    """
    for r in roots():
        base = r['path']
        if not os.path.isdir(base):
            continue
        for dp, dns, fns in os.walk(base):
            dns[:] = sorted(d for d in dns if not d.startswith(('.', '_')))
            for fn in sorted(fns):
                if fn.startswith(('~$', '.')):
                    continue
                p = os.path.join(dp, fn)
                rel = os.path.relpath(p, base).replace(os.sep, '/')
                if not r['primary']:
                    rel = f"{r['label']}/{rel}"
                yield p, rel
