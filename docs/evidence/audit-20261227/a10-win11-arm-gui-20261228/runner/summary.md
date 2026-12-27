# A-10 — Windows 11 ARM64 client desktop WebView2 shell (official 2.0.72)

- Result: **PASS**
- Runner: `Windows` / `ARM64` — `GitHub Actions 1000000524`
- Version: `2.0.72`
- Platform: Windows 11 Enterprise ARM64 client desktop, x64 emulation (Prism) with AVX/AVX2.
- Scope: release ZIP fresh install, real windows/kbshell.py pywebview+Edge WebView2 window,
  native window + CDP-rendered UI, navigation clicks, second-instance behavior, WM_CLOSE → services stop.
- Test instrumentation: kbshell launched through a test-only wrapper that sets pywebview
  REMOTE_DEBUGGING_PORT on a free port; no product source or user config changed.
- Not covered: Windows 10 client, Windows 11 x64 native client desktop, native ARM64, 32-bit,
  commercial antivirus / SmartScreen reputation.

- `desktop`: {"user": "runnervm6bgbx\\runneradmin", "user_interactive": true, "powershell_session": 2, "explorer": "7540/s2", "screen": "1024x768", "qwinsta": "SESSIONNAME               USERNAME                 ID  STATE   TYPE        DEVICE \r\n services                                            0  Disc                        \r\n>console                   runneradmin               2  Active                      \r\n 31c5ce94259d4006a9e4                            65536  Listen                      \r\n rdp-tcp                                         65537  Listen", "webview2": "C:\\Program Files (x86)\\Microsoft\\EdgeWebView\\Application|159.0.4402.55;C:\\Program Files (x86)\\Microsoft\\EdgeWebView\\Application|PlatformExperiencesHelper;C:\\Program Files (x86)\\Microsoft\\EdgeWebView\\Application|SetupMetrics"}
- `shell_check_rc`: 0
- `shell_check_ok`: true
- `cdp_port`: 54450
- `shell_pid`: 9112
- `shell_process_tree`: [1276, 2420, 2840, 3464, 4328, 4640, 4984, 5148, 5640, 5676, 6220, 6248, 6372, 6520, 6704, 7220, 7440, 8360, 8696, 8832, 9000, 9032, 9112, 10560]
- `cdp_window_ready_s`: 45.9
- `cdp_available`: true
- `cdp_target`: {"url": "http://127.0.0.1:8765/?page=agent", "title": "知识中枢"}
- `native_window`: {"hwnd": 131850, "title": "知识中枢", "class": "WindowsForms10.Window.8.app.0.aec740_r18_ad1", "pid": 5148, "visible": true, "rect": [26, 26, 1070, 814]}
- `shell_window_ready_s`: 100.2
- `desktop_screenshot_bytes`: 118895
- `page`: {"title": "知识中枢", "url": "http://127.0.0.1:8765/?page=agent", "ready_state": "complete", "body_len": 53, "body_has_version": false, "viewport": {"w": 1028, "h": 749, "outerW": 1028, "outerH": 749, "dpr": 1}}
- `sidebar_width_px`: 76
- `collapsed_sidebar`: true
- `nav_count`: 10
- `nav_items`: [["agent", ""], ["dash", ""], ["search", ""], ["docs", ""], ["wiki", ""], ["nebula", ""], ["conv", ""], ["eval", ""], ["settings", ""], ["env", "运行环境缺"]]
- `cdp_screenshot_bytes`: 160891
- `navigation`: [{"page": "agent", "url": "http://127.0.0.1:8765/?page=agent", "body_len": 53, "click_error": null}, {"page": "dash", "url": "http://127.0.0.1:8765/?page=agent", "body_len": 689, "click_error": null}, {"page": "search", "url": "http://127.0.0.1:8765/?page=agent", "body_len": 271, "click_error": null}, {"page": "docs", "url": "http://127.0.0.1:8765/?page=agent", "body_len": 52, "click_error": null}, {"page": "wiki", "url": "http://127.0.0.1:8765/?page=agent", "body_len": 875, "click_error": null}, {"page": "nebula", "url": "http://127.0.0.1:8765/?page=agent", "body_len": 52, "click_error": null}, {"page": "conv", "url": "http://127.0.0.1:8765/?page=agent", "body_len": 258, "click_error": null}, {"page": "eval", "url": "http://127.0.0.1:8765/?page=agent", "body_len": 498, "click_error": null}, {"page": "settings", "url": "http://127.0.0.1:8765/?page=agent", "body_len": 563, "click_error": null}, {"page": "env", "url": "http://127.0.0.1:8765/env", "body_len": 702, "click_error": null}]
- `console_messages`: 0
- `console_exceptions`: 0
- `ports`: {"http": 8765, "legacy": 8770, "api": 8766, "agent": 8771}
- `health_while_shell_open`: {"api": 200, "app": 200, "agent": 200, "gateway": 200}
- `about_version`: 2.0.72
- `kbctl_status_open_rc`: 0
- `second_instance_rc`: 0
- `windows_after_second_instance`: 1
- `first_shell_alive_after_second`: true
- `shell_exit_rc`: 0
- `shell_exit_s`: 1.7
- `ports_open_after_close`: {"http": false, "legacy": false, "api": false, "agent": false}
- `services_stopped_s`: 8.0
- `shell_log_path`: D:\a\_temp\kb-a10-win11arm-gui-2.0.72\kb-root\日志\shell.log
- `shell_log_bytes`: 506
- `shell_log_problem_lines`: []

## Release install checks (reused from the Windows 11 ARM64 verify script)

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
- `postcheck_model`: {"onnx": "D:\\a\\_temp\\kb-a10-win11arm-gui-2.0.72\\app\\知识中枢-2.0.72\\runtime\\models\\onnx\\bge-small-zh-v1.5.onnx", "tokenizer": "D:\\a\\_temp\\kb-a10-win11arm-gui-2.0.72\\app\\知识中枢-2.0.72\\runtime\\models\\models\\AI-ModelScope--bge-small-zh-v1.5\\snapshots\\master\\tokenizer.json", "onnx_ok": true, "tokenizer_ok": true, "ok": true}
- `runtime_python_exists`: true

Evidence artifact: `a10-win11-arm-gui-2072-evidence`.
