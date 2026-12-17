# 截取正在运行的“电费记录”窗口（真实屏幕截图，含 Mica 效果）
# 纯 ASCII 脚本，进程名用 [char] 构造，避免 PS5.1 编码问题
# 用法: _shoot.ps1 [-Title 窗口标题关键字]（不传时按进程名“电费记录”查找）
param([string]$Title = "")

Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win32API {
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr after, int X, int Y, int cx, int cy, uint flags);
    public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
$procName = -join ([char]0x7535, [char]0x8d39, [char]0x8bb0, [char]0x5f55)
if ($Title -ne "") {
    $p = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -like "*$Title*" } | Select-Object -First 1
} else {
    $p = Get-Process -Name $procName -ErrorAction SilentlyContinue |
         Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
}
if ($null -eq $p) { Write-Host "process window not found"; exit 1 }

$h = $p.MainWindowHandle
# 临时置顶（不抢焦点），截图后恢复，避免被其他窗口遮挡
$flags = 0x0001 -bor 0x0002 -bor 0x0010  # NOSIZE | NOMOVE | NOACTIVATE
[Win32API]::SetWindowPos($h, [IntPtr](-1), 0, 0, 0, 0, $flags) | Out-Null  # HWND_TOPMOST
Start-Sleep -Milliseconds 700

$r = New-Object Win32API+RECT
[Win32API]::GetWindowRect($h, [ref]$r) | Out-Null
$w = $r.Right - $r.Left
$ht = $r.Bottom - $r.Top
$bmp = New-Object System.Drawing.Bitmap($w, $ht)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($r.Left, $r.Top, 0, 0, $bmp.Size)
[Win32API]::SetWindowPos($h, [IntPtr](-2), 0, 0, 0, 0, $flags) | Out-Null  # 取消置顶
$out = Join-Path $PSScriptRoot "..\_live_shot.png"
$bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
Write-Host ("saved: " + $out + " (" + $w + "x" + $ht + ")")