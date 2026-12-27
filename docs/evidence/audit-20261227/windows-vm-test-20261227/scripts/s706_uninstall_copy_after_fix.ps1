$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$orig=(Get-ChildItem -LiteralPath 'C:\kb60' -Directory | Select-Object -First 1).FullName
$base=Join-Path $env:USERPROFILE 'kb67-uninst-test'
$dest=(Get-ChildItem -LiteralPath $base -Directory -ErrorAction SilentlyContinue | Select-Object -First 1)
if(-not $dest){ throw 'test copy not found' }
if(-not $dest.FullName.StartsWith($base + '\')){ throw 'unsafe copy path' }
Write-Output ("COPY=" + $dest.FullName)
$srcRoot='\\Mac\Home\kbwin-2067-gui\fixed'
Copy-Item -LiteralPath (Join-Path $srcRoot 'paddle_boot.py') -Destination (Join-Path $dest.FullName 'paddle_boot.py') -Force
foreach($n in @('setup.py','uninstall.py','autostart.py','install_paths.py','build_zip.py')){ Copy-Item -LiteralPath (Join-Path $srcRoot ('windows\'+$n)) -Destination (Join-Path $dest.FullName ('windows\'+$n)) -Force }
Write-Output 'FILES_OVERLAID'
$data=Join-Path $dest.FullName 'data'; $models=Join-Path $dest.FullName 'models'
foreach($p in @($data,$models)){ if(Test-Path -LiteralPath $p){ Remove-Item -LiteralPath $p -Recurse -Force } }
$env:RAG_DATA_DIR=$null; $env:KB_DATA_DIR=$null; $env:KB_SKIP_PADDLE_BOOT_CACHE=$null
$py=Join-Path $dest.FullName 'runtime\venv\Scripts\python.exe'
$code = "import sys,os; sys.path.insert(0, sys.argv[1]); from windows import setup; print('AFTER_SETUP_IMPORT data=',os.path.exists(os.path.join(sys.argv[1],'data')),'models=',os.path.exists(os.path.join(sys.argv[1],'models')))"
$ErrorActionPreference='Continue'
& $py -c $code $dest.FullName 2>&1 | ForEach-Object { Write-Output $_ }
& $py -c "import sys,os; sys.path.insert(0, sys.argv[1]); from windows import uninstall; p=uninstall.build_plan(sys.argv[1], os.environ, root=sys.argv[2], layout=None, remove_program=True); print('PLAN_PROBLEM=', repr(p['program_problem']), 'DATA_AFTER_PLAN=', os.path.exists(os.path.join(sys.argv[1],'data')))" $dest.FullName $orig 2>&1 | ForEach-Object { Write-Output $_ }
$env:PYTHONUTF8='1'; $env:PYTHONIOENCODING='utf-8'
$out = & $py (Join-Path $dest.FullName 'windows\uninstall.py') --yes --remove-program 2>&1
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
