$ErrorActionPreference='Stop'
$user=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$root=Join-Path $env:USERPROFILE 'kb-root-fullflow'
New-Item -ItemType Directory -Force -Path $root | Out-Null
$dst=Join-Path $root '系统数据\config'
New-Item -ItemType Directory -Force -Path $dst | Out-Null
foreach($n in 'models.json','.models_secret','system.json'){
  Copy-Item -LiteralPath (Join-Path 'C:\kb-root60\系统数据\config' $n) -Destination (Join-Path $dst $n) -Force
}
$cfg=Join-Path $env:APPDATA '知识中枢'
New-Item -ItemType Directory -Force -Path $cfg | Out-Null
$pointer=Join-Path $cfg '知识存储位置.txt'
[IO.File]::WriteAllText($pointer,$root,[Text.UTF8Encoding]::new($false))
$out=Join-Path 'C:\Users\Public' 'kbqa_fullflow_prepare.txt'
$lines=@("USER=$user","ROOT=$root","POINTER=$pointer","POINTER_TEXT=$([IO.File]::ReadAllText($pointer))","ADMIN_GROUP=$([bool](whoami /groups | Select-String 'S-1-5-32-544'))","CONFIG_FILES=$((Get-ChildItem $dst -Force | ForEach-Object Name) -join ',')","SECRET_LEN=$((Get-Item (Join-Path $dst '.models_secret')).Length)")
[IO.File]::WriteAllLines($out,$lines,[Text.UTF8Encoding]::new($false))
