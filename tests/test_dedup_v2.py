"""dedup_v2 的判重口径回归。

钉死四条：
  1. 同内容不同名 → 删到一份
  2. 同名同大小但字节不同 → 一份都不许删（历史版本，删了就丢）
  3. ≥5 份且每份 <1MB 的「一表发各单位」→ 全留
  4. 硬链接 → 不动（删了不省空间）
外加：删完把空目录收干净。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dedup_v2 as dv


def make_tree(root, spec):
    for rel, data in spec.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(data)


def test_same_content_different_name(tmp_path=None):
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        make_tree(d, {
            '甲/a.docx': b'hello-2026',
            '乙/完全不同的名字.docx': b'hello-2026',
        })
        dv.ROOT = d
        files, hashes = dv.scan()
        by_rel, dels, kept = dv.build(files, hashes)
        dv.verify(dels, by_rel)
        assert len(dels) == 1, dels
        assert len(kept) == 0
        assert os.path.exists(os.path.join(d, dels[0]['keeper']))


def test_same_name_same_size_different_bytes_untouched():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        # 同名、同大小（8 字节）、内容不同
        make_tree(d, {'甲/x.docx': b'AAAAAAA1', '乙/x.docx': b'AAAAAAA2'})
        dv.ROOT = d
        files, hashes = dv.scan()
        _by_rel, dels, kept = dv.build(files, hashes)
        assert dels == [], dels
        assert kept == []


def test_structural_copies_kept():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        spec = {}
        for i in range(6):        # 6 份、每份 <1MB
            spec['单位%d/附件2申报书.docx' % i] = b'form-template'
        make_tree(d, spec)
        dv.ROOT = d
        files, hashes = dv.scan()
        _by_rel, dels, kept = dv.build(files, hashes)
        assert dels == [], dels
        assert len(kept) == 1 and len(kept[0]['rels']) == 6


def test_fanout_but_big_is_deleted():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        big = b'x' * (2 << 20)    # 2MB > 阈值
        spec = {}
        for i in range(6):
            spec['单位%d/大材料.pdf' % i] = big
        make_tree(d, spec)
        dv.ROOT = d
        files, hashes = dv.scan()
        _by_rel, dels, kept = dv.build(files, hashes)
        assert len(dels) == 5, dels
        assert kept == []


def test_hardlink_not_deleted():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        make_tree(d, {'甲/a.docx': b'same-bytes'})
        os.makedirs(os.path.join(d, '乙'))
        os.link(os.path.join(d, '甲/a.docx'), os.path.join(d, '乙/a.docx'))
        dv.ROOT = d
        files, hashes = dv.scan()
        _by_rel, dels, kept = dv.build(files, hashes)
        assert dels == [], dels


def test_apply_removes_empty_parents():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        make_tree(d, {'留/a.docx': b'body', '空壳/深层/c.docx': b'body'})
        dv.ROOT = d
        files, hashes = dv.scan()
        _by_rel, dels, kept = dv.build(files, hashes)
        dv.verify(dels, by_rel=dv.build(files, hashes)[0])
        dv.BASE = d                      # 台账写到临时目录里
        trash = dv.apply(dels)
        assert os.path.isdir(os.path.join(d, '留'))
        assert not os.path.exists(os.path.join(d, '空壳')), '空壳目录该被清掉'
        man = json.load(open(os.path.join(trash, 'manifest.json')))
        assert man['deleted'] == 1


if __name__ == '__main__':
    for fn in (test_same_content_different_name, test_same_name_same_size_different_bytes_untouched,
               test_structural_copies_kept, test_fanout_but_big_is_deleted,
               test_hardlink_not_deleted, test_apply_removes_empty_parents):
        fn()
        print('ok', fn.__name__)
    print('all passed')
