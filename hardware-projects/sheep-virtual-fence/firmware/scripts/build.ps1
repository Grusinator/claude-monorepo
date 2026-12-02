# Build (and optionally flash) a FlockFence firmware.
#   build.ps1 collar                 # compile collar
#   build.ps1 collar -Port COM7      # compile + upload
#   build.ps1 base-station -Port COM8
#   build.ps1 supervisor -Programmer usbasp   # ATtiny85 pulse supervisor (needs ATTinyCore)
param(
    [Parameter(Mandatory = $true)][ValidateSet("collar", "base-station", "supervisor")][string]$Target,
    [string]$Port = "",
    [string]$Fqbn = "rakwireless:nrf52:WisCoreRAK4631Board",
    [string]$Programmer = ""
)
$ErrorActionPreference = "Stop"
$fw = Split-Path -Parent $PSScriptRoot
$sketch = Join-Path $fw $Target
$libs = Join-Path $fw "libraries"
$out = Join-Path $fw "build/$Target"

if ($Target -eq "collar" -and -not (Test-Path (Join-Path $sketch "secrets.h"))) {
    Write-Error "firmware/collar/secrets.h missing. Run: python tools/provision.py --id <n> --name <name>"
}

if ($Target -eq "supervisor") {
    $Fqbn = "ATTinyCore:avr:attinyx5:chip=85,clock=1internal,bod=2v7,millis=enabled"
    arduino-cli compile --fqbn $Fqbn --output-dir $out --warnings all $sketch
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ($Programmer) {
        arduino-cli burn-bootloader --fqbn $Fqbn -P $Programmer   # fuses: 1 MHz internal, BOD 2.7 V
        arduino-cli upload --fqbn $Fqbn -P $Programmer --input-dir $out $sketch
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    exit 0
}

arduino-cli compile --fqbn $Fqbn --libraries $libs --output-dir $out --warnings default $sketch
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($Port) {
    arduino-cli upload --fqbn $Fqbn -p $Port --input-dir $out $sketch
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "Flashed $Target to $Port. Open the serial monitor with:"
    Write-Host "  arduino-cli monitor -p $Port -c baudrate=115200"
}
