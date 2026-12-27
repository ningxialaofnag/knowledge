[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'
$app = Get-ChildItem 'C:\kb60' -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'windows\kbshell.py') } | Select-Object -First 1 -ExpandProperty FullName
if (-not $app) { throw 'app folder not found' }
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS = '--remote-debugging-port=9223 --remote-allow-origins=*'
$env:PYTHONUTF8 = '1'
$exe = Join-Path $app 'runtime\venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw "missing $exe" }
$p = Start-Process -FilePath $exe -ArgumentList 'windows\kbshell.py' -WorkingDirectory $app -PassThru
$out = 'C:\Users\Public\kbqa_shell_start.txt'
"NOW=" + (Get-Date -Format o) | Out-File -LiteralPath $out -Encoding utf8
"USER=" + [Security.Principal.WindowsIdentity]::GetCurrent().Name | Add-Content -LiteralPath $out -Encoding utf8
"APP=$app" | Add-Content -LiteralPath $out -Encoding utf8
"STARTED_PID=$($p.Id)" | Add-Content -LiteralPath $out -Encoding utf8
"SESSION=$((Get-Process -Id $PID).SessionId)" | Add-Content -LiteralPath $out -Encoding utf8
