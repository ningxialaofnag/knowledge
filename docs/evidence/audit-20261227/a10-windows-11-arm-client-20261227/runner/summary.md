# A-10 — Windows 11 ARM64 client desktop verification of official 2.0.72

- Result: **PASS**
- Runner: `Windows` / `ARM64` — `GitHub Actions 1000000518`
- Version: `2.0.72`; ZIP SHA-256: `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`
- Scope: release install, real PaddleOCR on an image-only PDF, four services, search.
- Platform: Windows 11 Enterprise ARM64 client desktop, x64 emulation (Prism) with AVX/AVX2.
- Not covered: Windows 10, native ARM64, third-party antivirus/SmartScreen, Windows GUI shell.

- `os_caption`: Microsoft Windows 11 Enterprise
- `os_version`: 10.0.26200 build 26200 (25H2)
- `os_architecture`: ARM 64-bit Processor
- `os_installation_type`: Client
- `os_processor`: Cobalt 100 / 4 cores
- `wow64`: {}
- `session_id`: 2
- `avx`: true
- `avx2`: true
- `user`: runneradmin
- `is_admin`: true
- `zip_sha256`: a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2
- `zip_bytes`: 54223182
- `release_root`: 知识中枢-2.0.72
- `precheck_python`: 3.12.10
- `precheck_python_platform`: win-amd64
- `precheck_python_problem`: 
- `postcheck_ok`: true
- `postcheck_python_platform`: win-amd64
- `postcheck_python_problem`: 
- `postcheck_onnxruntime_problem`: 
- `postcheck_ocr_problem`: 
- `postcheck_steps`: {"root": true, "venv": true, "agent_venv": true, "base_deps": true, "ocr": true, "agent_deps": true, "models": true}
- `postcheck_model`: {"onnx": "D:\\a\\_temp\\kb-a10-win11arm-2.0.72\\app\\知识中枢-2.0.72\\runtime\\models\\onnx\\bge-small-zh-v1.5.onnx", "tokenizer": "D:\\a\\_temp\\kb-a10-win11arm-2.0.72\\app\\知识中枢-2.0.72\\runtime\\models\\models\\AI-ModelScope--bge-small-zh-v1.5\\snapshots\\master\\tokenizer.json", "onnx_ok": true, "tokenizer_ok": true, "ok": true}
- `runtime_python_exists`: true
- `ocr_source_text_len`: 0
- `ocr_source_images`: 1
- `ports`: {"http": 8765, "legacy": 8770, "api": 8766, "agent": 8771}
- `health_all_200`: true
- `about`: {"version": "2.0.72", "commit": "", "ok": true}
- `upload_http`: 200
- `upload_elapsed_s`: 81.8
- `upload_ingested`: 1
- `upload_details`: [{"chunks": 1, "error": null, "file": "ocr-scan-ci.pdf", "ok": true}]
- `about_after_upload`: {"version": "2.0.72", "ok": true}
- `search_evidence`: {"count": 1, "mode": "hybrid", "source": "ocr-scan-ci.pdf", "matched": "向量+关键词", "exact": true, "text_contains_serial": true, "text_excerpt": "KnowledgeHub OCR\nWindows x64 verification\nSerial 20261227"}
- `search_hit`: true
- `stats`: {"docs": 1, "chunks": 1, "index_sources": 1}

Evidence artifact: `a10-windows-11-arm-2072-evidence`.
