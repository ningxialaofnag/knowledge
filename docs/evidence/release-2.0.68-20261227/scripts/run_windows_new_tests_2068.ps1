[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$ErrorActionPreference='Continue'
$orig=(Get-ChildItem -LiteralPath 'C:\kb60' -Directory | Select-Object -First 1).FullName
Set-Location (Join-Path $orig 'kb-next')
$env:PYTHONUTF8='1'; $env:PYTHONIOENCODING='utf-8'
& (Join-Path $orig 'runtime\agent-venv\Scripts\python.exe') -m pytest -q tests/product/test_step12b_projection_data_root.py tests/product/test_windows_uninstall_no_setup_s706.py 2>&1 | ForEach-Object { Write-Output $_ }
Write-Output ("PYTEST_RC=" + $LASTEXITCODE)
