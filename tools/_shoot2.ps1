# 截取指定标题窗口的内容（PrintWindow API，不需要窗口置顶/前台，不打扰其他窗口）
# 用法: _shoot2.ps1 -Title 窗口标题关键字 -Out 输出路径
param(
    [string]$Title = "",
    [string]$Out = ""
)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class PW {
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdc, uint flags);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd, out RECT rect);
    public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
$p = $null
if ($Title -ne "") {
    $p = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -like "*$Title*" } | Select-Object -First 1
} else {
    # 默认：标题含“电费”字样的窗口（\u7535\u8d39 = 电费）
    $rx = [regex]"[\u7535\u8d39]"
    $p = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $rx.IsMatch($_.MainWindowTitle) } | Select-Object -First 1
}
if ($null -eq $p) { Write-Host "window not found"; exit 1 }
$hwnd = $p.MainWindowHandle
$r = New-Object PW+RECT
[PW]::GetWindowRect($hwnd, [ref]$r) | Out-Null
$w = $r.Right - $r.Left
$h = $r.Bottom - $r.Top
$bmp = New-Object System.Drawing.Bitmap($w, $h)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$hdc = $g.GetHdc()
$ok = [PW]::PrintWindow($hwnd, $hdc, 2)  # PW_RENDERFULLCONTENT
$g.ReleaseHdc($hdc)
$g.Dispose()
if ($Out -eq "") { $Out = Join-Path $PSScriptRoot "..\_live2.png" }
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
Write-Host ("PrintWindow ok=" + $ok + " saved: " + $Out + " (" + $w + "x" + $h + ")")