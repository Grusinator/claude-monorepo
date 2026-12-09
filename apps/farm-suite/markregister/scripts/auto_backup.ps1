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
$output = & (Join-Path $app ".venv\Scripts\python.exe") scripts\backup.py --out $Out --keep $Keep 2>&1
$code = $LASTEXITCODE
$output | ForEach-Object { "$_" } | Add-Content -Encoding utf8 $log
"$(Get-Date -Format s) slut, kode $code" | Add-Content -Encoding utf8 $log
exit $code
