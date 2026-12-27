$ErrorActionPreference='Continue'
$name = -join [char[]](0x77E5,0x8BC6,0x4E2D,0x67A2)
$lines=@()
$lines += "NOW=$((Get-Date).ToString('o'))"
$lines += "USER=$([Security.Principal.WindowsIdentity]::GetCurrent().Name)"
$lines += "ELEVATED=$(([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator))"
$lines += "SESSION=$((Get-Process -Id $PID).SessionId)"
$lines += "USER_INTERACTIVE=$([Environment]::UserInteractive)"
$lines += "USERPROFILE=$env:USERPROFILE"
$lines += "APPDATA=$env:APPDATA"
$lines += "LOCALAPPDATA=$env:LOCALAPPDATA"
$lines += "EXPLORER=$((Get-Process explorer -ErrorAction SilentlyContinue | ForEach-Object { "$($_.Id):$($_.SessionId)" }) -join ',')"
$lines += "ADMIN_GROUP=$([bool](whoami /groups | Select-String 'S-1-5-32-544'))"
[IO.File]::WriteAllLines('\\Mac\Home\kbwin-2068-gui\kbqa-session-probe.txt',$lines,[Text.UTF8Encoding]::new($false))
