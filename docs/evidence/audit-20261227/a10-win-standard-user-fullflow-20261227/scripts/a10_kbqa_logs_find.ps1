$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\kbqa-logs-find.txt'
$lines=@()
$roots=@('C:\Users\kbqa','C:\kb-root60')
foreach($r in $roots){ $lines += "--- $r"; Get-ChildItem -LiteralPath $r -Recurse -File -Include *.log,*.txt -ErrorAction SilentlyContinue | Where-Object {$_.LastWriteTime -gt (Get-Date).AddHours(-2)} | Sort-Object LastWriteTime -Descending | Select-Object -First 40 | ForEach-Object { $lines += "$($_.FullName) $($_.Length) $($_.LastWriteTime.ToString('o'))" } }
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
