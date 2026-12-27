param([string]$App = 'C:\kb60\知识中枢-2.0.60', [int]$DebugPort = 9222)

# 仅用于测试实例：优雅关闭已有窗口（触发正常停服务），再以 WebView2 调试端口重启壳。
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'

Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class KbWinMsg {
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);
}
'@

$old = @(Get-Process pythonw -ErrorAction SilentlyContinue |
    Where-Object { $_.MainWindowTitle -eq '知识中枢' })
if ($old.Count -gt 0) {
    foreach ($p in $old) {
        [void][KbWinMsg]::PostMessage([IntPtr]$p.MainWindowHandle, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero)
        Write-Output ("CLOSE_SENT pid=" + $p.Id)
    }
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline) {
        $still = @($old | Where-Object { Get-Process -Id $_.Id -ErrorAction SilentlyContinue })
        if ($still.Count -eq 0) { break }
        Start-Sleep -Milliseconds 500
    }
    $still = @($old | Where-Object { Get-Process -Id $_.Id -ErrorAction SilentlyContinue })
    if ($still.Count -gt 0) {
        throw ("old shell did not exit: " + (($still | ForEach-Object { $_.Id }) -join ','))
    }
    Write-Output "OLD_SHELL_EXITED"
} else {
    Write-Output "NO_EXISTING_SHELL_WINDOW"
}

Start-Sleep -Seconds 2
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS = "--remote-debugging-port=$DebugPort --remote-allow-origins=*"
# 与 windows\启动知识中枢.cmd 保持一致（该 cmd 设置了 PYTHONUTF8=1）。
$env:PYTHONUTF8 = '1'
$exe = Join-Path $App 'runtime\venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw "missing $exe" }
$proc = Start-Process -FilePath $exe -ArgumentList 'windows\kbshell.py' -WorkingDirectory $App -PassThru
Write-Output ("SHELL_STARTED pid=" + $proc.Id)

$deadline = (Get-Date).AddSeconds(180)
$ready = $false
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 2
    try {
        $a = Invoke-RestMethod -Uri 'http://127.0.0.1:8766/api/about' -TimeoutSec 4
        if ($a.ok) {
            $targets = Invoke-RestMethod -Uri "http://127.0.0.1:$DebugPort/json/list" -TimeoutSec 4
            $page = @($targets | Where-Object { $_.type -eq 'page' -and $_.url -like 'http*' }) | Select-Object -First 1
            if ($page) {
                Write-Output ("ABOUT version=" + $a.version + " commit=" + $a.commit)
                Write-Output ("SHELL_READY pid=" + $proc.Id + " window=" + $proc.MainWindowTitle)
                Write-Output ("CDP_PAGE title=" + $page.title + " url=" + $page.url + " ws=" + $page.webSocketDebuggerUrl)
                $ready = $true
                break
            }
        }
    } catch { }
}
if (-not $ready) {
    Write-Output "SHELL_CDP_NOT_READY"
    exit 1
}
