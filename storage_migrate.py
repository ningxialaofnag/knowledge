#!/usr/bin/env python3
"""S-616 旧安装 → 统一知识存储根的复制迁移（只复制，不移动、不删除旧数据）。

用法（应用须先停止，避免边写边复制）：
    python storage_migrate.py --to /Users/kevin/知识中枢资料 --dry-run
    python storage_migrate.py --to /Users/kevin/知识中枢资料 --apply

规则见 docs/PLAN-知识存储根目录与入库整理.md：
  - 旧程序数据目录里的 data（除 extlib/conversations/update）、extlib、conversations、
    sources、当前工作目录、inbox、exports、logs、wiki 全量复制到新知识根；
  - 运行时不迁：runtime、venv、模型、程序代码、data/update 更新缓存；
  - 旧目录原样保留，复制前后文件数/字节/SHA-256 对得上才写应用级指针；
  - 目标已有同路径但内容不同 → 立即中止，不覆盖。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import sys
import time
from datetime import datetime, timezone

import storage_root
from knowledge_types import is_knowledge_file, JUNK_NAMES, JUNK_PREFIXES, JUNK_SUFFIXES

BASE = os.path.dirname(os.path.abspath(__file__))


def _abs(path: str) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(path).strip())))


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _old_workdocs(old_base: str) -> str:
    list_path = os.path.join(old_base, '知识库位置.txt')
    try:
        with open(list_path, encoding='utf-8') as f:
            for line in f:
                raw = line.strip()
                if raw and not raw.startswith('#'):
                    return _abs(raw)
    except OSError:
        pass
    return os.path.join(old_base, 'sources', 'workdocs')


def _old_readonly(old_base: str) -> list[str]:
    list_path = os.path.join(old_base, '知识库位置.txt')
    out = []
    try:
        with open(list_path, encoding='utf-8') as f:
            lines = [x.strip() for x in f if x.strip() and not x.strip().startswith('#')]
    except OSError:
        return out
    primary = _abs(lines[0]) if lines else ''
    for raw in lines[1:]:
        p = _abs(raw)
        if p != primary and p not in out:
            out.append(p)
    return out


def _unique_mapping(mappings, key, label, src, dest, skip_top=(), filter_mode='all'):
    src_abs = _abs(src)
    if not os.path.exists(src_abs):
        return
    for m in mappings:
        if _abs(m['src']) == src_abs:
            return
    mappings.append({'key': key, 'label': label, 'src': src_abs,
                     'dest': _abs(dest), 'skip_top': tuple(skip_top),
                     'filter': filter_mode})


def build_mappings(old_base: str, root: str) -> list[dict]:
    old_base = _abs(old_base)
    root = _abs(root)
    p = storage_root.paths(root)
    out = []
    _unique_mapping(out, 'data', '程序数据（索引/配置/状态）',
                    os.path.join(old_base, 'data'), p['data'],
                    skip_top=('extlib', 'conversations', 'update'), filter_mode='system')
    _unique_mapping(out, 'extlib', '外部采集（原样归档/状态）',
                    os.path.join(old_base, 'data', 'extlib'), p['ext'], filter_mode='extlib')
    _unique_mapping(out, 'conversations', '对话记录（JSON）',
                    os.path.join(old_base, 'data', 'conversations'), p['conv'])
    old_workdocs = _old_workdocs(old_base)
    builtin_workdocs = _abs(os.path.join(old_base, 'sources', 'workdocs'))
    if os.path.isdir(os.path.join(old_base, 'sources')):
        _unique_mapping(out, 'sources', '原件库（月度归档/对话来源）',
                        os.path.join(old_base, 'sources'), p['sources'],
                        skip_top=('workdocs',), filter_mode='knowledge')
    if os.path.isdir(builtin_workdocs) and old_workdocs != builtin_workdocs:
        _unique_mapping(out, 'old-workdocs', '原件库/旧版我的文档',
                        builtin_workdocs, os.path.join(p['sources'], '旧版我的文档'),
                        filter_mode='knowledge')
    _unique_mapping(out, 'workdocs', '原件库/我的文档（当前主资料）',
                    old_workdocs, p['workdocs'], filter_mode='knowledge')
    _unique_mapping(out, 'inbox', '收件箱', os.path.join(old_base, 'inbox'), p['inbox'],
                    filter_mode='knowledge')
    _unique_mapping(out, 'exports', '导出', os.path.join(old_base, 'exports'), p['output'],
                    filter_mode='knowledge')
    _unique_mapping(out, 'logs', '日志', os.path.join(old_base, 'logs'), p['logs'])
    _unique_mapping(out, 'wiki', '系统数据/wiki', os.path.join(old_base, 'wiki'), p['wiki'],
                    filter_mode='knowledge')
    return out


def _remap_string(value, replacements):
    if not isinstance(value, str):
        return value
    for old, new in replacements:
        if value == old:
            return new
        if value.startswith(old + os.sep):
            return os.path.join(new, value[len(old) + 1:])
    return value


def _remap_json(value, replacements):
    if isinstance(value, dict):
        return {k: _remap_json(v, replacements) for k, v in value.items()}
    if isinstance(value, list):
        return [_remap_json(v, replacements) for v in value]
    return _remap_string(value, replacements)


def rewrite_migrated_paths(old_base: str, root: str) -> list[str]:
    """把配置/状态 JSON 里指向旧知识位置的绝对路径改到新根（不改索引/蓝表）。

    例如 conv_sync.json 的豆包导入目录、doubao_sync_state 的 dest、旧 system.json
    的 upload 目录。否则复制完成后虽然进程用了新根，旧状态文件还可能把读写
    引回旧目录。只改写前缀确实等于旧知识目录的字符串，不碰 runtime 路径、
    外部只读来源或用户自己的其它目录。
    """
    old_base = _abs(old_base)
    root = _abs(root)
    p = storage_root.paths(root)
    old_workdocs = _old_workdocs(old_base)
    builtin_workdocs = _abs(os.path.join(old_base, 'sources', 'workdocs'))
    pairs = [
        (os.path.join(old_base, 'data', 'extlib'), p['ext']),
        (os.path.join(old_base, 'data', 'conversations'), p['conv']),
        (old_workdocs, p['workdocs']),
        (builtin_workdocs, os.path.join(p['sources'],
                                        '旧版我的文档' if old_workdocs != builtin_workdocs
                                        else '我的文档')),
        (os.path.join(old_base, 'sources'), p['sources']),
        (os.path.join(old_base, 'data'), p['data']),
        (os.path.join(old_base, 'inbox'), p['inbox']),
        (os.path.join(old_base, 'exports'), p['output']),
        (os.path.join(old_base, 'logs'), p['logs']),
        (os.path.join(old_base, 'wiki'), p['wiki']),
    ]
    # 越具体的前缀越先匹配。
    replacements = sorted([(a, b) for a, b in pairs if a and b],
                          key=lambda x: len(x[0]), reverse=True)
    candidates = []
    sd = os.path.join(root, '系统数据')
    for dirpath in (sd, os.path.join(sd, 'config'), os.path.join(sd, 'wps_sync')):
        try:
            names = sorted(os.listdir(dirpath))
        except OSError:
            continue
        for name in names:
            if name.endswith('.json'):
                candidates.append(os.path.join(dirpath, name))
    changed = []
    for path in candidates:
        # 跳过体积过大的非配置 JSON，避免误处理索引/缓存
        try:
            if os.path.getsize(path) > 8 * 1024 * 1024:
                continue
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        new = _remap_json(data, replacements)
        if new != data:
            _write_json_atomic(path, new)
            changed.append(_rel(root, path))
    return changed


def _write_json_atomic(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _rel(root, path):
    try:
        return os.path.relpath(path, root)
    except ValueError:
        return path


def _iter_files(src: str, skip_top=(), filter_mode='all'):
    """逐个产出 (相对路径, 绝对路径, 大小)。目录不存在/符号链接/垃圾/不认识类型跳过。"""
    if os.path.isfile(src):
        yield os.path.basename(src), src, os.path.getsize(src)
        return
    if not os.path.isdir(src):
        return
    for dp, dns, fns in os.walk(src, followlinks=False):
        rel_dir = os.path.relpath(dp, src)
        if rel_dir == '.':
            dns[:] = [d for d in dns if d not in skip_top]
        # 不跟随、也不复制符号链接：迁移只打包真实知识数据，不把外部目标带进来
        dns[:] = [d for d in dns if d not in ('__pycache__', '.git', '.svn')
                  and not os.path.islink(os.path.join(dp, d))]
        for fn in sorted(fns):
            full = os.path.join(dp, fn)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            rel = fn if rel_dir == '.' else os.path.join(rel_dir, fn)
            if rel_dir == '.' and fn in skip_top:
                continue
            lower = fn.lower()
            if fn in JUNK_NAMES or lower.startswith(JUNK_PREFIXES) or lower.endswith(JUNK_SUFFIXES):
                continue
            if filter_mode == 'knowledge' and not is_knowledge_file(fn):
                continue
            if filter_mode == 'extlib':
                rel_posix = rel.replace(os.sep, '/')
                if rel_posix.startswith('files/'):
                    # 归档原件只留心认识的类型；manifest/_index 是采集台账，必须留
                    if not (is_knowledge_file(fn) or fn in ('manifest.json', '_index.json')):
                        continue
            yield rel, full, os.path.getsize(full)


def inspect(old_base: str, root: str) -> dict:
    mappings = build_mappings(old_base, root)
    rows = []
    for m in mappings:
        fc = 0
        b = 0
        for _, _, size in _iter_files(m['src'], m['skip_top'], m.get('filter') or 'all'):
            fc += 1
            b += size
        rows.append({**{k: m[k] for k in ('key', 'label', 'src', 'dest')},
                     'files': fc, 'bytes': b})
    return {
        'old_base': _abs(old_base),
        'root': _abs(root),
        'mappings': rows,
        'total_files': sum(r['files'] for r in rows),
        'total_bytes': sum(r['bytes'] for r in rows),
    }


def migrate(old_base: str, root: str, *, dry_run: bool = False) -> dict:
    """复制迁移并验证。不调用 set_root，由调用方在验证后写指针。"""
    old_base = _abs(old_base)
    root = _abs(root)
    existing = storage_root.configured_root()
    if existing and existing != root:
        raise RuntimeError('这台机器已经配置了另一个知识存储根目录（%s），不能直接切到 %s。'
                           % (existing, root))
    plan = inspect(old_base, root)
    if dry_run:
        return {'ok': True, 'dry_run': True, **plan}

    # 用与安装器相同的校验/布局逻辑；已有指针指向同一根时允许继续。
    root, _notes = storage_root.validate_new_root(root)
    storage_root.ensure_layout(root)

    started = time.time()
    copied = []
    already = []
    conflicts = []
    skipped_symlinks = []
    total_bytes = 0
    total_files = 0

    for m in build_mappings(old_base, root):
        for rel, src, size in _iter_files(m['src'], m['skip_top'], m.get('filter') or 'all'):
            dst = os.path.join(m['dest'], rel)
            total_files += 1
            total_bytes += size
            if os.path.islink(dst):
                raise RuntimeError('目标路径是快捷链接，拒绝覆盖：%s' % dst)
            if os.path.exists(dst):
                if os.path.isdir(dst):
                    raise RuntimeError('目标路径是目录，无法放文件：%s' % dst)
                if os.path.getsize(dst) != size or _sha256(dst) != _sha256(src):
                    conflicts.append({'src': src, 'dst': dst})
                    raise RuntimeError(
                        '目标已存在不同内容，停止迁移且不覆盖：%s（来源 %s）' % (dst, src))
                already.append(dst)
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + '.kb-migrating-%d' % os.getpid()
            try:
                shutil.copy2(src, tmp)
                os.replace(tmp, dst)
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            if _sha256(src) != _sha256(dst):
                raise RuntimeError('复制后校验不一致：%s' % dst)
            copied.append(dst)

    # 旧安装的只读附加来源清单保留（它们是外部来源，不是本次复制出来的数据）
    root_list = os.path.join(root, '知识库位置.txt')
    existing_lines = []
    try:
        with open(root_list, encoding='utf-8') as f:
            existing_lines = [x.rstrip('\n') for x in f]
    except OSError:
        pass
    seen = {_abs(x.strip()) for x in existing_lines if x.strip() and not x.strip().startswith('#')}
    extra = []
    for src in _old_readonly(old_base):
        if src not in seen:
            existing_lines.append(src)
            extra.append(src)
    if extra:
        tmp = root_list + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write('\n'.join(existing_lines).rstrip('\n') + '\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, root_list)

    # 最终核对：每一条映射的源和目的逐文件核对（数量/字节/SHA-256）
    verified_files = 0
    verified_bytes = 0
    for m in build_mappings(old_base, root):
        for rel, src, size in _iter_files(m['src'], m['skip_top'], m.get('filter') or 'all'):
            dst = os.path.join(m['dest'], rel)
            if not os.path.isfile(dst) or os.path.getsize(dst) != size or _sha256(dst) != _sha256(src):
                raise RuntimeError('最终校验不一致：%s' % dst)
            verified_files += 1
            verified_bytes += size

    manifest = {
        'schema': 1,
        'kind': 'knowledgehub-copy-migration',
        'completed_at': datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        'old_base': old_base,
        'root': root,
        'mappings': plan['mappings'],
        'source_files': verified_files,
        'source_bytes': verified_bytes,
        'copied_files': len(copied),
        'already_present_files': len(already),
        'extra_readonly_sources': extra,
        'old_data_kept': True,
        'elapsed_sec': round(time.time() - started, 2),
    }
    manifest['config_paths_rewritten'] = rewrite_migrated_paths(old_base, root)
    marker_dir = os.path.join(root, '系统数据', '迁移')
    os.makedirs(marker_dir, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    manifest_path = os.path.join(marker_dir, 'manifest-%s.json' % stamp)
    with open(manifest_path, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write('\n')
    manifest['manifest_path'] = manifest_path
    manifest['ok'] = True
    return manifest


def _port_open(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.3)
    try:
        return s.connect_ex(('127.0.0.1', port)) == 0
    finally:
        s.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='把旧知识中枢数据复制迁移到统一知识根（旧数据保留）')
    ap.add_argument('--to', required=True, help='知识存储根目录（空目录或已初始化的根）')
    ap.add_argument('--old-base', default=BASE,
                    help='旧版应用数据目录（默认=脚本所在目录；迁移已安装版时传 Application Support/知识中枢）')
    ap.add_argument('--pointer', default='',
                    help='应用级「知识存储位置.txt」路径（默认按 KB_STORAGE_ROOT_FILE 或脚本目录）')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--dry-run', action='store_true')
    g.add_argument('--apply', action='store_true')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--ports', default='8765,8766,8770,8771',
                    help='应用运行时占用的本机端口，逗号分隔；有端口在听就拒绝复制')
    ns = ap.parse_args(argv)
    try:
        old_base = os.path.realpath(os.path.abspath(os.path.expanduser(ns.old_base)))
        if not os.path.isdir(old_base):
            raise ValueError('旧数据目录不存在：%s' % old_base)
        if ns.pointer:
            os.environ['KB_STORAGE_ROOT_FILE'] = os.path.abspath(os.path.expanduser(ns.pointer))
        if ns.apply:
            busy = [int(x) for x in ns.ports.split(',') if x.strip() and _port_open(int(x))]
            if busy:
                raise ValueError('知识中枢正在运行（本机端口在听：%s）。请先完全停止服务/app，再复制；'
                                 '边写边复制会不一致。' % ','.join(map(str, busy)))
        result = migrate(old_base, ns.to, dry_run=ns.dry_run)
        if ns.dry_run:
            if ns.json:
                print('KBJSON' + json.dumps(result, ensure_ascii=False))
            else:
                print('复制迁移预览（没有写任何文件）：')
                print('  旧数据目录：' + result['old_base'])
                print('  新知识根：  ' + result['root'])
                for r in result['mappings']:
                    print('  %-14s %5d 个文件 %10d B  →  %s' % (
                        r['label'], r['files'], r['bytes'], r['dest']))
                print('  合计：%d 个文件 / %d 字节（%.1f MB）' % (
                    result['total_files'], result['total_bytes'],
                    result['total_bytes'] / 1048576.0))
            return 0
        # 全部复制且校验通过后才切换指针；旧数据一个不删。
        storage_root.set_root(ns.to)
        result = {**result, 'pointer_written': True}
        if ns.json:
            print('KBJSON' + json.dumps(result, ensure_ascii=False))
        else:
            print('复制迁移完成，已切换知识存储根目录：' + result['root'])
            print('  校验通过：%d 个文件 / %d 字节' % (result['source_files'], result['source_bytes']))
            print('  新复制：%d 个文件；目标原本已有同内容：%d 个' % (
                result['copied_files'], result['already_present_files']))
            print('  迁移清单：' + result['manifest_path'])
            print('  旧数据全部保留，没有删除或移动。')
        return 0
    except Exception as e:  # noqa: BLE001
        if ns.json:
            print('KBJSON' + json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False))
        else:
            print('迁移失败：' + str(e), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
