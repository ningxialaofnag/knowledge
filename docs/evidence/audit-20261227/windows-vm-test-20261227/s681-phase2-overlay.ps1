$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Start-Transcript -Path '\\Mac\Home\kb2060-results\phase2-overlay.log' -Force | Out-Null
try {
  Write-Output ('WHOAMI ' + (whoami))
  $app = Get-ChildItem -LiteralPath 'C:\kb60' -Directory |
    Where-Object { $_.Name -like '*2.0.60*' } | Select-Object -First 1
  $py = Join-Path $app.FullName 'runtime\venv\Scripts\python.exe'
  Write-Output ('APP ' + $app.FullName)
  Write-Output '---OLD_STOP---'
  & $py (Join-Path $app.FullName 'windows\kbctl.py') stop
  Write-Output ('OLD_STOP_EXIT ' + $LASTEXITCODE)
  foreach ($name in @('kbctl.py', 'kbshell.py', 'setup.py', 'uninstall.py')) {
    Copy-Item -LiteralPath (Join-Path '\\Mac\Home\kb2060-overlay\windows' $name) `
      -Destination (Join-Path $app.FullName ('windows\' + $name)) -Force
  }
  Write-Output '---NEW_START---'
  & $py (Join-Path $app.FullName 'windows\kbctl.py') start
  Write-Output ('NEW_START_EXIT ' + $LASTEXITCODE)
  & $py (Join-Path $app.FullName 'windows\kbctl.py') status
  Write-Output ('NEW_STATUS_EXIT ' + $LASTEXITCODE)
  Write-Output '---SHELL_CHECK---'
  & $py (Join-Path $app.FullName 'windows\kbshell.py') --check
  Write-Output ('SHELL_CHECK_EXIT ' + $LASTEXITCODE)
  Write-Output '---HTTP_LISTENERS---'
  Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
    Where-Object { $_.LocalPort -in 8765,8766,8767,8770,8771 } |
    Sort-Object LocalPort |
    ForEach-Object {
      Write-Output ('LISTEN ' + $_.LocalAddress + ':' + $_.LocalPort + ' PID=' + $_.OwningProcess)
    }
  Write-Output '---PORTS_STATE---'
  Get-ChildItem -LiteralPath $env:APPDATA -Recurse -Filter '*端口*.json' `
    -ErrorAction SilentlyContinue |
    ForEach-Object {
      Write-Output ('STATEFILE ' + $_.FullName)
      Get-Content -LiteralPath $_.FullName | Write-Output
    }
} catch {
  Write-Output ('PHASE2_ERROR ' + $_.Exception.Message)
  Write-Output $_.ScriptStackTrace
  exit 1
} finally {
  try { Stop-Transcript | Out-Null } catch {}
}
