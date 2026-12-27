$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\kbqa-cleanup.txt'
$lines=@()
$targets=@()
foreach($p in Get-CimInstance Win32_Process | Where-Object {$_.Name -match '^(python|pythonw|msedgewebview2)\.exe$'}){
  $o=(Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction SilentlyContinue).User
  if($o -eq 'kbqa'){ $targets += $p.ProcessId }
}
$lines += "KBQA_PROCESSES_BEFORE=$($targets -join ',')"
foreach($id in $targets){ try { Stop-Process -Id $id -Force -ErrorAction Stop } catch {} }
Start-Sleep -Seconds 2
$left=@()
foreach($p in Get-CimInstance Win32_Process | Where-Object {$_.Name -match '^(python|pythonw|msedgewebview2)\.exe$'}){
  $o=(Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction SilentlyContinue).User
  if($o -eq 'kbqa'){ $left += $p.ProcessId }
}
$lines += "KBQA_PROCESSES_AFTER=$($left -join ',')"
try { Unregister-ScheduledTask -TaskName 'A10KbqaLaunch' -Confirm:$false -ErrorAction Stop; $lines += 'TASK_REMOVED=True' } catch { $lines += "TASK_REMOVED=False $($_.Exception.Message)" }
try { Remove-LocalUser -Name kbqa -ErrorAction Stop; $lines += 'USER_REMOVED=1' } catch { $lines += "USER_REMOVED_ERR=$($_.Exception.Message)" }
Start-Sleep -Seconds 2
$profiles=@(Get-CimInstance Win32_UserProfile -ErrorAction SilentlyContinue | Where-Object { $_.LocalPath -eq 'C:\Users\kbqa' -or $_.LocalPath -eq 'C:\Users\kbqa\' })
$lines += "PROFILES_FOUND=$($profiles.Count)"
foreach($pr in $profiles){ try { Remove-CimInstance -InputObject $pr -ErrorAction Stop; $lines += "PROFILE_REMOVED=$($pr.SID)" } catch { $lines += "PROFILE_REMOVE_ERR=$($_.Exception.Message)" } }
if(Test-Path -LiteralPath 'C:\Users\kbqa'){ Remove-Item -LiteralPath 'C:\Users\kbqa' -Recurse -Force -ErrorAction SilentlyContinue }
Get-ChildItem 'C:\Users\Public' -Filter 'kbqa_*' -ErrorAction SilentlyContinue | ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force -ErrorAction SilentlyContinue; $lines += "REMOVED_PUBLIC=$($_.Name)" }
$lines += "USER_EXISTS=$([bool](Get-LocalUser -Name kbqa -ErrorAction SilentlyContinue))"
$lines += "PROFILE_FOLDER_EXISTS=$(Test-Path -LiteralPath 'C:\Users\kbqa')"
$lines += "PUBLIC_LEFT=$((Get-ChildItem 'C:\Users\Public' -Filter 'kbqa_*' -ErrorAction SilentlyContinue | ForEach-Object Name) -join ',')"
$lines += '--- listeners ---'
foreach($port in 5401,5402,8766,8767,8768,8769,8770,8771,8772,8773,9223){
  foreach($c in Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | Select-Object -First 1){
    $p=Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)"; $o=(Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction SilentlyContinue).User
    $lines += "LISTEN $port pid=$($c.OwningProcess) owner=$o name=$($p.Name)"
  }
}
$lines += '--- primary health ---'
foreach($port in 8766,8767,8770,8771){ try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "http://127.0.0.1:$port/health"; $lines += "PRIMARY $port $($r.StatusCode)" } catch { $lines += "PRIMARY $port ERR $($_.Exception.Message)" } }
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
