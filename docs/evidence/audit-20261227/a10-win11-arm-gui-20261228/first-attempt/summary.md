# A-10 — Windows 11 ARM64 client desktop WebView2 shell (official 2.0.72)

- Result: **FAIL**
- Runner: `Windows` / `ARM64` — `GitHub Actions 1000000523`
- Version: `2.0.72`
- Platform: Windows 11 Enterprise ARM64 client desktop, x64 emulation (Prism) with AVX/AVX2.
- Scope: release ZIP fresh install, real windows/kbshell.py pywebview+Edge WebView2 window,
  native window + CDP-rendered UI, navigation clicks, second-instance behavior, WM_CLOSE → services stop.
- Not covered: Windows 10 client, Windows 11 x64 native client desktop, native ARM64, 32-bit,
  commercial antivirus / SmartScreen reputation.

- `desktop`: {"user": "runnervm6bgbx\\runneradmin", "user_interactive": true, "powershell_session": 2, "explorer": "7720/s2", "screen": "1024x768", "qwinsta": "SESSIONNAME               USERNAME                 ID  STATE   TYPE        DEVICE \r\n services                                            0  Disc                        \r\n>console                   runneradmin               2  Active                      \r\n 31c5ce94259d4006a9e4                            65536  Listen                      \r\n rdp-tcp                                         65537  Listen", "webview2": "C:\\Program Files (x86)\\Microsoft\\EdgeWebView\\Application|159.0.4402.55;C:\\Program Files (x86)\\Microsoft\\EdgeWebView\\Application|PlatformExperiencesHelper;C:\\Program Files (x86)\\Microsoft\\EdgeWebView\\Application|SetupMetrics"}
- `shell_check_rc`: 0
- `shell_check_ok`: true
- `shell_pid`: 5152

## Errors

- RuntimeError: WebView2 CDP target did not appear: URLError: <urlopen error [WinError 10061] No connection could be made because the target machine actively refused it>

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
