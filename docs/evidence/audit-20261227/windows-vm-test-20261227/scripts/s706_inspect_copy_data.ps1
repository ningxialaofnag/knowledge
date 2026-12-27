[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$base=Join-Path $env:USERPROFILE 'kb67-uninst-test'
$dest=(Get-ChildItem -LiteralPath $base -Directory | Select-Object -First 1)
foreach($sub in @('data','data\config','sources')){
 $p=Join-Path $dest.FullName $sub
 Write-Output ("$sub exists=" + (Test-Path -LiteralPath $p))
 if(Test-Path -LiteralPath $p){ Get-ChildItem -LiteralPath $p -Force | ForEach-Object { Write-Output ("  " + $_.LastWriteTime.ToString('HH:mm:ss') + " " + $(if($_.PSIsContainer){'<DIR>'}else{$_.Length}) + " " + $_.Name) } }
}
