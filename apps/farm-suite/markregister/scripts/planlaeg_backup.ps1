# Registers (or updates) the Windows scheduled task "markregister backup" for the current user: every day
# at 02:43, and as soon as the PC is on again if it was off or asleep then. No administrator rights needed.
# It runs scripts/auto_backup.ps1 from THIS checkout: run this script again if production moves elsewhere.
#   powershell -ExecutionPolicy Bypass -File scripts\planlaeg_backup.ps1
#   Unregister-ScheduledTask -TaskName "markregister backup"     # to remove it
$script = Join-Path $PSScriptRoot "auto_backup.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Daily -At "02:43"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries
Register-ScheduledTask -TaskName "markregister backup" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Daglig backup af markregister (database, CA, .env) til %USERPROFILE%\markregister-backups" -Force |
    Select-Object TaskName, State
