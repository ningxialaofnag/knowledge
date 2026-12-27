# A-10 — MOTW/SmartScreen and 32-bit refusal probe (official 2.0.72 Windows ZIP)

- Result: **PASS**
- Runner: `Windows` / `ARM64` — `GitHub Actions 1000000522`
- Version: `2.0.72`; ZIP SHA-256: `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`
- Scope: (1) Mark-of-the-Web (Zone.Identifier, ZoneId=3) on the two user-facing
  `.cmd` entry points of the official ZIP, launched via ShellExecute;
  (2) the installer precheck with the official 32-bit embeddable Python 3.12.10.
- Platform: Windows 11 Enterprise ARM64 client desktop, x64 emulation (Prism).
- Not covered: Windows 10, Windows 11 x64 native client, commercial antivirus/SmartScreen reputation.

- `os_caption`: Microsoft Windows 11 Enterprise
- `os_version`: 10.0.26200 build 26200 (25H2)
- `os_architecture`: ARM 64-bit Processor
- `os_installation_type`: Client
- `python`: 3.12.10 win-amd64 64-bit
- `user`: runneradmin
- `is_admin`: true
- `session_id`: 2
- `desktop`: {"user": "runnervm6bgbx\\runneradmin", "user_interactive": true, "powershell_session": 2, "explorer": "7676/s2", "screen": "1024x768", "qwinsta": "SESSIONNAME               USERNAME                 ID  STATE   TYPE        DEVICE \r\n services                                            0  Disc                        \r\n>console                   runneradmin               2  Active                      \r\n 31c5ce94259d4006a9e4                            65536  Listen                      \r\n rdp-tcp                                         65537  Listen"}
- `zip`: {"bytes": 54223182, "sha256": "a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2"}
- `release_root`: 知识中枢-2.0.72
- `python32_interpreter`: {"version": "3.12.10", "bits": 32, "platform": "win32", "machine": "ARM64"}
- `python32_precheck`: {"rc": 1, "ok": false, "python": "3.12.10", "python_bits": 32, "python_platform": "win32", "python_problem": "Windows 安装器需要 64 位 Python 3.12（当前是 32 位）。请安装 64 位（x64）版本后重开。"}
- `python32_refusal`: {"rc": 1, "ok": false, "python": "3.12.10", "python_bits": 32, "python_platform": "win32", "python_problem": "Windows 安装器需要 64 位 Python 3.12（当前是 32 位）。请安装 64 位（x64）版本后重开。"}
- `system_settings`: {"hkcu_apphost": null, "hklm_explorer": {"SmartScreenEnabled": null}, "hklm_policy": null, "hkcu_policy": null, "hkcu_attachments": null, "hklm_attachments": {"SaveZoneInformation": null, "HideZoneInfoOnProperties": null}, "mp_enable_smartscreen": null, "mp_shell_smartscreen_level": null, "antivirus_enabled": true, "realtime_enabled": true}
- `motw_control`: {"plain_dialog": false, "plain_ran": true, "motw_dialog": true, "motw_marker_before_dismiss": false, "motw_marker_after_dismiss": false, "motw_ran_after_dismiss": false}
- `entry_points`: {"安装知识中枢.cmd": {"zone_identifier": "[ZoneTransfer]\nZoneId=3\n", "dialog": "Open File - Security Warning", "dialog_class": "#32770", "dismissed": true, "start_error": "OSError: [WinError 1223] The operation was canceled by the user: 'D:\\\\a\\\\_temp\\\\kb-a10-smartscreen-2.0.72\\\\app\\\\知识中枢-2.0.72\\\\windows\\\\安装知识中枢.cmd'", "spawned_processes_killed": []}, "启动知识中枢.cmd": {"zone_identifier": "[ZoneTransfer]\nZoneId=3\n", "dialog": "Open File - Security Warning", "dialog_class": "#32770", "dismissed": true, "start_error": "OSError: [WinError 1223] The operation was canceled by the user: 'D:\\\\a\\\\_temp\\\\kb-a10-smartscreen-2.0.72\\\\app\\\\知识中枢-2.0.72\\\\windows\\\\启动知识中枢.cmd'", "spawned_processes_killed": []}}
- `install_started_after_probe`: false
- `motw_prompt_mechanism_observed`: true

Evidence artifact: `a10-win11-arm-smartscreen-2072-evidence`.
