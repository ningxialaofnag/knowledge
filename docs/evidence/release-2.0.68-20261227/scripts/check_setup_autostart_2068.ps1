[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$orig=(Get-ChildItem -LiteralPath 'C:\kb60' -Directory | Select-Object -First 1).FullName
$py=Join-Path $orig 'runtime\venv\Scripts\python.exe'
$env:PYTHONUTF8='1'; $env:PYTHONIOENCODING='utf-8'
$data=Join-Path $orig 'data'
$before=if(Test-Path -LiteralPath $data){(Get-Item -LiteralPath $data).LastWriteTimeUtc.Ticks}else{0}
$ErrorActionPreference='Continue'
Write-Output '--- autostart --status ---'
& $py (Join-Path $orig 'windows\autostart.py') --status 2>&1 | ForEach-Object { Write-Output $_ }
Write-Output ("AUTOSTART_RC=" + $LASTEXITCODE)
Write-Output '--- setup --check ---'
& $py (Join-Path $orig 'windows\setup.py') --check 2>&1 | ForEach-Object { Write-Output $_ }
Write-Output ("SETUP_CHECK_RC=" + $LASTEXITCODE)
$after=if(Test-Path -LiteralPath $data){(Get-Item -LiteralPath $data).LastWriteTimeUtc.Ticks}else{0}
Write-Output ("DATA_MTIME_UNCHANGED=" + ($before -eq $after) + " data_exists=" + (Test-Path -LiteralPath $data))
