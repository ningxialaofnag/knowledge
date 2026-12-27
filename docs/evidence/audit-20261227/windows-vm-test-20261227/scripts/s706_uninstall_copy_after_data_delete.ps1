$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$orig=(Get-ChildItem -LiteralPath 'C:\kb60' -Directory | Select-Object -First 1).FullName
$base=Join-Path $env:USERPROFILE 'kb67-uninst-test'
$dest=(Get-ChildItem -LiteralPath $base -Directory -ErrorAction SilentlyContinue | Select-Object -First 1)
if(-not $dest){ throw 'test copy not found' }
if(-not $dest.FullName.StartsWith($base + '\')){ throw 'unsafe copy path' }
Write-Output ("COPY=" + $dest.FullName)
$data=Join-Path $dest.FullName 'data'
Write-Output ("STALE_DATA_PRESENT=" + (Test-Path -LiteralPath $data))
if(Test-Path -LiteralPath $data){ Remove-Item -LiteralPath $data -Recurse -Force }
Write-Output ("STALE_DATA_REMOVED=" + (-not (Test-Path -LiteralPath $data)))
$py=Join-Path $dest.FullName 'runtime\venv\Scripts\python.exe'
$un=Join-Path $dest.FullName 'windows\uninstall.py'
$env:PYTHONUTF8='1'; $env:PYTHONIOENCODING='utf-8'
$ErrorActionPreference='Continue'
$out = & $py $un --yes --remove-program 2>&1
$unc=$LASTEXITCODE
$out | ForEach-Object { Write-Output $_ }
Write-Output ("UNINSTALL_RC=" + $unc)
$sw=[Diagnostics.Stopwatch]::StartNew(); $gone=$false
while($sw.Elapsed.TotalSeconds -lt 90){ if(-not (Test-Path -LiteralPath $dest.FullName)){ $gone=$true; break }; Start-Sleep -Milliseconds 500 }
$sw.Stop()
Write-Output ("DEST_GONE=" + $gone + " WAIT_SECONDS=" + [math]::Round($sw.Elapsed.TotalSeconds,1))
Write-Output ("ORIG_STILL_THERE=" + (Test-Path -LiteralPath $orig))
Write-Output ("ORIG_RUNTIME_THERE=" + (Test-Path -LiteralPath (Join-Path $orig 'runtime\venv\Scripts\python.exe')))
Write-Output ("ROOT_STILL_THERE=" + (Test-Path -LiteralPath 'C:\kb-root60'))
Write-Output ("BASE_REMAIN=" + @(Get-ChildItem -LiteralPath $base -Force -ErrorAction SilentlyContinue).Count)
