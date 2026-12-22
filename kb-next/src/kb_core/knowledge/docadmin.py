"""文档管理的写链路：删除/下架/恢复、重建索引、改名移动后的索引同步。

文件搬运与目录整理在 ``fileops``；本模块负责让文档库、向量索引、知识页、
编译状态、下架名单与图谱保持一致。解析、OCR、知识编译等重活仍由旧维护
worker 执行，本模块只重置状态并写入相同的编译信号。
"""
from __future__ import annotations

import glob
import os
import shutil

from kb_core import config
from kb_core import rag_utils as ru
from kb_core import wiki_engine as wiki
from kb_core.knowledge import docroots, fileops, graph_tools, unlisted


def _kp_glob() -> str:
    return os.path.join(config.KB_KPAGE_DIR, '*.json')


def _night_path() -> str:
    return os.path.join(config.KB_DATA_ROOT, 'night_state.json')


def _clear_caches(force_index: bool = False) -> None:
    try:
        from kb_core import retrieval

        retrieval.clear_cache()
    except Exception:  # noqa: BLE001
        pass
    try:
        from kb_core.knowledge import docindex

        docindex.invalidate(block=force_index)
    except Exception:  # noqa: BLE001
        pass
    try:
        fileops.invalidate()
    except Exception:  # noqa: BLE001
        pass


def _kick() -> bool:
    try:
        from kb_core.knowledge import docupload

        return docupload.trigger_compile('kb-next 文档管理')
    except Exception:  # noqa: BLE001
        return False


def _kp_by_source() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path in glob.glob(_kp_glob()):
        kd = ru.read_json(path, None)
        if isinstance(kd, dict):
            out.setdefault(str(kd.get('source') or ''), []).append(path)
    return out


def _drop_kpages(paths: list[str], kp_by_source: dict[str, list[str]] | None = None) -> int:
    index = kp_by_source if kp_by_source is not None else _kp_by_source()
    removed = 0
    for rel in paths:
        for path in index.get(rel, []):
            try:
                os.remove(path)
                removed += 1
            except OSError:
                pass
    return removed


def _remove_from_night_state(rels: list[str], *,
                             drop_compiled: bool = True) -> int:
    """把文档从编译状态里摘掉；返回改动条数。"""
    path = _night_path()
    ns = ru.read_json(path, {}) or {}
    if not isinstance(ns, dict):
        return 0
    changed = 0
    abs_set = set()
    for rel in rels:
        try:
            abs_set.add(os.path.abspath(docroots.abs_of(rel)))
        except Exception:  # noqa: BLE001
            pass
    for bucket in ('failed', 'compiled'):
        if not drop_compiled and bucket == 'compiled':
            continue
        lst = ns.get(bucket) or []
        keep = [x for x in lst if os.path.abspath(str(x)) not in abs_set]
        if len(keep) != len(lst):
            ns[bucket] = keep
            changed += len(lst) - len(keep)
    attempts = ns.get('failed_attempts')
    if isinstance(attempts, dict):
        for key in [k for k in attempts if os.path.abspath(str(k)) in abs_set]:
            attempts.pop(key, None)
            changed += 1
    if changed:
        ru.write_json(path, ns)
    return changed


