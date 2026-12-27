$ErrorActionPreference='Continue'
$out='\\Mac\Home\kbwin-2068-gui\kbqa-health-2070.txt'
$lines=New-Object System.Collections.Generic.List[string]
$name=-join [char[]](0x77E5,0x8BC6,0x4E2D,0x67A2)
$lines.Add('--- ports files ---')
foreach($f in Get-ChildItem "C:\Users\*\AppData\Roaming\$name\*.json" -ErrorAction SilentlyContinue){ $lines.Add($f.FullName); $lines.Add((Get-Content $f.FullName -Raw -Encoding UTF8)) }
$lines.Add('--- listeners 8764-8775 ---')
foreach($c in Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object {$_.LocalPort -ge 8764 -and $_.LocalPort -le 8775} | Sort-Object LocalPort){ $own=Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)" -ErrorAction SilentlyContinue; $owner=(Invoke-CimMethod -InputObject $own -MethodName GetOwner -ErrorAction SilentlyContinue).User; $lines.Add(("{0}:{1} pid={2} owner={3} name={4}" -f $c.LocalAddress,$c.LocalPort,$c.OwningProcess,$owner,$own.Name)) }
$lines.Add('--- about for 8766,8768,8769,8772,8773 ---')
foreach($p in 8766,8768,8769,8772,8773){ try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://127.0.0.1:$p/api/about"; $lines.Add(("{0} {1} {2}" -f $p,$r.StatusCode,$r.Content)) } catch { $lines.Add(("{0} ERR {1}" -f $p,$_.Exception.Message)) } }
$lines.Add('--- kbqa processes ---')
foreach($pr in Get-CimInstance Win32_Process | Where-Object {$_.Name -match 'python' -or $_.Name -match 'msedgewebview2'}){ $o=(Invoke-CimMethod -InputObject $pr -MethodName GetOwner -ErrorAction SilentlyContinue).User; if($o -eq 'kbqa'){ $lines.Add("$($pr.ProcessId) $($pr.Name) $($pr.CommandLine)") } }
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
