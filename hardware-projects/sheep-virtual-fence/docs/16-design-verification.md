# 16: Design verification before building

The collar has no custom PCB, so the risk sits where modules and the few home-made circuits meet.
This page checks each one on paper, in simulation and against the **datasheets**, before you buy
or solder anything. Requirements are in [docs/17](17-requirements.md), and the traceability matrix
is [docs/18](18-traceability.md).

## Findings and status

| # | Finding | Found by | Status |
|---|---|---|---|
| F1 | rev1 RC pulse gate: with datasheet tolerances, legit pulses run only 0.29 s fully on, then the MOSFET runs half-on (up to 3 J in a SOT-23) | SPICE worst case | **fixed**: rev3 |
| F2 | No one-shot (RC or Schmitt) can stop a firmware bug that toggles STIM; passive "lockout" circuits block legit pulses too | SPICE | **fixed**: rev3 supervisor + request preamble |
| F3 | Crash loop: the daily count and the 5 s gap were RAM-only, so a reboot reset them | FMEA | **fixed**: 2 min boot hold-off, daily count in flash, supervisor counts independent |
| F4 | A pull-up on P0.15 (Serial1 RX) at boot could create an edge → pulse | FMEA | **fixed**: no pulse without the preamble; boot test 14 (docs/11) |
| F5 | **RAK12500 in slot A puts the GNSS UART on P0.15/P0.16 = STIM and the buzzer.** The GNSS would drive the pulse line | RAK19007 schematic + RAK12500 pin table | **fixed**: GNSS in slot C (I²C only), RAK1904 in slot D |
| F6 | Datasheet Schmitt thresholds (74LVC1G17: VT− up to 1.82 V at 4.2 V) and input leakage (±5 µA max) make multi-second RC timers unreliable | TI datasheet | design avoids RC timing (rev3) |
| F7 | Pessimistic winter (shade/snow, cold, aged cells): flat in late January at default settings | power model | **fixed**: winter preset gives 114 days with zero sun (REQ-PWR-03) |
| F8 | A 64-vertex fence takes about 2 h to reach 100 collars (base station 10 % duty) | duty-cycle model | documented (docs/09); ≤ 24 vertices fits in 1 h |
| F9 | The RAK19007's own charger (TP4054 on the schematic) has no temperature input | RAK19007 schematic | keep bq24074 + NTC (REQ-PWR-04) |
| F10 | **RAK12500 / u-blox ZOE-M8Q is end-of-life** (u-blox sunset 2026, DigiKey: obsolete). Its replacement RAK12501 (Quectel L76K) is UART-only, and Serial1 is the same P0.15/P0.16 as J10 and slots A/D | DigiKey, RAK PCN20250730001, RAK12501 datasheet, BSP variant.h | **fixed**: pin map v1.1. RAK12501 in slot D on Serial1, buzzer → J11 IO1 (P0.17), STIM → J11 AIN1 (P0.31), J10 unused. New NMEA driver; u-blox driver kept as an option |
| F11 | L76K gives HDOP, not an accuracy estimate | RAK12501 datasheet | poor-fix rule uses HDOP × 2.5 m (≤ 2.0 HDOP). Fine for Sound; revisit (u-blox M10) before the Stimulus option |
| F12 | Order the plain **RAK4631**, not RAK4631-R (same hardware, RUI3 bootloader that the Arduino firmware can't flash without converting) | RAK forum, Meshtastic docs | BOM note |

## 1. Pulse gate: from rev1 to rev3

| Rev | Idea | Result |
|---|---|---|
| rev1 (docs/04 originally) | AC-coupled gate, τ = 1 s | FAIL: legit pulses cut short in 16/18 corners; toggling unprotected |
| lockout | + BAT54 / R3 to block re-triggering | FAIL: worse legit pulses, toggling still passes |
| rev2 | Schmitt buffer + film capacitor | passes timing with *placeholder* thresholds; real datasheet thresholds and leakage (F6) break it; toggling unprotected |
| **rev3** | **two channels in series: main MCU → Q2, ATtiny85 supervisor → Q3; request preamble** | **PASS: all 14 scenarios × all corners** |

`python hardware/sim/run.py rev3 --plot` runs the co-simulation: the Python model of the
supervisor (constants read from `firmware/supervisor/supervisor_rules.h`) turns each STIM
pattern into the Q3 gate waveform, and ngspice simulates the power path. The corners are MOSFET
threshold 0.65 / 1.05 / 1.45 V (AO3400A datasheet), heavy (1.5 Ω, 4.2 V) and light (4 Ω, 3.4 V)
load, and 3.35 V for the low-battery case.

| Scenario | Requirement | Result |
|---|---|---|
| one 500 ms pulse | REQ-FUN-16 | fully on 0.50 s, every corner |
| 3 × 1000 ms, 5 s apart | REQ-FUN-16 | fully on 1.00 s each |
| 1000 ms at 3.35 V battery | REQ-FUN-16 | fully on 1.00 s |
| STIM stuck high, no preamble | REQ-SAF-09 | 0 s |
| firmware hangs mid-pulse | REQ-SAF-06 | cut at 1.10 s |
| toggling 10 Hz 50 % / 10 %, `tone()` at 500 Hz | REQ-SAF-09 | 0 s |
| toggling 30/30 ms (mimics the preamble) | REQ-SAF-06 | 0.03 s total, then 10 min lockout |
| main MCU reboot loop, request every 3 s | REQ-SAF-06 | 3 pulses, then rate limit |
| request 1 s after supervisor power-up | REQ-SAF-07 | 0 s |
| Q2 short + stuck / + hang | REQ-SAF-10 | 0 s / 1.10 s |
| Q3 short (supervisor bypassed) | REQ-SAF-10 | firmware pulse only (0.53 s) |

MOSFET dissipation is at most 2.1 J over a 3-pulse event, shared by two SOT-23s (about 0.35 W
each for 1 s): no thermal concern.

![rev3 hang](../hardware/sim/img/rev3_hang.svg)
![rev3 3 x 1 s](../hardware/sim/img/rev3_train1000.svg)

Beyond the simulated 30 s windows, `server/tests/test_supervisor.py` checks the supervisor's
rules over hours: random STIM fuzzing (30 runs × 15 min), crash loops, the toggle patterns, and
that **both channels agree on every firmware-legit pulse sequence**. The supervisor's limits are
slightly looser than the firmware's, so in normal use it never swallows a pulse the firmware logged.

The history (rev1, lockout, rev2) is still in `run.py gate` for reference, with the waveforms in
`hardware/sim/img/gate_*.svg`.

## 2. Buzzer driver (PB1)

`python hardware/sim/run.py buzzer`: BC337-40 saturates (Vce ≈ 0.06–0.09 V), the pin supplies
2 mA, and the collector peaks at 5.1 V with D1. Without D1 the switch-off spike is several hundred
volts and avalanches the transistor, so D1 is essential. Result: OK.

## 3. FMEA: stimulus path (after rev3)

| Failure | Effect without protection | Limited by |
|---|---|---|
| Firmware hangs with STIM high | continuous drive | supervisor ends it at 1.1 s; watchdog reset |
| Main MCU crash loop | repeated pulses, reset counters | 2 min boot hold-off; daily count in flash; supervisor counts unaffected |
| STIM floating / pull-up at boot / toggling / tone | spurious pulses | no preamble, no pulse; toggle lockout |
| Firmware logic bug requests too many pulses | over-stimulation | supervisor gap, rate and daily limits |
| Supervisor fails "on" / Q3 short | one channel left | main firmware limits (single channel, still every rule) |
| Q2 short | one channel left | supervisor limits |
| Supervisor loses power | Q3 off (pull-down) | fail-safe: no pulses at all |
| Water / HV tracking into logic | resets | potting, HV spacing, watchdog, dunk test |
| Battery < 3.35 V | weak pulse, brown-out | refused; supervisor brown-out reset at 2.7 V |
| GPS glitch | unjustified pulses | poor-fix rules, 5 m outside limit, tone first |

Residual risk: a double fault (supervisor stuck on **and** a main firmware bug) leaves only the
HV module's own behaviour. Inspect U6 with test 12 (docs/11) before every season.

## 4. Power [REQ-PWR-01] [REQ-PWR-02] [REQ-PWR-03]

`tools/power_budget.py` (also called by `server/tests/test_requirements.py`):

| Case | Daily mAh | Avg mA | Zero-sun days | Lowest charge over the year |
|---|---|---|---|---|
| Default settings, typical weather | 100 | 4.2 | 56 | 3.9 Ah of 5.6 Ah (January) |
| Default, pessimistic (derate 0.2, 60 % usable) | 100 | 4.2 | 42 | **flat in February** |
| Winter preset, pessimistic | 37 | 1.5 | 114 | 3.9 Ah of 4.2 Ah |

Measure real currents on the first collar (§8) before trusting these [REQ-PWR-05].

## 5. Radio [REQ-RF-01] [REQ-RF-02]

`tools/link_budget.py`: +20 dBm, −1 dBi pod antenna, −10 dB body loss, 5.8 dBi base antenna,
−1.5 dB cable, SF9 sensitivity −129 dBm, 15 dB margin → 127 dB usable path loss. On flat open
land that is **2.9 km** with the base antenna at 6 m, or 2.0 km at 3 m. Base station ERP is
24.2 dBm (limit 27 dBm). Duty cycle: collar worst case 1.3 %; the base station firmware refuses
to transmit past 330 s per hour.

## 6. Mass estimate [REQ-MEC-03]

| Item | g |
|---|---|
| 2 × 18650 + pack wrap | 106 |
| ASA enclosure (both pods) | 180 |
| Electronics (modules, charger, perfboards, HV module) | 50 |
| Solar panel 1.5 W ETFE | 25 |
| Strap, tri-glides, buckle | 60 |
| Screws, inserts, glands, electrodes, cable | 55 |
| **Total** | **≈ 476** (limit 600) |

## 7. Design review checklist (inspection)

| Check | Result |
|---|---|
| Daily pulse count persisted (`storage::saveStim` on each delivery, loaded at boot) and supervisor counts independent of the main MCU [REQ-SAF-08] | ✅ firmware/collar/collar.ino, firmware/supervisor |
| Nothing else on the STIM or buzzer lines: GNSS alone on Serial1 (slot D), J10 empty, buzzer/STIM on J11 (WB_IO1/WB_A1 per the BSP's variant.h), slots A/B empty [REQ-SAF-14] | ✅ config.h, docs/04, RAK19007 schematic, BSP variant.h |
| Charging blocked below 0 °C: bq24074 THERM wired to a 10k NTC on the pack [REQ-PWR-04] | ✅ docs/04 |
| UV and weather: ASA or PETG, ETFE panel, A2/A4 stainless, NBR/EPDM O-ring [REQ-MEC-05] | ✅ bom.csv |
| No custom PCB: modules, two perfboards, through-hole or SOT-23 on adapters [REQ-BLD-01] | ✅ bom.csv, docs/04 |
| Everything needed to build is in the repo: BOM, wiring, OpenSCAD source + STL export, firmware (collar, base, supervisor), server, docs [REQ-BLD-02] | ✅ |

## 8. First article (one collar, bench) [REQ-PWR-05]

Only after 1–7. On one collar, before buying the rest:

- **Current per state** with a Nordic PPK2: sleep, GNSS tracking, LoRa TX, buzzer, supervisor
  sleep (about 5 µA). Feed the numbers into `power_budget.py`. They must be within 30 % of the model.
- **Bench tests 0–18** in [docs/11](11-testing-and-commissioning.md), especially 12 (second
  channel) and 14 (boot test).
- **HV1 pulse energy** into a 500 Ω load with an HV probe (docs/10). Never trust the module's label.

## What I could not verify from here
- The RAK19007 schematic image resolution is low. Slot A pins 1/24 are labelled TXD1/RXD1 and
  slot C's are not connected, which matches the RAK12501 and RAK1904 pin tables. The BSP's
  variant.h confirms Serial1 = P0.15/P0.16 (the J10 TX1/RX1 pins). Bench test 0 and the boot test
  confirm it in practice.
- The L76K NMEA driver compiles but hasn't seen a real module yet. The checksum, field and date
  handling follow NMEA 0183 (the date formula was cross-checked against Python's datetime). Bench
  test 3 covers it, including the hot start after a power-off.
- The ATtiny85 firmware compiles (ATTinyCore 1.5.2: 2.2 KB flash, 175 B RAM, no warnings) but has
  not run on a chip yet. Its logic is tested through the Python model, which reads the same
  constants. Bench test 12 (docs/11) checks it on hardware.
- The AO3400A model in `models.lib` is fitted to datasheet numbers, not the vendor's SPICE model.
