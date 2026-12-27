$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$orig=(Get-ChildItem -LiteralPath 'C:\kb60' -Directory | Select-Object -First 1).FullName
$dst=Join-Path $orig 'kb-next\src\langbot\pkg\product\settings\legacy_projection.py'
$src='\\Mac\Home\kbwin-2067-gui\legacy_projection.py'
$rootCfg=Get-ChildItem -LiteralPath 'C:\kb-root60' -Directory | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'config\models.json') } | Select-Object -First 1
$cfg=Join-Path $rootCfg.FullName 'config'
Copy-Item -LiteralPath (Join-Path $cfg 'models.json') -Destination (Join-Path $cfg 'models.json.s705bak') -Force
if(Test-Path -LiteralPath (Join-Path $cfg 'system.json')){ Copy-Item -LiteralPath (Join-Path $cfg 'system.json') -Destination (Join-Path $cfg 'system.json.s705bak') -Force }
Write-Output ("BEFORE_HASH=" + (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash.ToLower())
Copy-Item -LiteralPath $src -Destination $dst -Force
Write-Output ("AFTER_HASH=" + (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash.ToLower())
$py=Join-Path $orig 'runtime\venv\Scripts\python.exe'
$env:PYTHONUTF8='1'; $env:PYTHONIOENCODING='utf-8'
& $py (Join-Path $orig 'windows\kbctl.py') restart 2>&1 | ForEach-Object { Write-Output $_ }
Write-Output ("RESTART_RC=" + $LASTEXITCODE)
& $py (Join-Path $orig 'windows\kbctl.py') status 2>&1 | ForEach-Object { Write-Output $_ }
Write-Output ("STATUS_RC=" + $LASTEXITCODE)
