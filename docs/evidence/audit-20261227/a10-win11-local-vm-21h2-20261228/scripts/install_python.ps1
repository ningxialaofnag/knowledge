$ErrorActionPreference = 'Stop'
Write-Output ("HOST_COPY=" + (Test-Path '\\Mac\Home\kb-vm-share'))
$p = Start-Process -FilePath 'C:\kb-test\dl\python-3.12.10-amd64.exe' -ArgumentList '/quiet','InstallAllUsers=1','PrependPath=0','Include_launcher=0','Include_test=0','TargetDir=C:\kb-test\python' -Wait -PassThru
Write-Output ("PY_INSTALL_RC=" + $p.ExitCode)
Write-Output ("PY_EXISTS=" + (Test-Path 'C:\kb-test\python\python.exe'))
