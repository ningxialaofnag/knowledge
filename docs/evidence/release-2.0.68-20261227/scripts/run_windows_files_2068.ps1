[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$ErrorActionPreference='Continue'
$orig=(Get-ChildItem -LiteralPath 'C:\kb60' -Directory | Select-Object -First 1).FullName
Set-Location (Join-Path $orig 'kb-next')
$env:PYTHONUTF8='1'; $env:PYTHONIOENCODING='utf-8'
$env:PYTHONPATH=((Join-Path $orig 'kb-next\src') + ';' + (Join-Path $orig 'kb-next\sdk\src') + ';' + $orig)
$files=@(Get-ChildItem -LiteralPath 'tests\product' -Filter 'test_windows*.py' | Sort-Object Name | ForEach-Object { $_.FullName })
Write-Output ("FILES=" + $files.Count)
& (Join-Path $orig 'runtime\agent-venv\Scripts\python.exe') -m pytest -q @files 2>&1 | ForEach-Object { Write-Output $_ }
Write-Output ("PYTEST_RC=" + $LASTEXITCODE)