def delete_paths(paths: list[str], delete_files: bool = False,
                 by: str = '网页·文档管理') -> dict:
    """从私有知识库下架；默认保留原始文件，delete_files 时连主目录文件一起删。"""
    raw = [str(p).strip() for p in (paths or []) if str(p or '').strip()][:200]
    if not raw:
        raise ValueError('未指定文档')
    dirs: list[str] = []
    expanded: list[str] = []
    failed: list[dict] = []
    for rel in raw:
        try:
            ap = docroots.safe_abs(rel)
        except (ValueError, OSError):
            failed.append({'path': rel, 'error': '路径不合法'})
            continue
        if os.path.isdir(ap):
            dirs.append(rel)
            for dp, _dns, fns in os.walk(ap):
                for fn in fns:
                    if fn.startswith(('~$', '.')):
                        continue
                    rel2 = docroots.rel_of(os.path.join(dp, fn))
                    if rel2:
                        expanded.append(rel2)
        else:
            expanded.append(rel)
    expanded = expanded[:2000]
    if failed and not expanded and not dirs:
        raise ValueError('路径不合法')
    done: list[str] = []
    skipped_files: list[str] = []
    kp_by_source = _kp_by_source()
    for rel in expanded:
        try:
            abs_path = docroots.safe_abs(rel)
        except (ValueError, OSError):
            failed.append({'path': rel, 'error': '路径不合法'})
            continue
        try:
            wiki.delete_source(rel)
        except Exception as e:  # noqa: BLE001
            failed.append({'path': rel, 'error': '删索引失败: %s' % str(e)[:80]})
            continue
        _drop_kpages([rel], kp_by_source)
        if delete_files and docroots.is_extra(rel):
            skipped_files.append(rel)
        elif delete_files:
            try:
                if os.path.isfile(abs_path):
                    os.remove(abs_path)
            except OSError as e:
                failed.append({'path': rel, 'error': '删文件失败: %s' % str(e)[:80]})
        done.append(rel)

    _remove_from_night_state(done, drop_compiled=True)
    if done:
        try:
            unlisted.add(done, by=by)
        except Exception:  # noqa: BLE001
            pass
        try:
            graph_tools.notify_removed(done)
        except Exception:  # noqa: BLE001
            pass

    removed_dirs: list[str] = []
    for rel in dirs:
        try:
            ap = docroots.safe_abs(rel)
            if docroots.is_extra(rel):
                removed_dirs.append(rel)
                continue
            if delete_files:
                shutil.rmtree(ap, ignore_errors=True)
                removed_dirs.append(rel)
            else:
                for dp, dns, fns in os.walk(ap, topdown=False):
                    if not dns and not fns:
                        try:
                            os.rmdir(dp)
                        except OSError:
                            pass
                removed_dirs.append(rel)
        except (ValueError, OSError) as e:
            failed.append({'path': rel, 'error': '删目录失败: %s' % str(e)[:80]})

    _clear_caches(force_index=True)
    return {
        'ok': True,
        'deleted': len(done),
        'paths': done,
        'dirs': removed_dirs,
        'failed': failed,
        'files_kept': skipped_files,
        'delete_files': bool(delete_files),
    }


def reindex_paths(paths: list[str], limit: int = 100) -> dict:
    """删掉所选来源的旧索引/知识页，重置编译状态并请求后台重新索引。"""
    asked = [str(p).strip() for p in (paths or []) if str(p or '').strip()][:500]
    if not asked:
        raise ValueError('未指定文档')
    dropped = 0
    failed: list[dict] = []
    for rel in asked:
        if rel.startswith('/') or '..' in rel.split('/'):
            failed.append({'path': rel, 'error': '路径不合法'})
            continue
        try:
            wiki.delete_source(rel)
            dropped += 1
        except Exception as e:  # noqa: BLE001
            failed.append({'path': rel, 'error': '删索引失败: %s' % str(e)[:80]})
    removed_kp = _drop_kpages(asked)
    _remove_from_night_state(asked, drop_compiled=True)
    _clear_caches(force_index=True)
    kicked = _kick()
    details = ['已登记重新索引与知识编译，后台维护任务会继续处理'] if kicked else []
    return {
        'ok': True,
        'dropped': dropped,
        'kpages_removed': removed_kp,
        'failed': failed,
        'details': details,
        'limit': max(1, min(int(limit or 100), 500)),
    }


def reprocess_path(rel: str) -> dict:
    """重置单个异常文档的失败状态并请求后台重试；不直接启动 worker。"""
    rel = fileops.norm(rel)
    if not rel:
        raise ValueError('缺少文档路径')
    full = docroots.abs_of(rel)
    if not os.path.isfile(full):
        raise ValueError('文档不存在')
    try:
        wiki.delete_source(rel)
    except Exception:  # noqa: BLE001
        pass
    _drop_kpages([rel])
    _remove_from_night_state([rel], drop_compiled=True)
    _clear_caches(force_index=True)
    _kick()
    return {'ok': True, 'path': rel, 'queued': True,
            'note': '已重置失败状态，后台维护任务会重新解析并入库'}


def sync_after_change(old: str, new: str, is_dir: bool) -> dict:
    """改名/移动后同步向量/知识页/图谱/下架名单与缓存。"""
    out: dict = {'retag': None, 'graph': 0}
    try:
        out['retag'] = (fileops.retag_tree(old, new) if is_dir
                        else fileops._retag(old, new))
    except Exception:  # noqa: BLE001
        pass
    try:
        out['graph'] = graph_tools.notify_moved(old, new)
    except Exception:  # noqa: BLE001
        out['graph'] = 0
    try:
        if unlisted.is_unlisted(old):
            unlisted.remove([old])
            if not is_dir:
                unlisted.add([new], by='改名同步')
    except Exception:  # noqa: BLE001
        pass
    _clear_caches(force_index=True)
    return out


def unlisted_rows() -> list[dict]:
    return unlisted.listing()


def restore_paths(paths: list[str]) -> dict:
    asked = [str(p).strip() for p in (paths or []) if str(p or '').strip()][:200]
    if not asked:
        raise ValueError('未指定文档')
    result = unlisted.remove(asked)
    _clear_caches()
    return result
