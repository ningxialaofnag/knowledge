# A-10 — third-party antivirus (ClamAV) scan of official 2.0.72 Windows ZIP

- Result: **PASS**
- Version: `2.0.72`; ZIP SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`
- Scope: ClamAV (third-party open-source engine, Cisco Talos signatures) updated from
  the official mirror, then scan of the release ZIP and all extracted files.
- Not covered: commercial antivirus suites, SmartScreen reputation, Windows 10/11 client desktop.

- `environment`: {"os": "Windows-2022Server-10.0.20348-SP0", "win32_ver": ["2022Server", "10.0.20348", "SP0", "Multiprocessor Free"], "machine": "AMD64", "python": "3.12.10 (tags/v3.12.10:0cc8128, Apr  8 2025, 12:21:36) [MSC v.1943 64 bit (AMD64)]", "python_platform": "win-amd64", "runner_os": "Windows", "runner_arch": "X64", "runner_name": "GitHub Actions 1000000516", "user": "runneradmin"}
- `clamscan_path`: C:\ProgramData\Chocolatey\bin\clamscan.EXE
- `freshclam_path`: C:\ProgramData\Chocolatey\bin\freshclam.EXE
- `clamav_version`: ClamAV 1.5.5
- `clamav_dirs`: ["C:\\ProgramData\\Chocolatey\\lib\\clamav\\tools\\clamav-1.5.5.win.x64"]
- `freshclam_conf_exists`: true
- `freshclam_rc`: 0
- `clamav_databases`: [{"path": "C:\\kb-av-db\\bytecode.cvd", "bytes": 281702, "mtime": "2026-12-27 11:54:46"}, {"path": "C:\\kb-av-db\\daily.cvd", "bytes": 23445786, "mtime": "2026-12-27 11:54:40"}, {"path": "C:\\kb-av-db\\main.cvd", "bytes": 89072577, "mtime": "2026-12-27 11:54:43"}]
- `zip_sha256`: a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2
- `zip_bytes`: 54223182
- `scan_zip`: {"infected_files": 0, "scanned_files": 1, "data_scanned": "176.46 MiB", "found_lines": []}
- `extracted_files`: 3990
- `scan_extracted`: {"infected_files": 0, "scanned_files": 3869, "data_scanned": "121.38 MiB", "found_lines": []}

Evidence artifact: `a10-windows-x64-2072-clamav-evidence`.
