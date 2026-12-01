# Render every printable part to STL (needs OpenSCAD on PATH: winget install OpenSCAD.OpenSCAD)
#   export.ps1             Sound (v1): no electrode holes
#   export.ps1 -Stimulus   Sound + Stimulus option
param([switch]$Stimulus)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$scad = Join-Path $here "flockfence_enclosure.scad"
$out = Join-Path $here "stl"
New-Item -ItemType Directory -Force $out | Out-Null
$exe = (Get-Command openscad -ErrorAction SilentlyContinue).Source
if (-not $exe) { $exe = "C:\Program Files\OpenSCAD\openscad.exe" }
$parts = "top_base", "top_lid", "bottom_base", "bottom_lid", "gasket_top", "gasket_bottom"
for ($i = 0; $i -lt $parts.Count; $i++) {
    $p = $parts[$i]
    Write-Host "rendering $p ..."
    # numeric selector: avoids quote-escaping differences between PowerShell versions
    $el = if ($Stimulus) { "true" } else { "false" }
    & $exe -o (Join-Path $out "$p.stl") -D "part_index=$i" -D "electrodes=$el" $scad
    if ($LASTEXITCODE -ne 0) { throw "OpenSCAD failed on $p" }
}
Write-Host "STLs in $out"
