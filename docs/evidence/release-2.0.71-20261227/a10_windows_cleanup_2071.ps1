$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\windows-cleanup-2071.txt'
$lines=@('2026-12-27 2.0.71 Windows cleanup')
$base='C:\kb-root60\系统数据\update\backups'
foreach($name in '20261227-155306-2833fb','20261227-163818-ba3fdd'){
  $p=Join-Path $base $name
  if(Test-Path -LiteralPath $p){
    $sz=(Get-ChildItem -LiteralPath $p -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
    Remove-Item -LiteralPath $p -Recurse -Force -ErrorAction SilentlyContinue
    $lines += "REMOVED $p bytes=$sz exists_after=$(Test-Path -LiteralPath $p)"
  } else { $lines += "MISSING $p" }
}
$left=@(Get-ChildItem -LiteralPath $base -Force -ErrorAction SilentlyContinue | ForEach-Object Name)
$lines += "BACKUPS_LEFT=$($left -join ',')"
$lines += '--- health ---'
foreach($port in 8766,8767,8770,8771){ try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 "http://127.0.0.1:$port/health"; $lines += "PORT_${port}=$($r.StatusCode)" } catch { $lines += "PORT_${port}=ERR" } }
try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 'http://127.0.0.1:8766/api/about'; $j=$r.Content | ConvertFrom-Json; $lines += "ABOUT version=$($j.version) commit=$($j.commit)" } catch { $lines += "ABOUT ERR $($_.Exception.Message)" }
try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 'http://127.0.0.1:8766/api/update/status'; $j=$r.Content | ConvertFrom-Json; $lines += "UPDATE state=$($j.check.state) current=$($j.check.current_version) latest=$($j.check.latest_version) can_apply=$($j.check.can_apply)" } catch { $lines += "UPDATE ERR $($_.Exception.Message)" }
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
