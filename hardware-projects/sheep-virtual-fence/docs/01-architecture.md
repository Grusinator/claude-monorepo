# 01: Architecture and design decisions

## Requirements (from the brief)

| Requirement | How it is met |
|---|---|
| Virtual fence for sheep | Collar holds the fence polygon locally and decides on its own, so it works even when the radio link is down |
| Sound when approaching the edge | Buzzer tone that rises in pitch as the sheep nears the boundary, and only while it moves outward |
| Stimulus ("tazer") when it leaves | Short, energy-limited pulse at the end of an ignored warning. Hardware time limit, firmware limits per event and per day. **Off by default** |
| GPS, or local positioning | u-blox M8 GNSS (GPS+Galileo+GLONASS+BeiDou) with SBAS/EGNOS. A local positioning system was considered and rejected (see below) |
| RTK optional | Used for **surveying** fence lines precisely. Not used on the collar (cost, power, radio bandwidth); see [12-rtk-extension](12-rtk-extension.md) |
| No SIM cards | LoRa point-to-point to your own base station on 869.525 MHz (EU SRD band g3, 10 % duty cycle) |
| Web server for incoming data | FastAPI + SQLite + Leaflet map UI on a Raspberry Pi or any PC |
| Easy boundary setup | Draw on a satellite map, or walk the line with a phone (with position averaging), or import GeoJSON/KML from an RTK survey |
| Solar, works in winter | 6 V 1.5 W panel, bq24074 charger with **temperature-qualified charging** (no lithium charging below 0 °C), 7 Ah battery kept warm against the neck |
| Durable case | ASA print, O-ring sealed, stainless hardware, conformal coat, desiccant, breakaway link |
| No custom PCB, low cost, easy assembly | RAK WisBlock plug-together modules + 2 small perfboards |

## Prior art (what the design borrows)

- **Nofence** (Norway): solar collar for sheep, goats and cattle. Its logic: the audio warning
  rises in pitch, stops if the animal turns, and a pulse comes only if the animal continues to the
  end of the warning. After a few pulses in one escape it stops stimulating and raises an alarm.
  FlockFence copies this behaviour because it is what has been studied for welfare. Nofence uses
  mobile data. We use LoRa instead.
- **Halter, Vence, eShepherd** (cattle): use farm towers or base stations instead of per-collar
  mobile plans. This is the model followed here.
- **Meshtastic and the RAK WisBlock ecosystem**: proven low-power nRF52840 + SX1262 hardware that
  needs no PCB design.

## Why these choices

### Positioning: GNSS rather than a local positioning system

| Option | Accuracy | Infrastructure | Collar power | Verdict |
|---|---|---|---|---|
| GNSS L1 + SBAS (u-blox M8) | 1.5–3 m | none | 25 mA when on, duty-cycled | **chosen** |
| GNSS L1/L5 dual band (e.g. u-blox M10/F10) | ~1 m | none | similar | good upgrade path |
| RTK on the collar | 2 cm | base + correction link | 70+ mA, about €200 | too costly. Corrections (~1 kB/s) do not fit in LoRa duty cycle |
| UWB anchors | 10–30 cm | powered anchors every 100–300 m | low | anchors around a whole pasture are impractical |
| LoRa/SX1280 ranging | 1–5 m | 3+ powered anchors | medium | more infrastructure for no real gain over GNSS |

A sheep is about 1.2 m long and the warning zone is 5–15 m deep, so 2–3 m GNSS accuracy is enough.
The firmware **refuses to stimulate** when the receiver reports poor accuracy (hAcc above 5 m by
default), so a bad fix can never cause a pulse.

### Radio: LoRa point-to-point, not LoRaWAN or cellular

- No SIM cards, no subscriptions, no cloud dependency.
- One base station (about €40 of radio) instead of a LoRaWAN gateway (€150–400), and no network
  server to run.
- It is two-way: the server pushes fence polygons and settings to collars in the receive window
  right after each uplink.
- **869.525 MHz (sub-band g3)** allows a **10 % duty cycle** and up to 500 mW ERP, against 1 % on
  the usual 868.1 MHz channels. That leaves plenty of airtime for fence downloads.
- SF9 / 125 kHz: about 2–5 km to a roof antenna, and about 250 ms airtime per 46-byte status packet.
- Upgrade path: the frame format is independent of the transport, so moving to LoRaWAN later only
  changes the radio layer.

### Compute: RAK WisBlock (RAK4631)

- nRF52840 sleeps at a few µA and the SX1262 is built into the module. Both are proven in
  Meshtastic.
- Modules plug together: GNSS, accelerometer and core snap onto the base with no soldering.
- The base board has a battery connector and a USB-C port for programming.
- Rejected: ESP32 boards (5–10× higher active and sleep current), Arduino plus separate LoRa
  modules (more wiring, more failure points).

