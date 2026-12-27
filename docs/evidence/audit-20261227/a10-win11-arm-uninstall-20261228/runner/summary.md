# A-10 Windows 11 ARM64 client desktop uninstall verification

- version: 2.0.72
- success: True
- elapsed_s: 764.9
- errors: []

## Checks

- environment_checks: {"os_caption": "Microsoft Windows 11 Enterprise", "os_version": "10.0.26200 build 26200 (25H2)", "os_architecture": "ARM 64-bit Processor", "os_installation_type": "Client", "os_processor": "Cobalt 100 / 4 cores", "wow64": {}, "session_id": 2, "avx": true, "avx2": true, "user": "runneradmin", "is_admin": true, "zip_sha256": "a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2", "zip_bytes": 54223182, "release_root": "知识中枢-2.0.72", "precheck_python": "3.12.10", "precheck_python_platform": "win-amd64", "precheck_python_problem": "", "postcheck_ok": true, "postcheck_python_platform": "win-amd64", "postcheck_python_problem": "", "postcheck_onnxruntime_problem": "", "postcheck_ocr_problem": "", "postcheck_steps": {"root": true, "venv": true, "agent_venv": true, "base_deps": true, "ocr": true, "agent_deps": true, "models": true}, "postcheck_model": {"onnx": "D:\\a\\_temp\\kb-a10-win11arm-uninstall-2.0.72\\app\\知识中枢-2.0.72\\runtime\\models\\onnx\\bge-small-zh-v1.5.onnx", "tokenizer": "D:\\a\\_temp\\kb-a10-win11arm-uninstall-2.0.72\\app\\知识中枢-2.0.72\\runtime\\models\\models\\AI-ModelScope--bge-small-zh-v1.5\\snapshots\\master\\tokenizer.json", "onnx_ok": true, "tokenizer_ok": true, "ok": true}, "runtime_python_exists": true}
- pointer_path: C:\Users\runneradmin\AppData\Roaming\知识中枢\知识存储位置.txt
- pointer_before_exists: false
- app_dir: D:\a\_temp\kb-a10-win11arm-uninstall-2.0.72\app\知识中枢-2.0.72
- root_dir: D:\a\_temp\kb-a10-win11arm-uninstall-2.0.72\kb-root
- pointer_after_install_exists: true
- pointer_after_install_points_to_root: true
- root_entries_before: [".knowledgehub-root.json", "卸载保留标记.txt", "原件库", "外部采集", "对话记录", "导出", "收件箱", "整理库", "日志", "知识库位置.txt", "系统数据", "证据保留目录"]
- start_services_rc: 0
- api_health: {"chunks": 0, "copyright": "© 2026 方志宁 · 知识中枢", "docs": 0, "edges": 0, "index_sources": 0, "mobile": "", "nodes": 0, "owner": "方志宁", "rss_mb": null, "service": "rag-stack", "stats_age_s": 29.7, "status": "ok", "time": "2026-12-27 10:28:57", "uptime_s": 34.3, "version": "2.0.72", "wechat": ""}
- about_version: 2.0.72
- about_ok: true
- ports_open_before: {"8765": true, "8766": true, "8770": true, "8771": true}
- autostart_on_rc: 0
- autostart_run_value_before: "D:\a\_temp\kb-a10-win11arm-uninstall-2.0.72\app\知识中枢-2.0.72\runtime\venv\Scripts\pythonw.exe" "D:\a\_temp\kb-a10-win11arm-uninstall-2.0.72\app\知识中枢-2.0.72\windows\kbctl.py" start
- autostart_status_before: 已开启："D:\a\_temp\kb-a10-win11arm-uninstall-2.0.72\app\知识中枢-2.0.72\runtime\venv\Scripts\pythonw.exe" "D:\a\_temp\kb-a10-win11arm-uninstall-2.0.72\app\知识中枢-2.0.72\windows\kbctl.py" start
- uninstall_cmd_exists: true
- uninstall_rc: 0
- uninstall_elapsed_s: 1.0
- uninstall_scheduled_program_removal: true
- uninstall_reported_root_kept: true
- app_dir_removed: true
- app_dir_removed_s: 11.0
- root_dir_exists_after: true
- root_marker_preserved: true
- root_nested_file_preserved: true
- root_entries_after: [".knowledgehub-root.json", "卸载保留标记.txt", "原件库", "外部采集", "对话记录", "导出", "收件箱", "整理库", "日志", "知识库位置.txt", "系统数据", "证据保留目录"]
- pointer_exists_after: true
- pointer_still_points_to_root: true
- autostart_run_value_after: 
- ports_open_after: {"8765": false, "8766": false, "8770": false, "8771": false}
- work_dir_removed: false
- pointer_cleanup_done: true
