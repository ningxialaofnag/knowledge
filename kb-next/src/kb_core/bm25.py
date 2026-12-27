# 由 scripts/extract_kb_core.py 从 rag-stack/bm25_fast.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内存版 BM25 —— 用 numpy 稀疏矩阵替代 rank_bm25.BM25Okapi 的 Python 对象。

为什么重写（实测数据，2026-12-06 本机）：
    14.75 万块 / 4021 万 token
      BM25Okapi：加载 pickle 后 RSS 3583MB，构建后 4131MB
      BM25Fast ：约 700~800MB（CSR 索引 480MB + 元数据）
    差距来自存储方式 —— BM25Okapi 把每个 token 存成 Python str 对象
    （4021 万个，每个 50+ 字节开销），并且 doc_freqs 是 147502 个 dict。
    这里换成 int32 的稀疏矩阵，同样的词频信息，只占 1/5。

为什么能保证检索结果不变：
    严格对齐 rank_bm25.BM25Okapi 的 ATIRE 变体公式：
        idf(t) = ln(N - df + 0.5) - ln(df + 0.5)
        负 idf 统一压到 epsilon * average_idf
        score(q,d) = Σ_t idf(t) * tf*(k1+1) / (tf + k1*(1-b+b*dl/avgdl))
    BM25Okapi.get_scores 对每个查询词遍历全部文档（tf=0 的贡献也是 0），
    这里只遍历该词的非零倒排表，数学上完全等价，还更快。

为什么适合小内存机器（Mac mini 4~8GB）：
    构建时流式处理，不把 4021 万 token 同时留在内存里；索引落盘成 .npy，
    加载就是 mmap 式读取，进程 RSS 不再因文档数线性膨胀。
