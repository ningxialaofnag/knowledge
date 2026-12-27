$ErrorActionPreference='Stop'
$app=Get-ChildItem 'C:\kb60' -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'windows\kbshell.py') } | Select-Object -First 1 -ExpandProperty FullName
if(-not $app){ throw 'app folder not found' }
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-port=9223 --remote-allow-origins=*'
$env:PYTHONUTF8='1'
$exe=Join-Path $app 'runtime\venv\Scripts\pythonw.exe'
$p=Start-Process -FilePath $exe -ArgumentList 'windows\kbshell.py' -WorkingDirectory $app -PassThru
$out='\\Mac\Home\kbwin-2068-gui\kbqa-shell-launch-2070.txt'
$lines=@("NOW=$((Get-Date).ToString('o'))","USER=$([Security.Principal.WindowsIdentity]::GetCurrent().Name)","SESSION=$((Get-Process -Id $PID).SessionId)","APP=$app","STARTED_PID=$($p.Id)")
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
