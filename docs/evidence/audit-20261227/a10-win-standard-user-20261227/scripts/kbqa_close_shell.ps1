[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class KbWinMsgA10 {
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);
}
'@
$title = -join [char[]](0x77E5, 0x8BC6, 0x4E2D, 0x67A2)
$old = @(Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq $title })
"USER=" + [Security.Principal.WindowsIdentity]::GetCurrent().Name
"SHELL_WINDOWS=" + (($old | ForEach-Object { $_.Id }) -join ',')
foreach ($p in $old) {
    [void][KbWinMsgA10]::PostMessage([IntPtr]$p.MainWindowHandle, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero)
    "CLOSE_SENT=" + $p.Id
}
$deadline = (Get-Date).AddSeconds(60)
while ((Get-Date) -lt $deadline) {
    $still = @($old | Where-Object { Get-Process -Id $_.Id -ErrorAction SilentlyContinue })
    if ($still.Count -eq 0) { break }
    Start-Sleep -Milliseconds 500
}
$still = @($old | Where-Object { Get-Process -Id $_.Id -ErrorAction SilentlyContinue })
"REMAINING=" + (($still | ForEach-Object { $_.Id }) -join ',')
