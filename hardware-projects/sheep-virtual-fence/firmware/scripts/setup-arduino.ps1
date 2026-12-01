# Installs arduino-cli (if needed), the RAKwireless nRF52 board package and the libraries.
# Run once:  powershell -ExecutionPolicy Bypass -File firmware/scripts/setup-arduino.ps1
$ErrorActionPreference = "Stop"

if (-not (Get-Command arduino-cli -ErrorAction SilentlyContinue)) {
    Write-Host "arduino-cli not found. Installing with winget..."
    winget install --id ArduinoSA.CLI -e --accept-source-agreements --accept-package-agreements
    Write-Host "Open a new terminal so arduino-cli is on PATH, then run this script again."
    exit 1
}

$rakIndex = "https://raw.githubusercontent.com/RAKWireless/RAKwireless-Arduino-BSP-Index/main/package_rakwireless_index.json"

arduino-cli config init --overwrite | Out-Null
arduino-cli config add board_manager.additional_urls $rakIndex
arduino-cli core update-index
arduino-cli core install rakwireless:nrf52

# Libraries, pinned to the versions the firmware was compiled against.
# RadioLib 8.x changed the begin() API: stay on 7.x unless you port radio_link.cpp.
arduino-cli lib install "RadioLib@7.8.1"
arduino-cli lib install "SparkFun u-blox GNSS Arduino Library@2.2.29"
arduino-cli lib install "Crypto@0.4.0"

Write-Host ""
Write-Host "Done. Boards:"
arduino-cli board listall rakwireless
