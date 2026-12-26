#!/usr/bin/env python3
"""统一知识存储根目录：一个目录管住全部知识数据。

设计见 docs/PLAN-知识存储根目录与入库整理.md（S-616）。

这里只负责“根目录本身”：校验、建固定子目录、写根标记、写应用级指针、
给出全部派生路径。知识数据具体怎么读写仍由各模块负责。

重要边界：
- 不设置 KB_KNOWLEDGE_ROOT / KB_STORAGE_ROOT，且没有指针文件时，本模块不做任何事；
  现有安装继续走原来的程序数据目录，不会因为升级悄悄换存储位置。
- 指针文件是应用级配置，不放在知识根里，也不含密钥。
- 根目录不存在/不可写时只报告，不偷偷创建（移动盘没插时尤其不能把挂载点
  变成一个空目录），也不回落写程序目录。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

SCHEMA = 1
KIND = 'knowledgehub-knowledge-root'
MARKER_NAME = '.knowledgehub-root.json'
POINTER_NAME = '知识存储位置.txt'
BASE = os.path.dirname(os.path.abspath(__file__))

# 固定顶层目录与关键子目录（相对知识根）。外部采集留出 files 给现有 extlib 结构。
TOP_DIRS = (
    '原件库',
    '外部采集',
    '对话记录',
    '系统数据',
    '收件箱',
    '导出',
    '日志',
    '整理库',
)
NESTED_DIRS = (
    '原件库/我的文档',
    '原件库/对话',
    '原件库/对话/豆包导入',
    '原件库/对话/其他来源',
    '外部采集/files',
    '收件箱/drop',
    '整理库/待确认',
    '系统数据/config',
    '系统数据/agent',
    '系统数据/product',
    '系统数据/wiki',
)


def _abs(path: str) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(path).strip())))


def _overlap(a: str, b: str) -> bool:
    """a、b 是否相同或互为父子（realpath 后比较）。"""
    try:
        return os.path.commonpath([a, b]) in (a, b)
    except ValueError:
        return False


def pointer_file() -> str:
    """应用级指针文件：环境变量 > 程序目录下的「知识存储位置.txt」。"""
    for name in ('KB_STORAGE_ROOT_FILE', 'RAG_STORAGE_ROOT_FILE'):
        value = (os.environ.get(name) or '').strip()
        if value:
            return os.path.abspath(os.path.expanduser(value))
    return os.path.join(BASE, POINTER_NAME)


def _read_first_line(path: str) -> str:
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                raw = line.strip()
                if raw and not raw.startswith('#'):
                    return raw
    except OSError:
        pass
    return ''


def root_from_env() -> str:
    for name in ('KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT'):
        value = (os.environ.get(name) or '').strip()
        if value:
            return _abs(value)
    return ''


def configured_root() -> str:
    """当前配置的根：环境变量优先，其次指针文件；都没有返回空串。"""
    env_root = root_from_env()
    if env_root:
        return env_root
    return pointer_root()


def pointer_root() -> str:
    """只读应用级指针文件里的根（不看当前进程继承的环境变量）。"""
    raw = _read_first_line(pointer_file())
    return _abs(raw) if raw else ''


def paths(root: str | None = None) -> dict:
    """知识根下所有固定路径（不检查存在）。键名是模块无关的稳定名字。"""
    root = _abs(root or configured_root())
    if not root:
        return {}
    return {
        'knowledge_root': root,
        'marker': os.path.join(root, MARKER_NAME),
        'data': os.path.join(root, '系统数据'),
        'sources': os.path.join(root, '原件库'),
        'workdocs': os.path.join(root, '原件库', '我的文档'),
        'workdocs_list': os.path.join(root, '知识库位置.txt'),
        'conv': os.path.join(root, '对话记录'),
        'ext': os.path.join(root, '外部采集'),
        'inbox': os.path.join(root, '收件箱'),
        'logs': os.path.join(root, '日志'),
        'output': os.path.join(root, '导出'),
        'organized': os.path.join(root, '整理库'),
        'agent': os.path.join(root, '系统数据', 'agent'),
        'product': os.path.join(root, '系统数据', 'product'),
        'drop': os.path.join(root, '收件箱', 'drop'),
        'wiki': os.path.join(root, '系统数据', 'wiki'),
        'config': os.path.join(root, '系统数据', 'config'),
    }


def env_for(root: str | None = None) -> dict:
    """把根目录派生出的全部环境变量（旧名 + 新名）返回；不修改 os.environ。"""
    root = _abs(root or configured_root())
    if not root:
        return {}
    p = paths(root)
    return {
        'KB_KNOWLEDGE_ROOT': root,
        'KB_STORAGE_ROOT': root,
        'KB_STORAGE_ROOT_FILE': pointer_file(),
        'RAG_DATA_DIR': p['data'],
        'KB_DATA_DIR': p['data'],
        'RAG_SOURCES_DIR': p['sources'],
        'KB_SOURCES_DIR': p['sources'],
        'RAG_WORKDOCS_DIR': p['workdocs'],
        'KB_WORKDOCS_DIR': p['workdocs'],
        'RAG_WORKDOCS_LIST': p['workdocs_list'],
        'KB_WORKDOCS_LIST': p['workdocs_list'],
        'RAG_CONV_DIR': p['conv'],
        'KB_CONV_DIR': p['conv'],
        'RAG_EXT_DIR': p['ext'],
        'RAG_INBOX_DIR': p['inbox'],
        'KB_INBOX_DIR': p['inbox'],
        'RAG_LOG_DIR': p['logs'],
        'KB_LOG_DIR': p['logs'],
        'RAG_OUTPUT_DIR': p['output'],
        'RAG_OUTPUT_DIR_FILE': os.path.join(p['config'], 'output_dir.txt'),
        'KB_OUTPUT_DIR': p['output'],
        'KB_OUTPUT_DIR_FILE': os.path.join(p['config'], 'output_dir.txt'),
        'KB_ORGANIZED_DIR': p['organized'],
        'RAG_AGENT_HOME': p['agent'],
        'KB_AGENT_HOME': p['agent'],
        'LANGBOT_DATA_ROOT': p['product'],
        'KB_AGENT_IM_INBOX': os.path.join(p['product'], 'im_inbox'),
        'RAG_KB_DROP': p['drop'],
        'RAG_WIKI_DIR': p['wiki'],
        'RAG_VAULT_DIR': p['wiki'],
        'KB_VAULT_DIR': p['wiki'],
    }


def _required_dirs():
    return TOP_DIRS + NESTED_DIRS


def _check_collisions(root: str) -> None:
    """在动盘前先检查同名冲突，避免建了一半才发现是文件或符号链接。"""
    for rel in _required_dirs():
        target = os.path.join(root, rel)
        if os.path.islink(target):
            raise ValueError(f'知识根里已有同名快捷链接，不能直接使用：{target}')
        if os.path.exists(target) and not os.path.isdir(target):
            raise ValueError(f'知识根里已有同名文件挡住目录：{target}')
    for name in (MARKER_NAME, '知识库位置.txt'):
        target = os.path.join(root, name)
        if os.path.islink(target):
            raise ValueError(f'知识根里已有同名快捷链接，不能直接使用：{target}')
        if os.path.exists(target) and not os.path.isfile(target):
            raise ValueError(f'知识根里已有同名目录挡住文件：{target}')


def validate_new_root(raw: str) -> tuple[str, list[str]]:
    """校验“要把某个路径设为知识根”的输入，返回 (realpath, 说明列表)。

    只做校验与建目录探针，不写根标记/指针；真正的切换由 set_root 完成。
    """
    raw = str(raw or '').strip()
    if not raw or '\x00' in raw or '\n' in raw or '\r' in raw:
        raise ValueError('请选择一个知识存储目录')
    expanded = os.path.expanduser(raw)
    if not os.path.isabs(expanded):
        raise ValueError('请使用绝对路径（例如 /Users/你的名字/知识中枢资料）')
    root = _abs(expanded)
    if root == '/':
        raise ValueError('不能把整个硬盘根目录当作知识存储目录，请选一个文件夹')
    base = _abs(BASE)
    if _overlap(root, base):
        raise ValueError('知识存储目录不能是程序/应用数据目录本身，也不能包含它；请另选一个文件夹')
    if os.path.exists(root) and not os.path.isdir(root):
        raise ValueError(f'这是一个文件，不能当作知识存储目录：{root}')
    if not os.path.isdir(root):
        os.makedirs(root, exist_ok=True)
    _check_collisions(root)
    probe = os.path.join(root, f'.kb-root-probe-{os.getpid()}-{id(root)}')
    try:
        with open(probe, 'x', encoding='utf-8') as f:
            f.write('ok')
    except OSError as e:
        raise ValueError(f'这个目录不可写：{e}') from e
    finally:
        try:
            os.unlink(probe)
        except OSError:
            pass
    notes = []
    if os.listdir(root):
        notes.append('这个文件夹里原来已有其他内容；不会删除或移动它们，只会在其中建立固定的知识子目录。')
    return root, notes


def ensure_layout(root: str) -> dict:
    """在已校验的根目录里建固定子目录、根标记和文档清单（幂等）。"""
    root = _abs(root)
    if not root or not os.path.isdir(root):
        raise ValueError(f'知识目录不存在：{root}')
    _check_collisions(root)
    created = []
    for rel in _required_dirs():
        target = os.path.join(root, rel)
        if not os.path.isdir(target):
            os.makedirs(target, exist_ok=True)
            created.append(rel)
    marker_path = os.path.join(root, MARKER_NAME)
    created_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    old = {}
    try:
        with open(marker_path, encoding='utf-8') as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = {}
    if old and old.get('kind') not in (None, KIND):
        raise ValueError(f'根目录标记不是知识中枢创建的：{marker_path}')
    if old.get('created_at'):
        created_at = str(old['created_at'])
    marker = {
        'schema': SCHEMA,
        'kind': KIND,
        'created_at': created_at,
        'updated_at': datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        'app_version': os.environ.get('KB_VERSION', ''),
    }
    tmp = marker_path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(marker, f, ensure_ascii=False, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, marker_path)
    list_path = os.path.join(root, '知识库位置.txt')
    if not os.path.exists(list_path) or not _read_first_line(list_path):
        primary = os.path.join(root, '原件库', '我的文档')
        tmp = list_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(primary + '\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, list_path)
    return {
        'root': root,
        'created_dirs': created,
        'marker': marker_path,
        'workdocs_list': list_path,
        'paths': paths(root),
    }


def _write_pointer(root: str) -> str:
    target = pointer_file()
    parent = os.path.dirname(target) or '.'
    os.makedirs(parent, exist_ok=True)
    tmp = target + f'.tmp-{os.getpid()}'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(root + '\n')
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, target)
    return target


def set_root(raw: str) -> dict:
    """首次设定知识根：建目录/清单/标记，校验无误后原子写应用级指针。"""
    existing = configured_root()
    text = str(raw or '').strip()
    if not text or '\x00' in text or '\n' in text or '\r' in text:
        raise ValueError('请选择一个知识存储目录')
    expanded = os.path.expanduser(text)
    if not os.path.isabs(expanded):
        raise ValueError('请使用绝对路径（例如 /Users/你的名字/知识中枢资料）')
    candidate = _abs(expanded)
    if existing and existing != candidate:
        raise ValueError(
            '这台机器已经配置了知识存储目录（%s）。已有数据不能直接切到新目录；'
            '请使用迁移向导，当前配置未改动。' % existing)
    root, notes = validate_new_root(text)
    if existing and existing != root:
        raise ValueError(
            '这台机器已经配置了知识存储目录（%s）。已有数据不能直接切到新目录；'
            '请使用迁移向导，当前配置未改动。' % existing)
    layout = ensure_layout(root)
    pointer = _write_pointer(root)
    layout.update({'pointer': pointer, 'notes': notes})
    return layout


def switch_root_pointer(raw: str, *, expected_current: str) -> str:
    """整体迁移校验通过后，把应用级指针从 expected_current 原子切到新根。

    只允许在同一块盘的迁移完成后调用；必须确认新根已有本产品标记，且指针
    仍然是预期旧根（避免并发升级/手工修改时覆盖别人的新配置）。不修改环境
    变量：正在运行的进程仍用旧路径，必须重启后读新指针；旧根一个文件不删。
    """
    target = _abs(raw)
    expected = _abs(expected_current)
    current = pointer_root()
    if not current:
        raise ValueError('当前没有应用级知识存储指针，不能整体切换')
    if current != expected:
        raise ValueError('知识存储指针已经变化（当前 %s），拒绝覆盖；请重启软件后重试' % current)
    if target == current or _overlap(target, current):
        raise ValueError('新知识根不能与旧根相同或互相包含')
    if not os.path.isdir(target):
        raise ValueError('新知识根不存在：%s' % target)
    marker_path = os.path.join(target, MARKER_NAME)
    try:
        with open(marker_path, encoding='utf-8') as f:
            marker = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError('新知识根缺少有效的根标记：%s' % marker_path) from e
    if marker.get('schema') != SCHEMA or marker.get('kind') not in (None, KIND):
        raise ValueError('新知识根的根标记不是本产品创建的：%s' % marker_path)
    return _write_pointer(target)


def _dir_info(path: str) -> dict:
    return {
        'path': path,
        'exists': os.path.isdir(path),
        'writable': bool(os.path.isdir(path) and os.access(path, os.W_OK)),
    }


def legacy_present() -> bool:
    """程序数据目录里是否有旧版知识数据（用于区分“全新安装”和“旧安装未迁移”）。"""
    for name in ('data', 'sources', 'logs', 'inbox', '知识库位置.txt'):
        if os.path.exists(os.path.join(BASE, name)):
            return True
    return False


def status() -> dict:
    env_root = root_from_env()
    raw_pointer = _read_first_line(pointer_file())
    root = env_root or (_abs(raw_pointer) if raw_pointer else '')
    configured = bool(root)
    exists = bool(root and os.path.isdir(root))
    writable = bool(exists and os.access(root, os.W_OK))
    marker_ok = False
    marker_path = os.path.join(root, MARKER_NAME) if root else ''
    if exists and os.path.isfile(marker_path):
        try:
            with open(marker_path, encoding='utf-8') as f:
                marker_ok = json.load(f).get('schema') == SCHEMA
        except (OSError, ValueError):
            marker_ok = False
    info = {
        'configured': configured,
        'source': 'environment' if env_root else ('pointer' if raw_pointer else ''),
        'root': root,
        'exists': exists,
        'writable': writable,
        'usable': bool(configured and exists and writable and marker_ok),
        'marker_ok': marker_ok,
        'marker': marker_path,
        'pointer_file': pointer_file(),
        'legacy_present': legacy_present(),
        'issues': [],
        'paths': {},
    }
    if configured:
        if not exists:
            info['issues'].append('知识存储目录不存在（移动盘可能没接上）。不会回落写程序目录。')
        elif not writable:
            info['issues'].append('知识存储目录不可写。')
        if exists and not marker_ok:
            info['issues'].append('缺少或无法识别知识根标记。')
        if exists:
            info['paths'] = {k: _dir_info(v) for k, v in paths(root).items()
                             if k not in ('knowledge_root', 'marker', 'workdocs_list')}
    return info


def _json_print(obj):
    print('KBJSON' + json.dumps(obj, ensure_ascii=False, sort_keys=True))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='知识存储根目录：校验、初始化、查看状态')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--init', metavar='DIR', help='首次设定知识存储目录并写指针（不迁移旧数据）')
    g.add_argument('--status', action='store_true', help='显示当前配置与实际路径')
    g.add_argument('--print-env', action='store_true', help='输出派生环境变量（shell eval 用）')
    ap.add_argument('--json', action='store_true')
    ns = ap.parse_args(argv)
    try:
        if ns.init is not None:
            result = set_root(ns.init)
            if ns.json:
                _json_print({'ok': True, **result})
            else:
                print('知识存储目录已设定：' + result['root'])
                for k, v in result['paths'].items():
                    if isinstance(v, str):
                        print(f'  {k}: {v}')
            return 0
        if ns.status:
            st = status()
            if ns.json:
                _json_print({'ok': st['usable'], **st})
            else:
                print('知识存储目录：' + (st['root'] or '（未设置）'))
                print('配置来源：' + (st['source'] or '无'))
                print('可用：' + ('是' if st['usable'] else '否'))
                for issue in st['issues']:
                    print('  ! ' + issue)
            return 0 if st['usable'] else 1
        env = env_for()
        if not env:
            if ns.json:
                _json_print({'ok': False, 'error': '还没有配置知识存储目录'})
            else:
                print('还没有配置知识存储目录', file=sys.stderr)
            return 1
        if ns.json:
            _json_print({'ok': True, **env})
        else:
            for k, v in env.items():
                print(f'{k}={v}')
        return 0
    except ValueError as e:
        if ns.json:
            _json_print({'ok': False, 'error': str(e)})
        else:
            print('错误：' + str(e), file=sys.stderr)
        return 2
    except OSError as e:
        if ns.json:
            _json_print({'ok': False, 'error': str(e)})
        else:
            print('错误：' + str(e), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
