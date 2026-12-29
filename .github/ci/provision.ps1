$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = 'C:\kb-a10'
New-Item -ItemType Directory -Force -Path $root | Out-Null
$log = Join-Path $root 'provision.log'
function Log($m) {
  $line = "$(Get-Date -Format o) $m"
  Add-Content -LiteralPath $log -Value $line -Encoding UTF8
  Write-Host $line
}
try {
  $vol = Get-Volume | Where-Object { $_.FileSystemLabel -eq 'KBOUT' } | Select-Object -First 1
  if (-not $vol) { throw 'KBOUT volume not found' }
  $out = "$($vol.DriveLetter):\"
  Log "OUT=$out"
  $os = Get-CimInstance Win32_OperatingSystem
  $cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
  $osinfo = [ordered]@{
    ProductName = $os.Caption; Version = $os.Version; Build = $os.BuildNumber
    OSArchitecture = $os.OSArchitecture; EditionID = $cv.EditionID
    InstallationType = $cv.InstallationType; DisplayVersion = $cv.DisplayVersion
    CurrentBuild = $cv.CurrentBuild; UBR = $cv.UBR; User = $env:USERNAME
    SessionId = (Get-Process -Id $PID).SessionId
  }
  $osinfo | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $out 'os-info.json') -Encoding UTF8
  Log ("OS=" + ($osinfo | ConvertTo-Json -Compress))

  $ok = $false
  for ($i = 0; $i -lt 90; $i++) {
    try {
      $r = Invoke-WebRequest -Uri 'https://www.python.org' -UseBasicParsing -TimeoutSec 10
      if ($r.StatusCode -eq 200) { $ok = $true; break }
    } catch { Start-Sleep -Seconds 5 }
  }
  Log "NET_OK=$ok"

  Log 'PYTHON_INSTALL_START'
  $pyexe = Join-Path $out 'python-3.12.10-amd64.exe'
  $p = Start-Process -FilePath $pyexe -ArgumentList '/quiet', 'InstallAllUsers=0', 'PrependPath=1', 'Include_launcher=1', 'Include_pip=1', 'Include_test=0', 'Shortcuts=0', 'TargetDir=C:\kbpy312' -Wait -PassThru
  Log "PYTHON_INSTALL_RC=$($p.ExitCode)"

  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
  foreach ($d in @("$env:LOCALAPPDATA\Programs\Python\Launcher", 'C:\kbpy312')) {
    if ((Test-Path $d) -and ($env:Path -notlike "*$d*")) { $env:Path = "$d;$env:Path" }
  }
  $pycmd = Get-Command py -ErrorAction SilentlyContinue
  if ($pycmd) { Log "PY_EXE=$($pycmd.Source)" } else { Log 'PY_EXE=missing' }
  Log "PATH_HEAD=$($env:Path.Substring(0, [Math]::Min(400, $env:Path.Length)))"
  & py -3.12 -c "import sysconfig,sys;print('PYVER',sys.version);print('PYPLAT',sysconfig.get_platform());print('PYEXE',sys.executable)" *> (Join-Path $out 'python-probe.log')
  Log "PY_PROBE_RC=$LASTEXITCODE"

  $zip = Join-Path $out 'KnowledgeHub-2.0.87-Windows-x64.zip'
  $rel = Join-Path $root 'release'
  New-Item -ItemType Directory -Force -Path $rel | Out-Null
  Expand-Archive -LiteralPath $zip -DestinationPath $rel -Force
  $app = (Get-ChildItem -LiteralPath $rel -Directory | Select-Object -First 1).FullName
  Log "APP=$app"

  Get-FileHash -Algorithm SHA256 -LiteralPath $zip | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $out 'zip-hash.json') -Encoding UTF8
  Get-FileHash -Algorithm SHA256 -LiteralPath $pyexe | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $out 'python-installer-hash.json') -Encoding UTF8

  Log 'DRIVER_START'
  & 'C:\kbpy312\python.exe' (Join-Path $out 'a10_win11_x64_guest.py') --out $out --app $app --root (Join-Path $root 'kb-root') --fixture (Join-Path $out 'ocr-scan-ci.pdf') *> (Join-Path $out 'driver-console.log')
  Log "DRIVER_RC=$LASTEXITCODE"
} catch {
  Log ("PROVISION_ERROR: " + ($_ | Out-String))
} finally {
  try { Copy-Item -LiteralPath $log -Destination (Join-Path $out 'provision.log') -Force } catch {}
  try { Set-Content -LiteralPath (Join-Path $out 'PROVISION_DONE.txt') -Value ("done " + (Get-Date -Format o)) -Encoding ASCII } catch {}
  Start-Sleep -Seconds 3
  shutdown.exe /s /t 5 /f
}
