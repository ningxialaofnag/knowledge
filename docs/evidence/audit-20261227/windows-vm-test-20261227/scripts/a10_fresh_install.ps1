$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$base=Join-Path $env:USERPROFILE 'kb67-fresh-test'
$src=Join-Path $base 'src'; $root=Join-Path $base 'root'; $localzip=Join-Path $base 'kb2067.zip'
$zip='\\Mac\Home\kbwin-2067-gui\kb2067.zip'
Write-Output ("BASE=" + $base)
Write-Output '[1] prepare clean test dirs and local zip copy'
if (Test-Path -LiteralPath $base) { Remove-Item -LiteralPath $base -Recurse -Force }
New-Item -ItemType Directory -Path $base -Force | Out-Null
$sw=[Diagnostics.Stopwatch]::StartNew(); Copy-Item -LiteralPath $zip -Destination $localzip -Force; $sw.Stop()
Write-Output ("COPY_SECONDS=" + [math]::Round($sw.Elapsed.TotalSeconds,1))
Write-Output ("ZIP_BYTES=" + (Get-Item -LiteralPath $localzip).Length)
$sha=(Get-FileHash -LiteralPath $localzip -Algorithm SHA256).Hash.ToLower()
Write-Output ("ZIP_SHA256=" + $sha)
New-Item -ItemType Directory -Path $src -Force | Out-Null
Write-Output '[2] Expand-Archive'
$sw.Restart(); Expand-Archive -LiteralPath $localzip -DestinationPath $src -Force; $sw.Stop()
Write-Output ("EXTRACT_SECONDS=" + [math]::Round($sw.Elapsed.TotalSeconds,1))
$app=(Get-ChildItem -LiteralPath $src -Directory | Select-Object -First 1).FullName
Write-Output ("APP=" + $app)
Write-Output ("SETUP_EXISTS=" + (Test-Path -LiteralPath (Join-Path $app 'windows\setup.py')))
Write-Output ("EVIDENCE_PRESENT=" + (Test-Path -LiteralPath (Join-Path $app 'docs\evidence')))
$env:PYTHONUTF8='1'; $env:PYTHONIOENCODING='utf-8'; $env:KB_WINDOWS_SETUP_NO_BROWSER='1'
Write-Output '[3] run installer (expected refusal: no AVX)'
$out = & py -3.12 (Join-Path $app 'windows\setup.py') --root $root --yes --no-start --no-autostart 2>&1
$rc=$LASTEXITCODE
$out | ForEach-Object { Write-Output $_ }
Write-Output ("SETUP_RC=" + $rc)
Write-Output ("ROOT_CREATED=" + (Test-Path -LiteralPath $root))
Write-Output ("RUNTIME_CREATED=" + (Test-Path -LiteralPath (Join-Path $app 'runtime')))
