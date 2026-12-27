$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\kbqa-agent-log-excerpt.txt'
$lines=@()
$dir='C:\Users\kbqa\kb-root-fullflow\系统数据\product\logs'
Get-ChildItem -LiteralPath $dir -File -ErrorAction SilentlyContinue | ForEach-Object { $lines += "LOG $($_.Name) $($_.Length)" }
$f=Get-ChildItem -LiteralPath $dir -Filter 'langbot-*.log' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if($f){
  $lines += "SELECTED $($f.FullName)"
  $hits=Select-String -LiteralPath $f.FullName -Pattern 'DSML|ERROR|Exception|Traceback|model|local-agent' -Encoding utf8 | Select-Object -Last 80
  foreach($h in $hits){ $lines += $h.Line.Substring(0,[Math]::Min(700,$h.Line.Length)) }
}
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
