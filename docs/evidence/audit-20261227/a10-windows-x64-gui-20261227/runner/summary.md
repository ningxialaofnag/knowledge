# A-10 — Windows x64 WebView2 desktop shell (official 2.0.72)

- Result: **PASS**
- Runner: `Windows` / `X64` — `GitHub Actions 1000000511`
- Version: `2.0.72`
- Scope: release ZIP fresh install, real windows/kbshell.py pywebview+Edge WebView2 window,
  native window + CDP-rendered UI, navigation clicks, second-instance behavior, WM_CLOSE → services stop.
- Not covered: Windows 10/11 client desktop, third-party antivirus, native ARM64, 32-bit.

- `desktop`: {"user": "runnervm4wwbs\\runneradmin", "user_interactive": true, "powershell_session": 2, "explorer": "6300/s2", "screen": "1024x768", "qwinsta": "SESSIONNAME       USERNAME                 ID  STATE   TYPE        DEVICE \r\n services                                    0  Disc                        \r\n>console           runneradmin               2  Active                      \r\n 31c5ce94259d4...                        65536  Listen                      \r\n rdp-tcp                                 65537  Listen", "webview2": "131.0.2903.86,SetupMetrics"}
- `shell_check_rc`: 0
- `shell_check_ok`: true
- `shell_pid`: 5300
- `cdp_target`: {"url": "http://127.0.0.1:8765/", "title": "知识中枢"}
- `shell_window_ready_s`: 32.3
- `shell_process_tree`: [944, 1264, 1972, 2088, 3388, 3432, 3484, 4024, 4668, 5300, 5560, 5668, 5708, 5720, 6200, 6400, 6592, 7040, 7060, 7256, 7448, 8132]
- `page`: {"title": "知识中枢", "url": "http://127.0.0.1:8765/?page=agent", "ready_state": "complete", "body_len": 53, "body_has_version": false, "viewport": {"w": 1028, "h": 749, "outerW": 1028, "outerH": 749, "dpr": 1}}
- `sidebar_width_px`: 76
- `collapsed_sidebar`: true
- `nav_count`: 10
- `nav_items`: [["agent", ""], ["dash", ""], ["search", ""], ["docs", ""], ["wiki", ""], ["nebula", ""], ["conv", ""], ["eval", ""], ["settings", ""], ["env", "运行环境缺"]]
- `cdp_screenshot_bytes`: 172749
- `native_window`: {"hwnd": 1114186, "title": "知识中枢", "class": "WindowsForms10.Window.8.app.0.aec740_r20_ad1", "pid": 5720, "visible": true, "rect": [78, 78, 1122, 866]}
- `desktop_screenshot_bytes`: 181280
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
- `shell_exit_s`: 0.8
- `ports_open_after_close`: {"http": false, "legacy": false, "api": false, "agent": false}
- `services_stopped_s`: 8.0
- `shell_log_path`: D:\a\_temp\kb-a10-x64-gui-2.0.72\kb-root\日志\shell.log
- `shell_log_bytes`: 506
- `shell_log_problem_lines`: []

## Release install checks (reused from the x64 verify script)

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
- `postcheck_model`: {"onnx": "D:\\a\\_temp\\kb-a10-x64-gui-2.0.72\\app\\知识中枢-2.0.72\\runtime\\models\\onnx\\bge-small-zh-v1.5.onnx", "tokenizer": "D:\\a\\_temp\\kb-a10-x64-gui-2.0.72\\app\\知识中枢-2.0.72\\runtime\\models\\models\\AI-ModelScope--bge-small-zh-v1.5\\snapshots\\master\\tokenizer.json", "onnx_ok": true, "tokenizer_ok": true, "ok": true}
- `runtime_python_exists`: true

Evidence artifact: `a10-windows-x64-2072-gui-evidence`.
