$ErrorActionPreference='Stop'
$app='C:\kb60\知识中枢-2.0.60'
$dst=Join-Path $app 'kb-next\src\langbot\pkg\plugin\connector.py'
$backup='\\Mac\Home\kbwin-2068-gui\connector_s710_installed_before.py'
$lines=@("DEST=$dst","BEFORE_SHA=$((Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash)")
Copy-Item -LiteralPath $dst -Destination $backup -Force
Copy-Item -LiteralPath '\\Mac\Home\kbwin-2068-gui\connector_s710.py' -Destination $dst -Force
$lines += "AFTER_SHA=$((Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash)"
[IO.File]::WriteAllLines('\\Mac\Home\kbwin-2068-gui\overlay_s710.txt',$lines,[Text.UTF8Encoding]::new($false))
