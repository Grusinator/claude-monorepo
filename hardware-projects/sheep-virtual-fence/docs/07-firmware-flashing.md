# 07: Firmware: build, provision, flash

Both firmwares are Arduino sketches for the **RAKwireless nRF52 board package**, built with
`arduino-cli`. Prefer the IDE? Arduino IDE 2 works too: add the RAK board-manager URL from
`firmware/scripts/setup-arduino.ps1`, install the same libraries, and copy
`firmware/libraries/FlockRadio` into your Arduino `libraries` folder.

## One-time setup (Windows PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File firmware/scripts/setup-arduino.ps1
```

This installs `arduino-cli` (via winget), the `rakwireless:nrf52` core, and the libraries,
pinned to the versions the firmware was compiled against: **RadioLib 7.8.1** (8.x changed the
API), **SparkFun u-blox GNSS Arduino Library 2.2.29** and **Crypto 0.4.0** (Rhys Weatherley).
A clean build reports about 171 kB flash (20 %) for the collar and 83 kB for the base station.

## Server keys first

Each collar's encryption key is derived from the server's master key, so set up the server once
before flashing any collar:

```powershell
cd server
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt
python -m flockfence.cli init      # creates server/.env with FLOCK_MASTER_KEY (back it up!)
cd ..
```

If you lose `server/.env`, every collar has to be re-provisioned and re-flashed.

## Per collar

```powershell
python tools/provision.py --id 1 --name "Dolly"     # writes firmware/collar/secrets.h + registers in the DB
powershell -File firmware/scripts/build.ps1 collar -Port COM7
```

Find the port in Device Manager, or run `arduino-cli board list`. If the upload fails, **double-tap
the reset button** on the RAK19007 to enter the bootloader (a new drive appears), then retry.

Then open the serial monitor:

```powershell
arduino-cli monitor -p COM7 -c baudrate=115200
```

Type `DIAG` to check the GNSS, accelerometer, battery and configuration, or run the automated
version: `python tools/collar_bench.py diag --port COM7`. Then run the bench scenarios with fake
GPS on the real firmware: `python tools/collar_bench.py walk --port COM7` ([docs/15](15-testing-lab.md)).
Other console commands: `STATE`, `BEEP`, `SWEEP`, `REPORT`, `FENCE`, `STIMTEST YES` (bench only,
see docs/11), `FACTORYRESET`, and the test-mode commands `SIM ON|OFF`, `FIX`, `NOFIX`, `SIMFENCE`,
`BATT`, `RADIO ON|OFF` ([docs/15](15-testing-lab.md#console-test-commands-firmware)).

## Base station

```powershell
powershell -File firmware/scripts/build.ps1 base-station -Port COM8
```

## Pulse supervisor (ATtiny85)
Only for the Sound + Stimulus variant. Program the chip **before** fitting it in its socket.
You need a USBasp (about €3), or an Arduino Uno flashed with the "ArduinoISP" example.

```powershell
arduino-cli config add board_manager.additional_urls http://drazzy.com/package_drazzy.com_index.json
arduino-cli core update-index; arduino-cli core install ATTinyCore:avr
powershell -File firmware/scripts/build.ps1 supervisor                       # compile only
powershell -File firmware/scripts/build.ps1 supervisor -Programmer usbasp    # fuses + flash
# Arduino as ISP instead: -Programmer arduinoasisp (and add -p COMx to the upload line in build.ps1)
```

Check: power the chip from 3.7 V with an LED on pin 6 (EN). Nothing may light for the first 60 s
after power-up. Then send the request pattern with a push button: it is hard to hit by hand, which
is the point. On the bench the collar's `STIMTEST YES` does it for you ([docs/11](11-testing-and-commissioning.md)).

## Calibrate the battery reading (once per batch of boards)

Measure the battery with a multimeter and compare it with `batt` in `DIAG`. Adjust
`VBAT_DIVIDER` in `firmware/collar/config.h` (new = old × meter / DIAG), then rebuild.

## Changing radio region
`LORA_FREQ_MHZ` lives in `firmware/collar/config.h` **and** `firmware/base-station/base-station.ino`.
Change both, and respect your region's duty-cycle rules.

Reproducible build: libraries are pinned in `firmware/scripts/setup-arduino.ps1`, and `build.ps1 collar` must compile cleanly [REQ-BLD-03].

## Updating firmware later
Firmware updates need USB, because over-the-air LoRa updates are not supported. The bootloader
also supports BLE DFU via the nRF Connect app, but that is not enabled in this firmware.
Settings and fences survive reflashing because they are stored in flash.