### Power: bq24074 charger with a thermistor

The RAK19007 has its own solar charger, but it has **no temperature cut-off**. Charging lithium-ion
below 0 °C plates lithium and damages the cell for good. The Adafruit bq24074 board takes a
**6–10 V panel** and a **10 k NTC**, and pauses charging outside 0–45 °C. The battery sits in the
bottom pod against the sheep's throat, which is warm and insulated by wool, so in practice it stays
above freezing most of the time.

### Two pods on the collar

- **Top pod** (behind the ears): solar panel, GNSS antenna with a clear sky view, electronics,
  buzzer close to the ears.
- **Bottom pod** (throat): battery as counterweight (keeps the top pod upright), the pulse
  generator and the electrodes, where the wool is thinnest.
- Joined by a 4-core cable along the strap: BAT+, GND, STIM, THERM.

## Collar firmware behaviour

```
                   good fix & fence loaded
   ┌─────────────┐  d > near (30 m)   ┌──────────────┐
   │ SAFE        │◄──────────────────►│ NEAR         │  GNSS 1 Hz
   │ GNSS every  │                    │ silent       │
   │ 30 s / 15min│                    └──────┬───────┘
   └─────────────┘           d < warn (10 m) │ and moving outward
                                             ▼
                                     ┌──────────────┐  turned back / stopped 10 s
                                     │ WARNING      │──────────────► NEAR
                                     │ rising tone  │
                                     └──────┬───────┘
                  tone ≥ 5 s, d < 2 m, still moving out, hAcc OK, armed
                                             ▼
                                     ┌──────────────┐
                                     │ PULSE ≤1 s   │──► back to WARNING (pulse count +1)
                                     └──────┬───────┘
                       3 pulses in this event, or d < −5 m
                                             ▼
                                     ┌──────────────┐  back inside > warn for 3 fixes
                                     │ ESCAPED      │──────────────► NEAR (event RETURNED)
                                     │ silent, alarm│
                                     └──────────────┘
```

Rules that protect the animal (firmware: [`stimulus.cpp`](../firmware/collar/src/stimulus.cpp),
[`fence_logic.cpp`](../firmware/collar/src/fence_logic.cpp)):

1. **Always a warning before a pulse.** At least 5 s of tone, and only while moving outward.
2. **Never a pulse when the animal is turning back, standing still or already outside**
   (more than 5 m beyond the line).
3. **No pulse on a poor fix** (hAcc above 5 m, fewer than 6 satellites, or a stale fix).
4. **At most 3 pulses per escape event and 20 per day.** After that the collar goes silent and
   raises an ESCAPED alarm for a human to deal with.
5. **At least 5 s between pulses.** A pulse lasts at most 1000 ms in firmware.
   **Two independent channels** in hardware (PB2 rev3): an ATtiny85 supervisor in series with the
   main MCU's switch enforces its own limits (≤ 1.1 s, ≥ 4.5 s gap, rate and daily caps, boot
   hold-off), and ignores STIM unless it sees the request preamble ([docs/04](04-wiring.md), [docs/16](16-design-verification.md)).
6. **Learning mode** (sound only) and **stimulus disabled** are the defaults. Both change only by
   a deliberate setting from the server.
7. Watchdog: if the firmware hangs, the MCU resets, its pins float, and the pull-downs hold both
   gates off. After any reboot there is a 2-minute stimulus hold-off, and the daily count is
   restored from flash.
8. **No SIM, no subscription:** private LoRa point-to-point to the farm's own base station [REQ-RF-04].

## Data flow

```
collar ──STATUS every 10 min / EVENT at once──► base (raw bytes) ──USB serial──► server
       ◄──ACK / CONFIG / FENCE_CHUNK / COMMAND within 2 s receive window────────┘
```

- The base station is a dumb radio modem. All crypto and logic live on the collar and the server.
- Frames are encrypted and authenticated with **ChaCha20-Poly1305** using a per-device key.
  A monotonic counter protects against replay. See [14-radio-protocol](14-radio-protocol.md).
- When the collar reports a fence or config version that differs from the server's, the server
  sends the update in the next receive windows.

## Server

- `flockfence` Python package: FastAPI REST + WebSocket push, SQLite storage, serial bridge to
  the base station, alert senders (ntfy push to phone, generic webhook), and a simulator.
- Web UI: live map (OSM and satellite), sheep list with battery, signal and state, event log,
  fence editor (draw, walk, import/export GeoJSON), per-collar settings, commands
  (locate beep, disarm, force report).
- Access: admin token for anything that changes data. For remote access use Tailscale or a VPN
  rather than port forwarding.
