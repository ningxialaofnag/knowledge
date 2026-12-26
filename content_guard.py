#!/usr/bin/env python3
"""content_guard.py — 入库前的「同内容已入库」守卫。

为什么需要（2026-12-07）
    入库判重一直只看**路径**：`rel in db_sources`。同一份资料换个目录、换个名字，
    路径就不同，于是整本重跑一遍——一本 522 页的扫描书要 OCR 两小时。12-07 夜
    就有一本书因为「空格版 / 下划线版」两份路径被 OCR 了两遍，2174 页、约 44% 的
    夜间算力花在重复上。

口径
    只有内容完全一致才算重复：先按大小粗筛（大小唯一的不可能重复，连读盘都省），
    命中候选才算全文件 sha256，哈希相同才跳过。
    跳过的文件**不入库**——内容已经在库里（同一个 source 的那份），不需要第二份；
    这比「复用文本再写一遍」更省，也不会让检索结果里出现两条同内容。

成本
    稳态下每次增量扫描的候选只有新文件，且只有大小与库里某个文件相同的才读盘，
    所以正常一轮几乎零成本；真正的重复（大 PDF）付出的是「哈希一个文件」而不是
    「解析 + 切块 + 向量化 + 两小时 OCR」。

缓存
    `data/.content_hash_cache.json` 按 (绝对路径, 大小, mtime) 记哈希，文件改了
    mtime 变，键自然失效，不会拿旧哈希误判。
"""
from __future__ import annotations

import hashlib
import json
import os

import config

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE_PATH = os.path.join(config.DATA_DIR, '.content_hash_cache.json')


def sha256_file(path, buf=4 << 20):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(buf)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _load_cache():
    try:
        with open(CACHE_PATH, 'r', encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cache(cache):
    tmp = CACHE_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(cache, f)
    os.replace(tmp, CACHE_PATH)


_CACHE = None


def _cache():
    global _CACHE
    if _CACHE is None:
        _CACHE = _load_cache()
    return _CACHE


def cached_sha(path, size=None, mtime_ns=None):
    """带缓存的 sha256；同一个文件不会重复读盘。"""
    try:
        st = os.stat(path)
    except OSError:
        return ''
    size = st.st_size if size is None else size
    mtime_ns = st.st_mtime_ns if mtime_ns is None else mtime_ns
    key = '%s\x00%d\x00%d' % (os.path.abspath(path), size, mtime_ns)
    c = _cache()
    hit = c.get(key)
    if hit:
        return hit
    try:
        h = sha256_file(path)
    except OSError:
        return ''
    c[key] = h
    if len(c) > 50000:            # 别让缓存无限长
        for k in list(c)[:10000]:
            c.pop(k, None)
    return h


def flush_cache():
    """把缓存落盘（调用方在批量结束后调一次即可）。"""
    if _CACHE is not None:
        _save_cache(_CACHE)


def indexed_sizes(root, sources, abs_of=None):
    """把「库里已有的来源」按大小分组：{size: [绝对路径]}。

    只 stat 不读内容——6848 个文件约 100ms，换来「大小唯一就完全不用读盘」。

    abs_of：rel -> 绝对路径的解析函数。原文件目录可以有多个（docroots），
    那种情况下 rel 带「标签/」前缀，不能直接 os.path.join(root, rel)。
    """
    out = {}
    resolve = abs_of or (lambda rel: os.path.join(root, rel))
    for rel in sources:
        p = resolve(rel)
        try:
            st = os.stat(p)
        except OSError:
            continue
        if not os.path.isfile(p):
            continue
        out.setdefault(st.st_size, []).append(p)
    return out


def find_dup(abs_path, size, size_map, root, rel_of=None):
    """返回库里与它内容相同的那个来源（相对路径）；没有则 None。

    rel_of：绝对路径 -> rel 的解析函数（多目录时由 docroots 提供）。
    """
    if size <= 0:                 # 空文件不参与判重，免得把一堆 0 字节互相认成重复
        return None
    twins = size_map.get(size) or []
    if not twins:
        return None
    h = cached_sha(abs_path, size)
    if not h:
        return None
    for t in twins:
        if os.path.abspath(t) == os.path.abspath(abs_path):
            continue
        if cached_sha(t) == h:
            try:
                rel = rel_of(t) if rel_of else os.path.relpath(t, root).replace(os.sep, '/')
                return rel if rel is not None else t
            except (ValueError, TypeError):
                return t
    return None
