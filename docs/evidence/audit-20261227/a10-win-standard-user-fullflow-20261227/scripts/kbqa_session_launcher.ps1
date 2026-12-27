param([Parameter(Mandatory=$true)][string]$Script,[string]$ExtraArg='')
$ErrorActionPreference='Stop'
try {
  "START $(Get-Date -Format o) user=$([Security.Principal.WindowsIdentity]::GetCurrent().Name) session=$((Get-Process -Id $PID).SessionId)" | Out-File 'C:\Users\Public\kbqa_launcher_trace.txt' -Encoding utf8
  $pw=[IO.File]::ReadAllText('\\Mac\Home\kbwin-2068-gui\.kbqa-pw').Trim()
  "READ_PW len=$($pw.Length)" | Add-Content 'C:\Users\Public\kbqa_launcher_trace.txt' -Encoding utf8
  $sec=ConvertTo-SecureString $pw -AsPlainText -Force
  $cred=New-Object System.Management.Automation.PSCredential('KEVINFANG4787\kbqa',$sec)
  $argsList=@('-NoProfile','-WindowStyle','Hidden','-ExecutionPolicy','Bypass','-File',$Script)
  if($ExtraArg){ $argsList += $ExtraArg }
  $p=Start-Process -FilePath 'powershell.exe' -Credential $cred -LoadUserProfile -WorkingDirectory 'C:\Users\Public' -WindowStyle Hidden -ArgumentList $argsList -PassThru
  "STARTED pid=$($p.Id)" | Add-Content 'C:\Users\Public\kbqa_launcher_trace.txt' -Encoding utf8
  [IO.File]::WriteAllText('\\Mac\Home\kbwin-2068-gui\kbqa-launcher-last.txt',@("LAUNCHER_SESSION=$((Get-Process -Id $PID).SessionId)","LAUNCHER_USER=$([Security.Principal.WindowsIdentity]::GetCurrent().Name)","CHILD_PID=$($p.Id)","SCRIPT=$Script") ,[Text.UTF8Encoding]::new($false))
} catch {
  $_ | Out-String | Out-File 'C:\Users\Public\kbqa_launcher_error.txt' -Encoding utf8
  throw
}
