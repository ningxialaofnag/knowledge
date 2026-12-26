"""对话助手资料文件夹：用户指定的只读目录来源（与旧 docroots 共用同一份清单）。

第三层文档管理的「让对话助手直接使用指定文件夹」落在这里。它不复制文件、不建
队列，只维护 ``知识库位置.txt`` 里的只读来源：

    /vol2/共享/文档库        # 第一行：主目录（上传/新建/改名/删除只发生在它里面）
    /vol2/共享/制度文件      # 其余行：只读来源，原文件不动
    /vol2/共享/项目资料

``docroots`` 是路径解析的唯一入口（旧入库工人 / 新核心 / doc_read 都走它）。
本模块只做校验与清单读写，并告诉界面哪些目录真的可以被对话助手读到。主目录
永远保留；父子重叠、知识库自身目录、重复目录会被拒绝，避免同一份文件被
重复提取，也避免同步/入库程序把知识库自己再收一遍。
"""
from __future__ import annotations

import os

from kb_core import config
from kb_core.knowledge import dirsync, docroots


def _abs(path: str) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(path).strip())))


def _under(path: str, base: str) -> bool:
    return path == base or path.startswith(base + os.sep)


def list_path() -> str:
    """清单文件位置（写时也用它）：RAG_WORKDOCS_LIST 优先，否则 data 上一级。"""
    env = (os.environ.get('RAG_WORKDOCS_LIST') or '').strip()
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.join(os.path.dirname(os.path.abspath(config.KB_DATA_ROOT)), docroots.LIST_NAME)


def primary() -> str:
    return _abs(config.KB_WORKDOCS_DIR)


def _read_lines() -> list[str]:
    try:
        with open(list_path(), encoding='utf-8') as f:
            return f.read().splitlines()
    except OSError:
        return []


def _write_lines(lines: list[str]) -> None:
    path = list_path()
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines).rstrip('\n') + '\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _existing() -> list[str]:
    out = []
    for line in _read_lines():
        raw = line.strip()
        if not raw or raw.startswith('#'):
            continue
        out.append(_abs(raw))
    return out


def _check(path: str) -> str:
    raw = str(path or '').strip()
    if not raw or '\n' in raw or '\r' in raw:
        raise ValueError('请填一个目录')
    real = _abs(raw)
    if not os.path.isdir(real):
        raise ValueError('目录不存在：%s' % real)
    if not dirsync.in_allowed_root(real):
        raise ValueError('只能选这些位置里的目录：%s' % '、'.join(dirsync.allowed_roots()))
    kb_roots = [config.KB_ROOT, config.KB_DATA_ROOT, config.KB_SOURCES_ROOT, config.KB_INBOX_DIR]
    if any(_under(real, _abs(item)) for item in kb_roots if item):
        raise ValueError('知识库自己的目录不能当资料文件夹：%s' % real)
    main = primary()
    if _under(real, main) or _under(main, real):
        raise ValueError('这个目录和文档主目录重叠：%s' % real)
    for other in _existing():
        if other == real:
            raise ValueError('这个目录已经在对话助手资料文件夹里了：%s' % real)
        if _under(real, other) or _under(other, real):
            raise ValueError('这个目录和已有的资料文件夹重叠：%s' % real)
    return real


def status() -> dict:
    roots = docroots.roots()
    out = []
    for root in roots:
        if root.get('primary'):
            continue
        path = root.get('path') or ''
        out.append({
            'path': path,
            'label': root.get('label') or os.path.basename(path.rstrip(os.sep)),
            'exists': os.path.isdir(path),
        })
    return {
        'ok': True,
        'primary': primary(),
        'primary_exists': os.path.isdir(primary()),
        'list_file': list_path(),
        'sources': out,
        'roots': dirsync.allowed_roots(),
        'hint': '这些文件夹只读使用：对话助手可以直接读取和检索，原文件不会被改名、移动或删除；后台入库任务会自动扫描它们。',
    }


def add(path: str) -> dict:
    real = _check(path)
    lines = _read_lines()
    # 保持「第一行 = 保存的主目录」的清单约定；已有文件不重排、不丢注释。
    # 已经选了新工作目录但还没重启时，第一行是新目录；不能因为当前进程
    # 还在用旧目录就把旧目录插回第一行，把新目录误降成只读来源。
    if not any(ln.strip() and not ln.strip().startswith('#') for ln in lines):
        lines = [primary()] + lines
    lines.append(real)
    _write_lines(lines)
    return {'ok': True, 'path': real}


def remove(path: str) -> dict:
    target = _abs(str(path or '').strip())
    if not target:
        raise ValueError('缺少目录')
    if target == primary():
        raise ValueError('文档主目录不能移除')
    lines = _read_lines()
    keep = []
    removed = False
    for line in lines:
        raw = line.strip()
        if raw and not raw.startswith('#') and _abs(raw) == target:
            removed = True
            continue
        keep.append(line)
    if not removed:
        raise ValueError('这个目录不在对话助手资料文件夹里：%s' % target)
    _write_lines(keep)
    return {'ok': True, 'path': target}