"""
import json
import os
import time
from array import array

import numpy as np

INDEX_DIR_NAME = 'bm25_fast'
VOCAB = 'vocab.json'
INDICES = 'indices.npy'      # CSC.indices：每个词对应哪些文档
INDPTR = 'indptr.npy'        # CSC.indptr：每个词的倒排表起止
DATA = 'data.npy'            # CSC.data：对应文档里的词频 tf
IDF = 'idf.npy'
DOCLEN = 'doclen.npy'
META = 'meta.json'
STAMP = 'stamp.json'


def _load_mmap_mode():
    """索引数组的读取方式。

    Windows 上被 mmap 的 .npy 仍持有文件映射；下一次重建调用 save() 时
    os.replace() 会因目标文件被映射而 PermissionError。Windows 改为整块读入内存，
    释放文件句柄；POSIX 仍用 mmap 控制常驻内存（S-691）。
    """
    return None if os.name == 'nt' else 'r'


class BM25Fast:
    """与 BM25Okapi 的 get_scores 等价，但内存小、查询快。"""

    def __init__(self, vocab, indices, indptr, data, idf, doclen,
                 k1=1.5, b=0.75):
        self.vocab = vocab
        self.indices = indices
        self.indptr = indptr
        self.data = data
        self.idf = idf
        self.doclen = doclen
        self.k1 = float(k1)
        self.b = float(b)
        self.n_docs = int(len(doclen))
        self.avgdl = float(doclen.mean()) if self.n_docs else 0.0
        # 预先把公式里与查询无关的部分算好：k1*(1-b+b*dl/avgdl)
        if self.n_docs and self.avgdl > 0:
            self._k_norm = self.k1 * (1.0 - self.b + self.b * self.doclen / self.avgdl)
        else:
            self._k_norm = np.zeros(self.n_docs, dtype=np.float32)
        self.corpus_size = self.n_docs

    # ------------------------------------------------------------------ 查询
    def get_scores(self, query):
        """返回长度为 n_docs 的分数数组，语义与 BM25Okapi.get_scores 一致。"""
        scores = np.zeros(self.n_docs, dtype=np.float32)
        if not self.n_docs or self.avgdl <= 0:
            return scores
        # 查询词按出现次数加权（BM25Okapi 对重复词是多次累加）
        qfreq = {}
        for w in query:
            j = self.vocab.get(w)
            if j is not None:
                qfreq[j] = qfreq.get(j, 0) + 1
        if not qfreq:
            return scores
        k1p1 = self.k1 + 1.0
        for j, times in qfreq.items():
            start = int(self.indptr[j])
            end = int(self.indptr[j + 1])
            if start == end:
                continue
            docs = self.indices[start:end]
            tf = self.data[start:end].astype(np.float32, copy=False)
            idf = float(self.idf[j])
            denom = tf + self._k_norm[docs]
            # denom 恒 > 0（tf>0 且 _k_norm>=0），无需除零保护
            scores[docs] += idf * (tf * k1p1 / denom) * times
        return scores

    def __len__(self):
        return self.n_docs


# ---------------------------------------------------------------- 构建
def build(token_docs, meta=None, k1=1.5, b=0.75, epsilon=0.25, progress=None):
    """流式构建。

    token_docs: 可迭代的 token list（每项对应一篇/一块）。**边读边建，不整体持有**，
                内存峰值主要是索引本身（约 480MB / 4000 万 token）。
    meta:       与 token_docs 等长的元数据列表（会原样存盘）
    返回 (BM25Fast, meta)
    """
    vocab = {}
    rows = array('i')      # doc id
    cols = array('i')      # word id
    vals = array('i')      # tf
    doclen = array('i')
    df = array('i')        # 每个词的文档频率，随构建直接累加

    n_docs = 0
    for toks in token_docs:
        # 文档内先本地计数，再批量写，避免逐 token append 的 Python 开销
        local = {}
        for w in toks:
            local[w] = local.get(w, 0) + 1
        for w, c in local.items():
            j = vocab.get(w)
            if j is None:
                j = len(vocab)
                vocab[w] = j
                df.append(0)
            cols.append(j)
            rows.append(n_docs)
            vals.append(c)
        doclen.append(len(toks))
        n_docs += 1
        if progress and n_docs % 20000 == 0:
            progress(n_docs)

    n_words = len(vocab)
    N = max(1, n_docs)
    import scipy.sparse as sp
    # COO -> CSC：CSC 以「词」为列，查询时能 O(posting) 取倒排表
    M = sp.coo_matrix(
        (np.frombuffer(vals, dtype=np.int32),
         (np.frombuffer(rows, dtype=np.int32), np.frombuffer(cols, dtype=np.int32))),
        shape=(n_docs, max(1, n_words))).tocsc()
    del rows, cols, vals
    M.sort_indices()

    indices = M.indices.astype(np.int32, copy=False)
    indptr = M.indptr.astype(np.int64, copy=False)
    data = M.data.astype(np.float32, copy=False)
    del M

    # 文档频率 = 每列非零个数
    df_arr = np.diff(indptr).astype(np.float64)
    # 严格复刻 rank_bm25 的 ATIRE idf + 负值下限
    idf = np.log(N - df_arr + 0.5) - np.log(df_arr + 0.5)
    idf_sum = float(idf.sum())
    avg_idf = idf_sum / max(1, len(idf))
    neg = idf < 0
    if neg.any():
        idf[neg] = epsilon * avg_idf

    doclen_arr = np.frombuffer(doclen, dtype=np.int32).astype(np.float32)
    bm = BM25Fast(vocab, indices, indptr, data, idf.astype(np.float32),
                  doclen_arr, k1=k1, b=b)
    return bm, (meta if meta is not None else [])


# ---------------------------------------------------------------- 存取
def index_dir(data_dir):
    return os.path.join(data_dir, INDEX_DIR_NAME)


def save(bm, meta, data_dir):
    d = index_dir(data_dir)
    os.makedirs(d, exist_ok=True)
    # 先写临时文件再逐个 os.replace —— 旧的 .npy 是被 mmap 着的，直接以 'wb' 打开
    # 会把正在被搜索线程读的 inode 截断（读到 0 字节，检索静默变空）。
    # rename 不动旧 inode，旧索引照常可读到替换完成，最后才由调用方热切换。
    def _put(name, writer):
        tmp = os.path.join(d, name + '.tmp')
        with open(tmp, 'wb') as f:
            writer(f)
        os.replace(tmp, os.path.join(d, name))

    _put(INDICES, lambda f: np.save(f, bm.indices))
    _put(INDPTR, lambda f: np.save(f, bm.indptr))
    _put(DATA, lambda f: np.save(f, bm.data))
    _put(IDF, lambda f: np.save(f, bm.idf))
    _put(DOCLEN, lambda f: np.save(f, bm.doclen))

    def _json(name, obj):
        tmp = os.path.join(d, name + '.tmp')
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(d, name))

    _json(VOCAB, bm.vocab)
    _json(META, {'n': bm.n_docs, 'k1': bm.k1, 'b': bm.b, 'meta': meta})
    _json(STAMP, {'built_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                  'n_docs': bm.n_docs, 'n_words': len(bm.vocab)})


def load(data_dir):
    """加载索引；不存在或损坏返回 (None, None)。"""
    d = index_dir(data_dir)
    try:
        mode = _load_mmap_mode()
        idx = np.load(os.path.join(d, INDICES), mmap_mode=mode)
        ptr = np.load(os.path.join(d, INDPTR), mmap_mode=mode)
        dat = np.load(os.path.join(d, DATA), mmap_mode=mode)
        idf = np.load(os.path.join(d, IDF))
        dl = np.load(os.path.join(d, DOCLEN))
        with open(os.path.join(d, VOCAB), encoding='utf-8') as f:
            vocab = json.load(f)
        with open(os.path.join(d, META), encoding='utf-8') as f:
            m = json.load(f)
        bm = BM25Fast(vocab, idx, ptr, dat, idf, dl,
                      k1=m.get('k1', 1.5), b=m.get('b', 0.75))
        return bm, m.get('meta') or []
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        return None, None


def exists(data_dir):
    d = index_dir(data_dir)
    return all(os.path.exists(os.path.join(d, x))
               for x in (INDICES, INDPTR, DATA, IDF, DOCLEN, VOCAB, META))


def size_mb(data_dir):
    d = index_dir(data_dir)
    total = 0
    try:
        for fn in os.listdir(d):
            total += os.path.getsize(os.path.join(d, fn))
    except OSError:
        return 0
    return round(total / 1048576.0, 1)


if __name__ == '__main__':
    import sys

    from kb_core import config
    print('索引目录:', index_dir(config.KB_DATA_ROOT))
    print('已存在:', exists(config.KB_DATA_ROOT), '体积:', size_mb(config.KB_DATA_ROOT), 'MB')
    bm, meta = load(config.KB_DATA_ROOT)
    if bm is None:
        print('没有可用索引')
        raise SystemExit(1)
    print(f'加载完成: {len(bm)} 块, 词表 {len(bm.vocab)}')
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(f'峰值 RSS: {rss:.0f}MB')
    q = sys.argv[1] if len(sys.argv) > 1 else '智能电厂 规范'
    import re
    toks = [w for w in re.split(r'\s+', q) if w]
    t0 = time.time()
    s = bm.get_scores(toks)
    print(f'查询 {q!r}: {time.time()-t0:.3f}s, 非零 {int((s>0).sum())}, top={int(s.argmax())}')
