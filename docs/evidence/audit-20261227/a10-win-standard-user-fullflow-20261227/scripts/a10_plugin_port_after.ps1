$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\plugin-port-after-s710.txt'
$lines=@()
foreach($port in 5401,5402,5403){
  foreach($c in Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue){
    $p=Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)"
    $o=(Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction SilentlyContinue).User
    $lines += "LISTEN $port pid=$($c.OwningProcess) owner=$o cmd=$($p.CommandLine)"
  }
}
$lines += '--- new kbqa plugin log ---'
$f=Get-ChildItem 'C:\Users\kbqa\kb-root-fullflow\系统数据\product\logs' -Filter 'langbot-*.log' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if($f){ Get-Content -LiteralPath $f.FullName -Encoding UTF8 | Select-Object -Last 80 | ForEach-Object { if($_ -match 'WebSocket server started|advertised|plugin|ERROR|WARN|ws_debug'){ $lines += $_.Substring(0,[Math]::Min(700,$_.Length)) } } }
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
