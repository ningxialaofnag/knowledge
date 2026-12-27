[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:USERPROFILE 'kb-root-a10'
New-Item -ItemType Directory -Force -Path $root | Out-Null
$cfg = Join-Path $env:APPDATA '知识中枢'
New-Item -ItemType Directory -Force -Path $cfg | Out-Null
$pointer = Join-Path $cfg '知识存储位置.txt'
[IO.File]::WriteAllText($pointer, $root, [Text.UTF8Encoding]::new($false))
"USER=$([Security.Principal.WindowsIdentity]::GetCurrent().Name)"
"ROOT=$root"
"POINTER=$pointer"
"POINTER_TEXT=$([IO.File]::ReadAllText($pointer))"
"ADMIN_GROUP=$([bool](whoami /groups | Select-String 'S-1-5-32-544'))"
