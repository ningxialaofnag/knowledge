$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\langbot-log-compare.txt'
$lines=@('===== KBQA 16:16-16:17 =====')
$f='C:\Users\kbqa\kb-root-fullflow\系统数据\product\logs\langbot-2026-12-27.log'
Get-Content -LiteralPath $f -Encoding UTF8 | Where-Object { $_ -match '16:16:2|16:16:3|16:16:4|16:16:5|16:17:0|16:17:1|16:14:3|16:14:4|16:14:5' } | ForEach-Object { $lines += $_.Substring(0,[Math]::Min(800,$_.Length)) }
$lines += '===== PRIMARY 15:32-15:37 ====='
$f='C:\kb-root60\系统数据\product\logs\langbot-2026-12-27.log'
Get-Content -LiteralPath $f -Encoding UTF8 | Select-String 'count_tokens' | Select-Object -Last 20 | ForEach-Object { $lines += $_.Line }
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
