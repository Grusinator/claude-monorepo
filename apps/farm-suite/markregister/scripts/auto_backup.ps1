# Daily backup for the scheduled task (see scripts/planlaeg_backup.ps1): database, Caddy's CA and .env
# into a folder OUTSIDE the repo, so cleaning up a checkout never takes the backups with it.
# The folder holds every key (2FA, certificates): keep a copy on another disk too.
param(
    [string]$Out = (Join-Path $env:USERPROFILE "markregister-backups"),
    [int]$Keep = 30
)
$app = Split-Path -Parent $PSScriptRoot
$env:Path = "C:\Program Files\Docker\Docker\resources\bin;$env:Path"
New-Item -ItemType Directory -Force $Out | Out-Null
$log = Join-Path $Out "backup.log"
Set-Location $app
"$(Get-Date -Format s) start ($app)" | Add-Content -Encoding utf8 $log
$env:PYTHONIOENCODING = "utf-8"
$free = [math]::Round((Get-PSDrive C).Free / 1GB, 1)
"fri plads på C: $free GB" | Add-Content -Encoding utf8 $log
# backup.py needs only the standard library. Run from the scheduled task, the venv's launcher
# answered "No Python at ..." (code 103) every time (2026-12-10/11), so other Pythons are tried too:
# the venv's base interpreter (pyvenv.cfg "home"), then the Windows py launcher.
$pythons = @((Join-Path $app ".venv\Scripts\python.exe"))
$cfg = Join-Path $app ".venv\pyvenv.cfg"
if (Test-Path $cfg) {
    $home_ = (Get-Content $cfg | Where-Object { $_ -match '^home\s*=' }) -replace '^home\s*=\s*', ''
    if ($home_) { $pythons += (Join-Path $home_.Trim() "python.exe") }
}
if (Get-Command py -ErrorAction SilentlyContinue) { $pythons += "py" }
# Up to three tries, two minutes apart: on 2026-12-10 the first run failed at once ("No Python at",
# code 103) while C: was full, and a later run by hand worked.
for ($try = 1; $try -le 3; $try++) {
    $code = 1
    foreach ($py in $pythons) {
        $output = & $py scripts\backup.py --out $Out --keep $Keep 2>&1
        $code = $LASTEXITCODE
        if ($code -ne 103) { "python: $py" | Add-Content -Encoding utf8 $log; break }
        "ikke fundet: $py" | Add-Content -Encoding utf8 $log
    }
    $output | ForEach-Object { "$_" } | Add-Content -Encoding utf8 $log
    if ($code -eq 0) { break }
    "forsøg $try fejlede (kode $code)" | Add-Content -Encoding utf8 $log
    if ($try -lt 3) { Start-Sleep -Seconds 120 }
}
"$(Get-Date -Format s) slut, kode $code" | Add-Content -Encoding utf8 $log
exit $code
