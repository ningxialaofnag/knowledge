$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\kbqa-agent-log-after-s710.txt'
$lines=@()
$dir='C:\Users\kbqa\kb-root-fullflow\系统数据\product\logs'
$f=Get-ChildItem -LiteralPath $dir -Filter 'langbot-*.log' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if($f){ Get-Content -LiteralPath $f.FullName -Encoding UTF8 | Where-Object { $_ -match 'using 5402|Connected to instance-scoped|plugin_runtime_ready|count_tokens|Failed to resolve visible Host tools' } | Select-Object -Last 30 | ForEach-Object { $lines += $_.Substring(0,[Math]::Min(700,$_.Length)) } }
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
