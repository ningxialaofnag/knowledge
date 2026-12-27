[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$ErrorActionPreference='Continue'
$env:PYTHONUTF8='1'; $env:PYTHONIOENCODING='utf-8'
$orig=(Get-ChildItem -LiteralPath 'C:\kb60' -Directory | Select-Object -First 1).FullName
& (Join-Path $orig 'runtime\venv\Scripts\python.exe') (Join-Path $orig 'windows\kbctl.py') status 2>&1 | ForEach-Object { Write-Output $_ }
Write-Output ("KBCTL_RC=" + $LASTEXITCODE)
Get-NetTCPConnection -State Listen -LocalPort 8766,8767,8770,8771 -ErrorAction SilentlyContinue | Select-Object LocalAddress,LocalPort,OwningProcess | Format-Table -AutoSize | Out-String | Write-Output
foreach($p in @(8766,8767,8770,8771)){ try { $r=Invoke-WebRequest -UseBasicParsing -Uri ("http://127.0.0.1:$p/health") -TimeoutSec 6; Write-Output ("HTTP_" + $p + "=" + $r.StatusCode) } catch { try { $r=Invoke-WebRequest -UseBasicParsing -Uri ("http://127.0.0.1:$p/") -TimeoutSec 6; Write-Output ("HTTP_" + $p + "=" + $r.StatusCode) } catch { Write-Output ("HTTP_" + $p + "=ERR") } } }
Get-Process python,pythonw -ErrorAction SilentlyContinue | Select-Object Id,ProcessName,MainWindowHandle,MainWindowTitle | Format-Table -AutoSize | Out-String | Write-Output
