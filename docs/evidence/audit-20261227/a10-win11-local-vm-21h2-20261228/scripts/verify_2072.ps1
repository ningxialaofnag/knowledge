$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$base = 'C:\kb-test'
$out = Join-Path $base 'logs'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$log = Join-Path $out 'install-attempt.txt'
Start-Transcript -Path $log -Force | Out-Null
try {
  $zip = Join-Path $base 'dl\知识中枢-2.0.72-Windows-x64.zip'
  if (-not (Test-Path $zip)) {
    $u = 'https://gitee.com/pcmsc/knowledge/releases/download/v2.0.72/' + [uri]::EscapeDataString('知识中枢-2.0.72-Windows-x64.zip')
    Invoke-WebRequest -Uri $u -OutFile $zip -UseBasicParsing -TimeoutSec 600
  }
  Write-Output ("ZIP_BYTES=" + (Get-Item $zip).Length)
  Write-Output ("ZIP_SHA256=" + (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower())
  $app = Join-Path $base 'app'
  if (Test-Path $app) { Remove-Item $app -Recurse -Force }
  Expand-Archive -Path $zip -DestinationPath $app -Force
  $setup = Get-ChildItem $app -Recurse -Filter setup.py | Where-Object { $_.FullName -match '\\windows\\setup.py$' } | Select-Object -First 1
  Write-Output ("SETUP=" + $setup.FullName)
  $py = 'C:\kb-test\python\python.exe'
  $env:PYTHONUTF8 = '1'
  $env:PYTHONIOENCODING = 'utf-8'
  Write-Output '=== --check --json ==='
  & $py $setup.FullName --check --json 2>&1 | ForEach-Object { Write-Output ("CHECK| " + $_) }
  Write-Output ("CHECK_RC=" + $LASTEXITCODE)
  Write-Output '=== install attempt ==='
  & $py $setup.FullName --root 'C:\kb-test\kb-root' --yes --no-start 2>&1 | ForEach-Object { Write-Output ("INSTALL| " + $_) }
  Write-Output ("INSTALL_RC=" + $LASTEXITCODE)
  Write-Output ("APP_FILES=" + (Get-ChildItem $app -Recurse -File | Measure-Object).Count)
  Write-Output ("VENV_EXISTS=" + (Test-Path (Join-Path $app '知识中枢-2.0.72\runtime\venv')))
} catch {
  Write-Output ("SCRIPT_ERROR=" + $_.Exception.Message)
} finally {
  Stop-Transcript | Out-Null
}
Copy-Item $log '\\Mac\Home\kb-vm-share\win11-2072-install-attempt.txt' -Force
