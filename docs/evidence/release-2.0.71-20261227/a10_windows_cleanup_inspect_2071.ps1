$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\windows-cleanup-inspect-2071.txt'
$lines=@()
foreach($d in @('C:\kb-root60\系统数据\update\backups','C:\kb60\知识中枢-2.0.60\data','C:\kb60\知识中枢-2.0.60\logs')){
  $lines += "--- $d"
  if(Test-Path -LiteralPath $d){ Get-ChildItem -LiteralPath $d -Force -ErrorAction SilentlyContinue | ForEach-Object { $sz=0; if($_.PSIsContainer){ $sz=(Get-ChildItem -LiteralPath $_.FullName -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum } else { $sz=$_.Length }; $lines += "$($_.Name) $sz" } } else { $lines += 'MISSING' }
}
$lines += '--- task exists ---'
$lines += "A10KbqaLaunch=$([bool](Get-ScheduledTask -TaskName 'A10KbqaLaunch' -ErrorAction SilentlyContinue))"
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
