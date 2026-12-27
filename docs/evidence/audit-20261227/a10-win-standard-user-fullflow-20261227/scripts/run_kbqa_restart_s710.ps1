$script='\\Mac\Home\kbwin-2068-gui\kbqa_restart_s710.ps1'
$action=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "\\Mac\Home\kbwin-2068-gui\kbqa_session_launcher.ps1" -Script "'+$script+'"')
$principal=New-ScheduledTaskPrincipal -UserId 'KEVINFANG4787\kevin' -LogonType Interactive -RunLevel Limited
$settings=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'A10KbqaLaunch' -Action $action -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName 'A10KbqaLaunch'
