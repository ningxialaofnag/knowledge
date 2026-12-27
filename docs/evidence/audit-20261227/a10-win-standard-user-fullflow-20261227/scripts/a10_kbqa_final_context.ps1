$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\kbqa-final-context.txt'
$lines=@()
$u=Get-LocalUser -Name kbqa -ErrorAction SilentlyContinue
$lines += "USER_EXISTS=$([bool]$u) ENABLED=$($u.Enabled)"
$lines += "GROUPS=$((Get-LocalGroup | Where-Object { (Get-LocalGroupMember -Group $_.Name -ErrorAction SilentlyContinue | Where-Object Name -like '*\kbqa').Count -gt 0 } | ForEach-Object Name) -join ',')"
$name=-join [char[]](0x77E5,0x8BC6,0x4E2D,0x67A2)
$ptr="C:\Users\kbqa\AppData\Roaming\$name\知识存储位置.txt"
$lines += "POINTER_EXISTS=$(Test-Path -LiteralPath $ptr)"
if(Test-Path -LiteralPath $ptr){ $lines += "POINTER_TEXT=$([IO.File]::ReadAllText($ptr,[Text.UTF8Encoding]::new($false)))" }
$root='C:\Users\kbqa\kb-root-fullflow'
$m=Get-ChildItem -LiteralPath $root -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum
$lines += "ROOT_FILES=$($m.Count) ROOT_BYTES=$($m.Sum)"
$lines += '--- listeners ---'
foreach($port in 5401,5402,8766,8767,8768,8769,8770,8771,8772,8773){
  foreach($c in Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | Select-Object -First 1){
    $p=Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)"; $o=(Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction SilentlyContinue).User
    $lines += "LISTEN $port pid=$($c.OwningProcess) owner=$o name=$($p.Name)"
  }
}
$lines += '--- primary /health ---'
foreach($port in 8766,8767,8770,8771){ try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "http://127.0.0.1:$port/health"; $lines += "PRIMARY $port $($r.StatusCode) $($r.Content.Substring(0,[Math]::Min(220,$r.Content.Length)))" } catch { $lines += "PRIMARY $port ERR $($_.Exception.Message)" } }
$lines += '--- primary about ---'
try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 'http://127.0.0.1:8766/api/about'; $j=$r.Content | ConvertFrom-Json; $lines += "PRIMARY_ABOUT version=$($j.version) commit=$($j.commit)" } catch { $lines += "PRIMARY_ABOUT ERR $($_.Exception.Message)" }
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
