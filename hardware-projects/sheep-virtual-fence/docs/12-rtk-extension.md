# 12: RTK and precision extensions

## Summary

| Option | Accuracy | Extra cost | Where |
|---|---|---|---|
| Default: u-blox M8 + EGNOS (SBAS) | 1.5–3 m | — | collar |
| **RTK survey kit for drawing fences** | **2–3 cm** | €250–450 once | you, not the collar |
| Dual-band L1/L5 GNSS on the collar | about 1 m | +€15–30 per collar | collar upgrade |
| RTK on the collar | 2 cm | +€150–250 per collar, ×3 power | not recommended |

## Why not RTK on the collar?
1. **Power:** RTK receivers draw 60–100 mA continuously and need a continuous fix to keep RTK
   lock. That is 2–3× the collar's whole winter budget.
2. **Corrections bandwidth:** RTK needs about 500–1000 bytes per second of RTCM corrections. At SF9
   with a 10 % duty cycle, LoRa carries about 100 bytes per second shared by all collars, so it
   cannot carry the corrections.
3. **No benefit for this job:** a sheep's warning zone is 10 m deep. The fence does not get better
   when the sheep's position is known to 2 cm instead of 2 m.

## Where RTK helps: surveying the fence lines
A precise line matters most near hazards (roads, rivers, neighbours). Survey it once with RTK and
import it ([docs/09](09-boundary-setup.md#3-import-rtk-survey-qgis-google-earth-sw-maps)).

### Option A: one rover + network corrections (cheapest)
- **Rover:** a u-blox **ZED-F9P** board (e.g. ArduSimple simpleRTK2B or SparkFun GPS-RTK2)
  + multiband antenna on a 2 m pole, connected to a phone over Bluetooth (ESP32 BT module or the
  board's BT add-on). About €250–300.
- **Corrections:** NTRIP from a network service. In Denmark there are commercial networks
  (GPSnet.dk, Leica SmartNet, Trimble VRS Now), and some community casters exist
  (e.g. rtk2go, or Centipede in parts of Europe). Check what covers your farm.
- **App:** *SW Maps* (Android, free) does NTRIP, logs points and lines, and exports GeoJSON/KML.

### Option B: your own base station (no subscription)
- A second ZED-F9P + antenna fixed on the barn roof. Survey it in once (24 h), then stream RTCM
  over Wi-Fi from a small ESP32 NTRIP server, or run *str2str* (RTKLIB) on the FlockFence
  Raspberry Pi.
- The Pi can host the caster for the rover (`str2str -in serial://ttyACM1 -out ntripc://:2101/FARM`).
- You can share the corrections with other farm equipment (GPS steering on tractors, drones).
  The tractor autosteer project plans to use this same base: see
  [`../../autostyring/docs/02-arkitektur-og-integration.md`](../../autostyring/docs/02-arkitektur-og-integration.md).

### Survey workflow
1. Walk the line with the RTK pole, logging a point at each corner (fixed solution only).
2. Export as GeoJSON, then **Fences → Import**.
3. Check it on the satellite layer, then assign it to the collars.

## Collar upgrade: dual-band GNSS
L1/L5 receivers (e.g. **u-blox MAX-F10S**) reach about 1 m and resist multipath near buildings
and trees much better, at similar power to the M8. Breakout boards connect over I²C at the same
address (0x42) with the same UBX protocol, so `gnss.cpp` works largely unchanged. Wire the breakout
to the RAK19007 I²C pins (via a RAK13002 IO module, or the I²C pads) in place of the RAK12500, and
use an L1/L5 patch antenna.

## Local positioning instead of GNSS?
This was evaluated and rejected for open pasture ([docs/01](01-architecture.md#positioning-gnss-rather-than-a-local-positioning-system)):
UWB or LoRa ranging needs powered anchors around the whole pasture. It could make sense in small,
tree-covered paddocks where GNSS is poor. That would be a separate project.
