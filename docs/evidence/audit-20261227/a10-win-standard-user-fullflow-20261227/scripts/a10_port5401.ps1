$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\port5401-probe.txt'
$lines=@()
foreach($c in Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object {$_.LocalPort -eq 5401}){
  $p=Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)" -ErrorAction SilentlyContinue
  $o=(Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction SilentlyContinue).User
  $lines += "LISTEN 5401 pid=$($c.OwningProcess) owner=$o name=$($p.Name) cmd=$($p.CommandLine)"
}
$lines += '--- plugin runtime processes ---'
foreach($p in Get-CimInstance Win32_Process | Where-Object {$_.CommandLine -match 'langbot_plugin.cli'}){
  $o=(Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction SilentlyContinue).User
  $lines += "pid=$($p.ProcessId) owner=$o session=$($p.SessionId) cmd=$($p.CommandLine)"
}
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
