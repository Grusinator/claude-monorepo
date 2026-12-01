# 19: Cost-down options, and should collars talk to each other?

## Where the money goes (collar, one-off prices, `hardware/bom.csv`)

| Group | € | Share |
|---|---|---|
| RAK4631 + RAK19007 + RAK12501 + RAK1904 + antenna | 51 | 42 % |
| Power: bq24074, 7 Ah pack, 1.5 W panel, NTC | 33 | 25 % |
| Mechanics: filament, glands, inserts, strap, O-ring, cable | 24 | 18 % |
| Pulse path (Sound + Stimulus only) | 13 | 10 % |
| Sound driver, perfboard, consumables | 4 | 3 % |
| **Total** | **≈ 122** (Sound only ≈ 109) | |

The electronics modules are the only big lever. Power is already close to the minimum for winter
(REQ-PWR-02/03), so a smaller pack or panel only moves the cost into a failed winter.

## Option A: "Lite" collar on a Heltec Mesh Node T114 [REQ-CST-02]

| Part | Replaces | € (approx.) |
|---|---|---|
| Heltec Mesh Node T114 (nRF52840 + SX1262, solar input 5–6.5 V, 11 µA deep sleep, 2.54 mm headers) | RAK4631 + RAK19007 (31) | 17 |
| Quectel L76K GNSS module (Heltec accessory) | RAK12501 (11) | 8 |
| LIS3DH breakout | RAK1904 (6) | 2 |
| **Electronics subtotal** | 48 | **27** |

Collar total **≈ €100** (Sound + Stimulus) or **≈ €88** (Sound), about −20 % against the RAK build (now ≈ €109 Sound). The nRF52840 and
SX1262 are the same chips, so the firmware, the radio protocol and the server stay as they are.

Trade-offs to accept or engineer around:
- **Fix quality.** Same L76K as the v1 collar now uses (RAK12501), so no change there. For the
  Stimulus option, a u-blox M10 with a real accuracy estimate is still the better choice.
- **Cold charging.** The T114's on-board charger has no documented NTC input. Keep the bq24074
  with its thermistor (REQ-PWR-04), or accept no winter charging protection.
- **Driver work:** an NMEA GNSS driver, a new pin map, and a GNSS power switch.
- **Wiring:** 2.54 mm headers make soldering easier than WisBlock connectors, but more wires mean
  more places to get it wrong.

**Recommendation:** build v1 on RAK. Run the Lite variant as a **Sound-only** study (the HDOP
limitation matters less without a pulse), and decide after a season of field data.

## Option B: smaller savings that don't hurt requirements
- **Mechanics:** buy inserts, screws and O-ring cord in bulk for 10 collars: about −€5 per collar.
- **Sound-only variant** for Denmark (legally required there anyway): −€13.
- **Base station:** a second T114 instead of RAK4631 + RAK19007 saves about €13 once per farm.

## Option C (rejected): ESP32 boards (Heltec Wireless Tracker, LilyGO T-Beam)
GNSS and LoRa on one board for about €30, but the ESP32's active and sleep currents are several
times higher than the nRF52840's. The winter energy balance (docs/16 §4) does not close on a
1.5 W panel.

## Should collars mesh (relay each other's messages)?

The idea: if collars relay for each other, could each collar use a cheaper, shorter-range radio,
or reach a sheep behind a hill?

**Short answer: no, not as a v1 feature, and it would not make the collar cheaper.**

1. **The radio is not the expensive part.** The SX1262 is about €3 of the core module. The T114
   includes LoRa at €17. A shorter-range chip (BLE is already in the nRF52840) saves nothing.
2. **It fails exactly when it is needed.** The animal that matters is the one that escaped, and
   it is by definition *away from the flock*. A mesh that depends on neighbours loses the outlier
   first. Long-range point-to-point reaches it directly.
3. **Power.** A relay must listen. The SX1262 draws about 5–6 mA in receive. Listening
   continuously would more than double the 4.2 mA average budget. Duty-cycled listening (channel
   activity detection) needs long preambles from every sender, which costs airtime and duty cycle
   (REQ-RF-02) on all collars.
4. **Duty cycle and latency.** Every relayed frame uses the relay's 10 % budget too, and fence
   sync (docs/09) already uses a large share of the base station's.
5. **Complexity and safety.** Routing, duplicate suppression and keys add failure modes to a
   welfare-critical system.

**What to do instead, for hilly or wooded farms:**
- Raise the base antenna (each doubling of height adds about 6 dB, see `tools/link_budget.py`).
- **A fixed solar repeater** [REQ-FUN-18, Could]: collar electronics without GNSS on a post, with
  a high antenna, relaying base ↔ collars. It is mains-free, always listening, and has a big
  panel, so the power objection does not apply. The protocol would need a repeater mode (store
  and forward with its own duty budget). This is a contained extension for v2.
- Optional, later: collars could carry a *neighbour count* (BLE beacons) for flock-cohesion
  alarms ("one sheep far from the others"). That is useful for welfare, without relaying traffic.

Sources: Heltec Mesh Node T114 product page (https://heltec.org/project/mesh-node-t114/),
Heltec Wireless Tracker page (https://heltec.org/project/wireless-tracker/), RAK datasheets
(docs.rakwireless.com: RAK4631, RAK19007, RAK12500, RAK12501, RAK1904).
