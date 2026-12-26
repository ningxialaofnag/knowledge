$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$resultDir = '\\Mac\Home\kb2060-results'
$logPath = Join-Path $resultDir 'phase1-install.log'
Start-Transcript -Path $logPath -Force | Out-Null
try {
  Write-Output ('WHOAMI ' + (whoami))
  Write-Output ('TIME ' + (Get-Date -Format o))
  $zip = '\\Mac\Home\kb2060.zip'
  $dst = 'C:\kb60'
  if (Test-Path -LiteralPath $dst) { throw 'C:\kb60 exists before test' }
  if (Test-Path -LiteralPath 'C:\kb-root60') { throw 'C:\kb-root60 exists before test' }
  $shellProcs = Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -like '*kbshell.py*' }
  if ($shellProcs) { throw 'A kbshell pythonw process already exists before test' }
  New-Item -ItemType Directory -Path $dst | Out-Null
  Copy-Item -LiteralPath $zip -Destination (Join-Path $dst 'kb.zip') -Force
  Expand-Archive -LiteralPath (Join-Path $dst 'kb.zip') -DestinationPath $dst -Force
  $app = Get-ChildItem -LiteralPath $dst -Directory |
    Where-Object { $_.Name -like '*2.0.60*' } | Select-Object -First 1
  if (-not $app) { throw 'app directory not found after extraction' }
  Write-Output ('APP ' + $app.FullName)
  $py = 'C:\Program Files\Python312\python.exe'
  & $py -c "import sys,struct; print('PYTHON', sys.version, struct.calcsize('P')*8)"
  $setup = Join-Path $app.FullName 'windows\setup.py'
  & $py $setup --yes --root 'C:\kb-root60' --no-autostart
  $rc = $LASTEXITCODE
  Write-Output ('INSTALL_EXIT ' + $rc)
  if ($rc -ne 0) { throw ('setup failed rc=' + $rc) }
  Start-Sleep -Seconds 12
  Write-Output '---KBCTL_STATUS---'
  & (Join-Path $app.FullName 'runtime\venv\Scripts\python.exe') `
    (Join-Path $app.FullName 'windows\kbctl.py') status
  Write-Output ('KBCTL_STATUS_EXIT ' + $LASTEXITCODE)
  Write-Output '---SHELL_CHECK---'
  & (Join-Path $app.FullName 'runtime\venv\Scripts\python.exe') `
    (Join-Path $app.FullName 'windows\kbshell.py') --check
  Write-Output ('SHELL_CHECK_EXIT ' + $LASTEXITCODE)
  Write-Output '---SHELL_PROCS---'
  Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -like '*kbshell.py*' } |
    ForEach-Object { Write-Output ('PROC ' + $_.ProcessId + ' ' + $_.CommandLine) }
  Write-Output '---SHELL_LOG_FILES---'
  Get-ChildItem -LiteralPath 'C:\kb-root60' -Recurse -Filter 'shell.log' `
    -ErrorAction SilentlyContinue |
    ForEach-Object {
      Write-Output ('LOGFILE ' + $_.FullName)
      Get-Content -LiteralPath $_.FullName -Tail 40 | Write-Output
    }
} catch {
  Write-Output ('PHASE1_ERROR ' + $_.Exception.Message)
  Write-Output $_.ScriptStackTrace
  exit 1
} finally {
  try { Stop-Transcript | Out-Null } catch {}
}
