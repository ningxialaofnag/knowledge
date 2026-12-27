"""S-691：Windows 不能把 BM25 索引 mmap 着，否则下一次重建无法替换文件。"""
from __future__ import annotations

import os
import types

import numpy as np

from kb_core import bm25


def _build_and_save(tmp_path):
    bm, meta = bm25.build(
        [['甲', '乙'], ['乙'], ['丙', '甲']],
        meta=[{'id': 'a'}, {'id': 'b'}, {'id': 'c'}],
    )
    bm25.save(bm, meta, str(tmp_path))
    return bm, meta


def test_windows_load_uses_in_memory_arrays_and_can_be_replaced(
        monkeypatch, tmp_path):
    original, _meta = _build_and_save(tmp_path)
    # 在 POSIX 上模拟 Windows 分支：旧实现固定 mmap_mode='r' 会返回 np.memmap。
    with monkeypatch.context() as m:
        m.setattr(bm25, 'os', types.SimpleNamespace(name='nt', path=os.path))
        loaded, meta = bm25.load(str(tmp_path))
    assert loaded is not None
    for array in (loaded.indices, loaded.indptr, loaded.data):
        assert not isinstance(array, np.memmap)
        assert isinstance(array, np.ndarray)
    assert loaded.get_scores(['甲']).tolist() == original.get_scores(['甲']).tolist()
    # 同一目录再保存一次，等价于子进程重建后覆盖旧索引；Windows 上旧映射会拒绝替换。
    bm25.save(loaded, meta, str(tmp_path))
    again, _ = bm25.load(str(tmp_path))
    assert again is not None
    assert again.get_scores(['甲']).tolist() == original.get_scores(['甲']).tolist()
