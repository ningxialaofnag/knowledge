$ErrorActionPreference = 'Continue'
$base = 'C:\kb-test'
$logs = Join-Path $base 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$appRoot = Get-ChildItem (Join-Path $base 'app') -Directory | Select-Object -First 1
$setup = Join-Path $appRoot.FullName 'windows\setup.py'
$py = 'C:\kb-test\python\python.exe'
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $py
$psi.Arguments = '"' + $setup + '" --check --json'
$psi.UseShellExecute = $false
$psi.RedirectStandardOutput = $true
$psi.RedirectStandardError = $true
$psi.CreateNoWindow = $true
$psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
$psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
$psi.EnvironmentVariables['PYTHONUTF8'] = '1'
$psi.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
$p = [System.Diagnostics.Process]::Start($psi)
$o = $p.StandardOutput.ReadToEnd()
$e = $p.StandardError.ReadToEnd()
$p.WaitForExit()
[System.IO.File]::WriteAllText((Join-Path $logs 'check.json'), $o, [System.Text.Encoding]::UTF8)
[System.IO.File]::WriteAllText((Join-Path $logs 'check.err'), $e, [System.Text.Encoding]::UTF8)
$checkRc = $p.ExitCode

$psi2 = New-Object System.Diagnostics.ProcessStartInfo
$psi2.FileName = $py
$psi2.Arguments = '"' + $setup + '" --root "' + $base + '\kb-root" --yes --no-start'
$psi2.UseShellExecute = $false
$psi2.RedirectStandardOutput = $true
$psi2.RedirectStandardError = $true
$psi2.CreateNoWindow = $true
$psi2.StandardOutputEncoding = [System.Text.Encoding]::UTF8
$psi2.StandardErrorEncoding = [System.Text.Encoding]::UTF8
$psi2.EnvironmentVariables['PYTHONUTF8'] = '1'
$psi2.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
$p2 = [System.Diagnostics.Process]::Start($psi2)
$o2 = $p2.StandardOutput.ReadToEnd()
$e2 = $p2.StandardError.ReadToEnd()
$p2.WaitForExit()
[System.IO.File]::WriteAllText((Join-Path $logs 'install.out'), $o2, [System.Text.Encoding]::UTF8)
[System.IO.File]::WriteAllText((Join-Path $logs 'install.err'), $e2, [System.Text.Encoding]::UTF8)
$installRc = $p2.ExitCode

$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor
$envLines = @()
$envLines += 'CHECK_RC=' + $checkRc
$envLines += 'INSTALL_RC=' + $installRc
$envLines += 'OS_CAPTION=' + $os.Caption
$envLines += 'OS_VERSION=' + $os.Version
$envLines += 'OS_BUILD=' + $os.BuildNumber
$envLines += 'PRODUCT_TYPE=' + $os.ProductType
$envLines += 'OS_ARCH=' + $os.OSArchitecture
$envLines += 'PROCESSOR=' + $cpu.Name
$envLines += 'CORES=' + $cpu.NumberOfCores
$envLines += 'INSTALL_DATE=' + $os.InstallDate
$envLines += 'PYTHON_EXISTS=' + (Test-Path $py)
$envLines += 'VENV_EXISTS=' + (Test-Path (Join-Path $appRoot.FullName 'runtime\venv'))
$envLines += 'SETUP=' + $setup
$envLines += '--- ports 8765-8771 listening ---'
$ports = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 8765,8766,8767,8768,8770,8771 } | ForEach-Object { $_.LocalAddress + ':' + $_.LocalPort + ' pid=' + $_.OwningProcess }
$envLines += $ports
$envLines += '--- kb-like processes ---'
$envLines += (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'kb-test|kbctl|kbshell' } | ForEach-Object { $_.ProcessId.ToString() + ' ' + $_.Name })
[System.IO.File]::WriteAllLines((Join-Path $logs 'environment.txt'), [string[]]$envLines, [System.Text.Encoding]::UTF8)
Get-ChildItem $logs -File | ForEach-Object { Copy-Item $_.FullName ('\\Mac\Home\kb-vm-share\win11-2072-' + $_.Name) -Force }
Write-Output ('DONE checkRc=' + $checkRc + ' installRc=' + $installRc)
