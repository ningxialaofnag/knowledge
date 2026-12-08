#!/usr/bin/env python3
"""ONNX Runtime 版 BGE 编码器（CPU，低占用）。

为什么用它：
  * torch 的 CPU 推理在这台 i3-N305 上单块 512 token 约 0.40s；
    ONNX Runtime FP32 约 0.19–0.27s，吞吐提升 1.5–2×。
  * 输出与 SentenceTransformer + CLS pooling **逐位一致**
    （实测 200 条真实 chunk 余弦相似度 min=0.9999999, mean=1.0），
    因此可以和库里已有的 fp32 向量混用，查询侧无需改动。

注意：
  * 必须使用 SentenceTransformer 的 tokenizer，而不是
    transformers.AutoTokenizer —— 两者对本语料的 CJK/生僻字切分不同
    （同一段文本 token 数能差 20%），会导致向量空间不一致。
  * 模型 max_seq_length = 512。
"""
import os
import numpy as np


# ---- 推理设备 ----
# cpu            : 默认，ONNX Runtime CPUExecutionProvider
# openvino-gpu   : 走 intel iGPU（需要 onnxruntime-openvino + render 组权限）
# 实测（2026-12-07，i3-N305 UHD / bge-small-zh，batch=1×128token）：
#   CPU 2 线程 56~64ms，iGPU 19~21ms —— 约 3 倍。
# 注意：GPU 与 CPU 的浮点累加顺序不同，同一段文本的向量会差在小数点后，
# 所以**所有**编码方（入库/查询/mnemon 长期记忆）必须用同一个设备，否则
# 索引向量与查询向量不在同一口径，相似度会整体漂移。
DEVICE = (os.environ.get('RAG_EMBED_DEVICE') or 'cpu').strip().lower()
_GPU_DEVICES = ('gpu', 'openvino-gpu', 'ov-gpu', 'openvino')


def _providers():
    if DEVICE in _GPU_DEVICES:
        return [('OpenVINOExecutionProvider', {'device_type': 'GPU'}),
                'CPUExecutionProvider']
    return ['CPUExecutionProvider']


class OnnxEncoder:
    """与 SentenceTransformer.encode 兼容的最小接口。"""

    def __init__(self, model_dir, onnx_path, threads=4, max_length=512):
        self.model_dir = model_dir
        self.onnx_path = onnx_path
        self.threads = max(1, int(threads))
        self.max_length = int(max_length)
        self._session = None
        self._tokenizer = None
        self._input_names = None

    def _ensure(self):
        if self._session is not None:
            return
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = self.threads
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        want = _providers()
        try:
            self._session = ort.InferenceSession(self.onnx_path, opts, providers=want)
        except Exception as e:      # noqa: BLE001
            print(f'[embed] {want[0]} 不可用，回退 CPU：{str(e)[:160]}', flush=True)
            self._session = ort.InferenceSession(
                self.onnx_path, opts, providers=['CPUExecutionProvider'])
        got = self._session.get_providers()
        want_name = want[0] if isinstance(want[0], str) else want[0][0]
        # 只警告不抛错：OpenVINO EP 创建失败时 ORT 会静默回落到 CPU，
        # 若不检查，会出现「以为在用 GPU、实际在烧 CPU」的假象。
        if want_name not in got:
            print(f'[embed] 设备回退：请求 {want_name}，实际 {got}（检查 render 组/驱动）',
                  flush=True)
        else:
            print(f'[embed] 推理设备: {got[0]}（threads={self.threads}）', flush=True)
        self._input_names = {i.name for i in self._session.get_inputs()}

        # 只为了拿到与线上查询完全一致的 tokenizer（ST 会加载一份模型权重，
        # 约 2s / 150MB，一次性开销；我们不会用它做前向）。
        from sentence_transformers import SentenceTransformer
        st = SentenceTransformer(self.model_dir, device='cpu')
        self._tokenizer = st.tokenizer
        try:
            self.max_length = int(st.max_seq_length)
        except Exception:
            pass
        del st

    def get_sentence_embedding_dimension(self):
        self._ensure()
        return int(self._session.get_outputs()[0].shape[-1])

    def encode(self, sentences, batch_size=16, show_progress_bar=False,
               normalize_embeddings=True, convert_to_numpy=True, **kwargs):
        self._ensure()
        if isinstance(sentences, str):
            sentences = [sentences]
        sentences = list(sentences)
        if not sentences:
            return np.zeros((0, self.get_sentence_embedding_dimension()),
                            dtype=np.float32)

        out = []
        bs = max(1, int(batch_size))
        for start in range(0, len(sentences), bs):
            batch = sentences[start:start + bs]
            enc = self._tokenizer(
                batch, padding=True, truncation=True,
                max_length=self.max_length, return_tensors='np')
            feeds = {}
            for name in ('input_ids', 'attention_mask', 'token_type_ids'):
                if name in self._input_names:
                    feeds[name] = enc[name].astype(np.int64)
            vecs = self._session.run(None, feeds)[0]
            out.append(vecs)
        vecs = np.vstack(out).astype(np.float32, copy=False)
        if normalize_embeddings:
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            vecs = vecs / norms
        return vecs


def make_encoder(model_dir, onnx_path, threads=4):
    """可用则返回 OnnxEncoder，否则返回 None（调用方回退到 torch）。"""
    if not onnx_path or not os.path.exists(onnx_path):
        return None
    try:
        import onnxruntime  # noqa: F401
    except Exception:
        return None
    return OnnxEncoder(model_dir, onnx_path, threads=threads)
