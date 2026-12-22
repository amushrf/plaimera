# Run interactively on Windows with Keil MDK 5. Never flash a board.
param([string]$UV4 = 'C:\Keil_v5\UV4\UV4.exe', [switch]$Screenshots)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
if (!(Test-Path $UV4)) { throw "Specify -UV4 with the path to UV4.exe" }
$out = Join-Path $root ("runs\keil-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $out | Out-Null
$projects = @(Get-ChildItem "$root\cases\legacy\case*\keil\*.uvprojx")
if ($projects.Count -ne 3) { throw "Expected three projects" }
if ($Screenshots) {
    Add-Type -AssemblyName System.Drawing
    if (!('KeilWindow' -as [type])) {
        Add-Type @'
using System;
using System.Runtime.InteropServices;
public class KeilWindow {
    [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr hwnd, out System.Drawing.Rectangle rect);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdc, uint flags);
}
'@ -ReferencedAssemblies System.Drawing
    }
}
foreach ($p in $projects) {
    $name = $p.BaseName
    $log = Join-Path $out "$name.log"
    # Build an isolated copy, so an old AXF or HEX cannot count as success.
    $tmp = Join-Path $out "$name\keil"
    New-Item -ItemType Directory -Path "$tmp\build" -Force | Out-Null
    Copy-Item "$root\cases\legacy\f407.*" $out -Force
    Copy-Item -LiteralPath $p.FullName -Destination $tmp
    Copy-Item -LiteralPath (Join-Path $p.DirectoryName 'legacy.c') -Destination $tmp
    $project = Join-Path $tmp $p.Name
    $job = Start-Process $UV4 -ArgumentList "-r `"$project`" -t $name -o `"$log`" -j0" -Wait -PassThru
    if ($job.ExitCode -notin 0,1) { throw "Build failed for $name. See $log" }
    foreach ($ext in 'hex','axf') {
        $file = Get-Item "$tmp\build\$name.$ext"
        if (!$file.Length) { throw "Empty $file" }
        Copy-Item $file.FullName $out
    }
    if (!(Test-Path $log)) { throw "Missing Keil build log for $name" }
    if ($Screenshots) {
        Start-Process $UV4 -ArgumentList "`"$project`""
        Read-Host "In $name open legacy.c and show the rebuild output. Keep the Keil window restored and press Enter"
        $windows = @(Get-Process UV4 | Where-Object { $_.MainWindowTitle -like "*$name*" })
        if ($windows.Count -ne 1) { throw "Keep one visible Keil window for $name" }
        $h = $windows[0].MainWindowHandle
        $rect = New-Object Drawing.Rectangle
        if (![KeilWindow]::GetClientRect($h,[ref]$rect)) { throw 'Cannot read window' }
        $bmp = New-Object Drawing.Bitmap($rect.Width,$rect.Height)
        $g = [Drawing.Graphics]::FromImage($bmp)
        $dc = $g.GetHdc()
        try { $ok = [KeilWindow]::PrintWindow($h,$dc,1) }
        finally { $g.ReleaseHdc($dc); $g.Dispose() }
        try {
            if (!$ok) { throw 'Window capture failed' }
            $bmp.Save("$out\$name.png",[Drawing.Imaging.ImageFormat]::Png)
        } finally { $bmp.Dispose() }
    }
}
Get-ChildItem $out -File | Get-FileHash | Export-Csv "$out\sha256.csv" -NoTypeInformation
Write-Host "Review build logs and any screenshots in $out"
