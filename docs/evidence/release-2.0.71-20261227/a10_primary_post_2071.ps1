$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\windows-post-upgrade-2071.txt'
$lines=@()
$lines += '--- health ---'
foreach($port in 8766,8767,8770,8771){ try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 "http://127.0.0.1:$port/health"; $lines += "PORT_${port}=$($r.StatusCode)" } catch { $lines += "PORT_${port}=ERR $($_.Exception.Message)" } }
foreach($path in '/api/about','/api/stats','/api/update/status'){
  try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 ('http://127.0.0.1:8766'+$path); $lines += "GET $path $($r.StatusCode)"; $lines += $r.Content } catch { $lines += "GET $path ERR $($_.Exception.Message)" }
}
$lines += '--- listeners owners ---'
foreach($port in 5401,8766,8767,8770,8771){
  foreach($c in Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | Select-Object -First 1){
    $p=Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)"; $o=(Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction SilentlyContinue).User
    $lines += "LISTEN $port pid=$($c.OwningProcess) owner=$o name=$($p.Name) cmd=$($p.CommandLine)"
  }
}
$lines += '--- kevin windows ---'
$lines += ((Get-Process pythonw -ErrorAction SilentlyContinue | ForEach-Object { "pid=$($_.Id) session=$($_.SessionId) title=$($_.MainWindowTitle)" }) -join ' | ')
$lines += '--- plugin log tail ---'
$f=Get-ChildItem 'C:\kb-root60\系统数据\product\logs' -Filter 'langbot-*.log' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if($f){ Get-Content -LiteralPath $f.FullName -Encoding UTF8 | Where-Object { $_ -match 'plugin_runtime_ready|Connected to instance-scoped|using 540|Failed to resolve visible Host tools|标准输出流意外关闭' } | Select-Object -Last 20 | ForEach-Object { $lines += $_.Substring(0,[Math]::Min(700,$_.Length)) } }
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
