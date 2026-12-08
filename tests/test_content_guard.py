#!/usr/bin/env python3
"""tests/test_content_guard.py — 入库前「同内容已入库」守卫。

背景（2026-12-07）：入库判重只看路径，同一本书换个名字/换个目录就认不出来，
整本重跑 OCR（522 页约两小时）。夜里 44% 的算力就花在这种重复上。

这一组钉四件事：
  1. 同名同大小但内容不同 → **不能**判成重复（改过一版又重新导出的情况）；
  2. 内容相同、名字不同 → 判成重复，并且指回库里那一份；
  3. 大小唯一 → 连读盘都不读（用「不可读文件」证明它没被打开）；
  4. 文件改了（mtime 变）→ 缓存键失效，不会拿旧哈希误判。

跑法：./venv/bin/python tests/test_content_guard.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import content_guard as cg  # noqa: E402


def mk(root, rel, data):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f:
        f.write(data)
    return p


def setup():
    root = tempfile.mkdtemp(prefix='cg-')
    cg.CACHE_PATH = os.path.join(root, '.cache.json')
    cg._CACHE = {}
    return root


def main():
    root = setup()
    bad = 0
    try:
        # 库里的两份：一份真 PDF、一份同名同大小但内容不同
        a = mk(root, '项目/书/哲学导论.pdf', b'A' * 4096)
        same_size_other = mk(root, '项目/书/另一份.pdf', b'B' * 4096)
        sources = ['项目/书/哲学导论.pdf', '项目/书/另一份.pdf']
        smap = cg.indexed_sizes(root, sources)

        # 1) 同名同大小、内容不同 → 不是重复
        cand = mk(root, '临时/哲学导论.pdf', b'C' * 4096)
        twin = cg.find_dup(cand, 4096, smap, root)
        if twin is not None:
            bad += 1
            print('  ✗ 同名同大小但内容不同，被误判成重复: %s' % twin)
        else:
            print('  · 同名同大小不同内容 → 不判重')

        # 2) 内容相同、名字不同 → 判重并指回库里那份
        cand2 = mk(root, '临时/哲学导论-副本.pdf', b'A' * 4096)
        twin = cg.find_dup(cand2, 4096, smap, root)
        if twin != '项目/书/哲学导论.pdf':
            bad += 1
            print('  ✗ 内容相同没认出来: %r' % twin)
        else:
            print('  · 内容相同换名字 → 认成 %s' % twin)

        # 3) 大小唯一 → 完全不读盘（把候选换成不可读文件也不会抛错）
        smap2 = cg.indexed_sizes(root, ['项目/书/哲学导论.pdf'])
        weird = mk(root, '临时/大小唯一.bin', b'C' * 7)
        os.chmod(weird, 0o000)
        try:
            twin = cg.find_dup(weird, 7, smap2, root)
            ok = twin is None
        except PermissionError:
            ok = False
        finally:
            os.chmod(weird, 0o600)
        if not ok:
            bad += 1
            print('  ✗ 大小唯一的文件还是被读盘了')
        else:
            print('  · 大小唯一 → 不读盘')

        # 4) 文件改了 → 旧哈希不许复用
        h1 = cg.cached_sha(a)
        with open(a, 'wb') as f:
            f.write(b'A' * 4095 + b'Z')
        st = os.stat(a)
        os.utime(a, ns=(st.st_atime_ns, st.st_mtime_ns + 1000000))
        h2 = cg.cached_sha(a)
        if h1 == h2:
            bad += 1
            print('  ✗ 文件改了还复用旧哈希')
        else:
            print('  · 改过的文件重新算哈希')

        # 5) 空文件不参与判重
        e1 = mk(root, '项目/空1.docx', b'')
        e2 = mk(root, '临时/空2.docx', b'')
        smap3 = cg.indexed_sizes(root, ['项目/空1.docx'])
        if cg.find_dup(e2, 0, smap3, root) is not None:
            bad += 1
            print('  ✗ 0 字节文件被判成重复')
        else:
            print('  · 0 字节不参与判重')

        cg.flush_cache()
        if not os.path.exists(cg.CACHE_PATH):
            bad += 1
            print('  ✗ 缓存没落盘')
        else:
            print('  · 缓存可落盘复用')
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print()
    if bad:
        print('%d 项失败' % bad)
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
