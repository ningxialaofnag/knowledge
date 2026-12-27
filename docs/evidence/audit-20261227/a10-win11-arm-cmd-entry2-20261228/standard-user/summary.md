# A-10 Windows 11 ARM64 client desktop official .cmd entry verification

- version: 2.0.72
- success: True
- elapsed_s: 861.0
- errors: []

## Checks

- environment_checks: {"os_caption": "Microsoft Windows 11 Enterprise", "os_version": "10.0.26200 build 26200 (25H2)", "os_architecture": "ARM 64-bit Processor", "os_installation_type": "Client", "os_processor": "Cobalt 200 / 4 cores", "wow64": {}, "session_id": 2, "avx": true, "avx2": true, "user": "kbci", "is_admin": false, "expected_standard_user": true, "zip_sha256": "a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2", "zip_bytes": 54223182}
- release_root: 知识中枢-2.0.72
- precheck_ok: false
- precheck_python_platform: win-amd64
- precheck_python_problem: 
- py_launcher_probe_rc: 1
- py_launcher_probe: 
- python_probe_rc: 0
- python_probe: C:\kbci-a10\python\python.exe
3.12.10 (tags/v3.12.10:0cc8128, Apr  8 2025, 12:21:36) [MSC v.1943 64 bit (AMD64)]
win-amd64
- path_head: C:\kbci-a10\shim;C:\kbci-a10\python;C:\aliyun-cli;C:\vcpkg;C:\tools\zstd;C:\Program Files (x86)\NSIS\;C:\Program Files\Mercurial\;C:\hostedtoolcache\windows\stack\3.11.1\x64;C:\mingw64\bin;C:\Program Files\dotnet;C:\Program Files\MySQL\MySQL Server 8.4\bin;C:\Program Files (x86)\R\R-4.6.2\bin\x64;C:\SeleniumWebDrivers\GeckoDriver;C:\SeleniumWebDrivers\EdgeDriver\;C:\SeleniumWebDrivers\ChromeDriver
- interpreter_branch: python
- install_cmd_exists: true
- install_cmd_rc: 0
- install_cmd_elapsed_s: 765.9
- install_cmd_reported_done: true
- postcheck_ok: true
- postcheck_steps: {"root": true, "venv": true, "agent_venv": true, "base_deps": true, "ocr": true, "agent_deps": true, "models": true}
- postcheck_python_platform: win-amd64
- postcheck_python_problem: 
- postcheck_onnxruntime_problem: 
- postcheck_ocr_problem: 
- runtime_python_exists: true
- pointer_path: C:\Users\kbci\AppData\Roaming\知识中枢\知识存储位置.txt
- pointer_before_exists: true
- pointer_after_install_exists: true
- pointer_after_install_points_to_root: true
- start_cmd_rc: 0
- start_cmd_output: 
- kbshell_pids: [1860, 7460]
- shell_window_count: 1
- shell_window: {"hwnd": 131848, "title": "知识中枢", "class": "WindowsForms10.Window.8.app.0.aec740_r18_ad1", "pid": 7460, "visible": true, "rect": [26, 26, 1070, 814]}
- api_health: {"chunks": 0, "copyright": "© 2026 方志宁 · 知识中枢", "docs": 0, "edges": 0, "index_sources": 0, "mobile": "", "nodes": 0, "owner": "方志宁", "rss_mb": null, "service": "rag-stack", "stats_age_s": 7.0, "status": "ok", "time": "2026-12-27 12:43:24", "uptime_s": 42.2, "version": "2.0.72", "wechat": ""}
- about_version: 2.0.72
- about_ok: true
- ports_open_with_shell: {"8765": true, "8766": true, "8770": true, "8771": true}
- ports_open_after_close: {"8765": false, "8766": false, "8770": false, "8771": false}
- kbshell_pids_after_close: []
- shell_close_to_all_gone_s: 10.2
- work_dir_removed: false
- pointer_cleanup_done: true
