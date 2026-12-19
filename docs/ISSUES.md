# kb-next 问题台账

> 全局台账在旧仓库 `rag-stack/docs/ISSUES.md`；本文件登记 kb-next 施工期问题，编号与全局台账一致。

## 第 2 步

未发现需要登记的缺陷。第 2 步交付与开发手册 v1.2 一致；`/admin` 不存在、不导入 React 控制台是 v1.2 的明确要求，不是偏差。

## 第 4 步

| 编号 | 现象 | 根因 | 修法 | 状态 |
|---|---|---|---|---|
| S-183 | 第 4 步真实检索在无 torch 的 kb-next venv 走 ONNX 查询编码器时，`wiki_engine.get_model()` 会 `ModuleNotFoundError: embed_onnx`。 | `scripts/extract_kb_core.py` 只改顶层 import；`wiki_engine.py` 两处函数内延迟导入仍是旧名 `from embed_onnx import OnnxEncoder`，抽取后的模块改名为 `kb_core.embedding`。 | 抽取脚本增加 `from embed_onnx` / `import embed_onnx` 重写并重跑；`tests/kb_core/test_import_boundaries.py` 用假编码器走通 `RAG_QUERY_ENCODER=onnx` 分支。 | 已修；`check.sh` 51 passed；真实查询成功加载 ONNX（`docs/evidence/step-4/`）。 |
| S-184 | 真实查询报 `AttributeError: 'tokenizers.Tokenizer' object has no attribute 'enable_truncation'`。 | `pyproject.toml` 只写 `tokenizers>=0.20`，uv 解析到 1.0.0；1.0 移除 `enable_truncation`/`encode_batch`，而 `kb_core/embedding.py` 的无 torch 适配器按 0.x API 写。 | kb-next 依赖钉 `tokenizers>=0.20,<1.0`；`uv lock` 更新到 0.23.3；保留旧系统 tokenizer 口径。 | 已修；`docs/evidence/step-4/smoke.json` 真查询 5 条、BM25 107122 块；`check.sh` 全绿。 |
