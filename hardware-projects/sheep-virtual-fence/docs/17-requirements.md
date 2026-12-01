# 17: Product requirements

What FlockFence must do, how well, and how each requirement is verified. Use cases and users are
in [docs/00](00-use-cases.md). Every requirement has an ID. Tests, simulations and manual
procedures cite those IDs, and `python tools/trace.py` builds the traceability matrix
([docs/18](18-traceability.md)) from them. A test fails if a requirement has no verification, or if
a test cites an ID that is not listed here.

**Priority:** Must = release blocker. Should = expected in v1, may slip with a written reason.
Could = later.
**Method:** T = automated test (pytest), S = circuit simulation (`hardware/sim/run.py`),
A = analysis or calculation (script or docs/16), I = inspection of the design or build,
M = manual test procedure (docs/11, docs/16 §8).

## Product scope and variants

| Variant | What | Status |
|---|---|---|
| **FlockFence Sound** | GPS tracking, virtual line with audio cue, alarms (escape, no movement, offline, battery). Pulse path not fitted, no electrode holes | **v1: build this** |
| FlockFence Sound + Stimulus | adds PB2 rev3 (two-channel pulse path) and electrodes | option for later, only where legal ([docs/10](10-animal-welfare-and-legal.md)) |

**v1 deployment:** a training pen with a physical fence close to the farm, plus off-site fields
within 2 km of the base station (most within 1 km). No off-site base station. RTK is not used on
collars. An RTK survey pole for drawing fences is a later option ([docs/12](12-rtk-extension.md)).

The same firmware runs both variants. REQ-SAF-06…10, REQ-SAF-16 and REQ-FUN-16 apply to the
Stimulus option. They stay verified in simulation and tests, so the option remains ready, but
v1 hardware does not fit PB2.

## Safety and welfare (SAF)

| ID | Pri | Requirement | Acceptance | Method |
|---|---|---|---|---|
| REQ-SAF-01 | Must | The stimulus is off by default and in learning mode. No preset or bulk action switches it on | new config has stim off and learning on; every preset leaves stim off | T |
| REQ-SAF-02 | Must | An audio warning always precedes a pulse | no pulse before `min_audio_ms` (≥ 3 s) of tone in the same approach | T |
| REQ-SAF-03 | Must | No cue (sound or pulse) on a poor fix | hAcc > 5 m (L76K: HDOP × 2.5 m > 5 m), < 6 satellites, or a fix older than 3 s: tone off, no pulse | T |
| REQ-SAF-04 | Must | No pulse more than 5 m outside the line. An escaped animal gets no further cues and an alarm is raised | ESCAPED after 3 pulses or more than 5 m out; silent until RETURNED | T |
| REQ-SAF-05 | Must | Firmware pulse limits | ≤ 1000 ms per pulse, ≥ 5 s gap, ≤ 3 per event, ≤ 3 per 2 min, ≤ 10 per hour, ≤ 20 per day | T |
| REQ-SAF-06 | Must | **Independent second channel** limits conduction whatever the main MCU does | any STIM pattern: ≤ 1.1 s per pulse, ≥ 4.5 s gap, ≤ 3 per 110 s, ≤ 10 per 55 min, ≤ 24 per 24 h | T, S |
| REQ-SAF-07 | Must | Boot hold-off | no pulse within 2 min of a main MCU reboot, or 60 s of a supervisor power-up | T, S |
| REQ-SAF-08 | Must | Pulse counts survive a reboot or crash loop | daily count persisted in flash; supervisor counts independent of the main MCU | T, I |
| REQ-SAF-09 | Must | A stuck, floating, toggling or noisy STIM line never gives a pulse | without the request preamble: zero conduction | T, S |
| REQ-SAF-10 | Must | A single component failure in the pulse path does not remove the limits | Q2 short: the supervisor still limits; Q3 short: the firmware still limits | S |
| REQ-SAF-11 | Must | No pulse on a low battery | refused below 3.35 V or at the critical power level | T |
| REQ-SAF-12 | Must | Remote disarm, which persists across reboots | CMD_DISARM delivered; `disarmed` stored in flash | T, M |
| REQ-SAF-13 | Must | Test environment isolation | alerts from Lab collars are marked TEST and never pushed to a phone | T |
| REQ-SAF-14 | Must | Nothing else drives the STIM or buzzer lines | GNSS UART (Serial1) used only by the GNSS in slot D; J10 empty; buzzer and STIM on J11; boot test: 20 power cycles with no STIM activity | I, M |
| REQ-SAF-15 | Must | Welfare alarm for a sheep that stops moving (cast sheep) | "No movement" alert after N reports without activity (default 6 = 1 h) | T |
| REQ-SAF-16 | Should | Pulse energy measured and within energizer-class limits before use on animals | HV1 output into 500 Ω measured with an HV probe: ≤ 0.2 J per burst, ≤ about 5 kV peak (docs/10) | M |

## Function (FUN)

| ID | Pri | Requirement | Acceptance | Method |
|---|---|---|---|---|
| REQ-FUN-01 | Must | Audio warning in a configurable zone inside the line, rising pitch toward the line | tone starts only when moving outward in the zone; pitch rises 600 → 3200 Hz | T |
| REQ-FUN-02 | Must | Detect turning back and stop the cue | TURNED_BACK event; tone off | T |
| REQ-FUN-03 | Must | ESCAPED / RETURNED events and alerts | event reaches the server; escape alert sent | T |
| REQ-FUN-04 | Must | Fence = one polygon of up to 64 vertices, validated | crossing edges and too-small areas rejected; chunked to collars | T |
| REQ-FUN-05 | Must | Fence and config sync to each collar, with versions and no resend loops | one radio session syncs both; duplicates ignored; a change to a fence of ≤ 24 vertices reaches 100 collars within 1 h (larger fences take longer because of the duty cycle) | T |
| REQ-FUN-06 | Must | Web UI: live map, collar list and detail, events | API serves devices and events; UI loads with cache-busted assets | T, M |
| REQ-FUN-07 | Must | Boundary setup tools: draw on map, walk with phone GPS, GeoJSON/KML import and export | parse, export, simplify walk points | T, M |
| REQ-FUN-08 | Must | Phone alerts with no SIM in the collar (ntfy / webhook) | alert delivered via the farm's internet | T |
| REQ-FUN-09 | Must | Offline alert when a collar is silent too long | "No contact" alert after `FLOCK_OFFLINE_MINUTES` | T |
| REQ-FUN-10 | Must | Low-battery alert and power ladder (economy, critical, hibernate) | events at each level; stimulus off at critical | T |
| REQ-FUN-11 | Should | Use-case presets (docs/00) | preset applies values and never enables the stimulus | T |
| REQ-FUN-12 | Should | First-run setup checklist | `/api/setup` lists 8 steps with status | T |
| REQ-FUN-13 | Should | Warn before assigning a fence with sheep outside it | dry run lists those sheep | T |
| REQ-FUN-14 | Should | Lab: virtual collars with fault injection, clearly marked as a test environment | scenarios produce the expected alarms; UI marks TEST | T, M |
| REQ-FUN-15 | Should | Bench hardware-in-the-loop test mode on the real firmware | bench scenarios pass on the firmware mirror and on hardware | T, M |
| REQ-FUN-16 | Must | Legit pulses are delivered in full by the hardware (Sound + Stimulus variant) | every firmware-allowed pulse fully on for its full width, at any battery ≥ 3.35 V and any MOSFET tolerance; both channels agree | T, S |
| REQ-FUN-17 | Should | Locate beep command (find a sheep) | command delivered; collar beeps | T, M |
| REQ-FUN-18 | Could | Fixed solar repeater for hilly or wooded sites (docs/19) | not in v1 | — |

## Power (PWR)

| ID | Pri | Requirement | Acceptance | Method |
|---|---|---|---|---|
| REQ-PWR-01 | Must | Average consumption with default settings ≤ 5 mA | power budget model | A, T |
| REQ-PWR-02 | Must | Runs all year in Denmark with typical weather (1.5 W panel, 7 Ah) | no month where the battery runs flat from full, typical derate | A, T |
| REQ-PWR-03 | Should | Pessimistic winter (shade or snow, cold or aged cells) covered by the winter preset | ≥ 60 days with zero sun at the winter preset | A, T |
| REQ-PWR-04 | Must | No charging below 0 °C | bq24074 with a 10k NTC on THERM; freezer test | I, M |
| REQ-PWR-05 | Must | Measured currents match the model within 30 % before field use | PPK2 measurement of sleep, GNSS and TX | M |

## Radio (RF)

| ID | Pri | Requirement | Acceptance | Method |
|---|---|---|---|---|
| REQ-RF-01 | Must | Range ≥ 1.5 km on open land with a 15 dB fade margin | link budget; coverage walk | A, T, M |
| REQ-RF-02 | Must | Legal on EU 869.4–869.65 MHz: ≤ 10 % duty cycle, ≤ 27 dBm ERP | collar worst case ≤ 2 %; base station firmware refuses to transmit past 330 s/h; ERP ≤ 27 dBm | A, T |
| REQ-RF-03 | Must | Encrypted and authenticated frames, with replay protection | tamper, wrong direction and replay rejected | T |
| REQ-RF-04 | Must | No SIM, no subscription, no third-party network needed | architecture: private LoRa P2P to own base station | I |

## Mechanical and environment (MEC)

| ID | Pri | Requirement | Acceptance | Method |
|---|---|---|---|---|
| REQ-MEC-01 | Must | Waterproof | 30 min at 0.5 m depth, no water inside | M |
| REQ-MEC-02 | Must | Operates −20 to +50 °C | freezer and sun tests; boots, charges correctly | M |
| REQ-MEC-03 | Must | Collar mass ≤ 600 g (≤ 1.5 % of a 40 kg ewe) | mass estimate; weighing | A, M |
| REQ-MEC-04 | Should | Survives a 1.5 m drop on concrete | drop test, 6 orientations | M |
| REQ-MEC-05 | Should | UV and weather resistant materials (ASA or PETG, ETFE panel, stainless fixings) | BOM inspection | I |

## Cost, build and maintenance (CST, BLD)

| ID | Pri | Requirement | Acceptance | Method |
|---|---|---|---|---|
| REQ-CST-01 | Should | Collar BOM ≤ €140 (Sound + Stimulus), ≤ €125 (Sound) at one-off prices | sum of `hardware/bom.csv` | A, T |
| REQ-CST-02 | Could | "Lite" collar ≤ €90 (docs/19) | design study | A |
| REQ-BLD-01 | Must | No custom PCB: modules, perfboard and hand soldering only | BOM and wiring inspection | I |
| REQ-BLD-02 | Must | Everything needed to build is in the repo: BOM, wiring, STL source, firmware, server, docs | repository inspection | I |
| REQ-BLD-03 | Must | Firmware builds reproducibly with pinned libraries | `build.ps1 collar` compiles | M |
| REQ-BLD-04 | Should | A 1 ha boundary can be set up in ≤ 15 min | timed setup with draw or walk tools | M |

## Changes in this revision
- **Added** REQ-SAF-06…10 and REQ-FUN-16 after the design verification ([docs/16](16-design-verification.md)):
  the RC pulse gate (rev1) failed worst case, and a passive circuit cannot meet the rate limits.
  Replaced by PB2 rev3, a two-channel design with an independent supervisor MCU.
- **Added** REQ-SAF-14 after reading the RAK datasheets: slot A carries the UART pins that are
  also STIM and the buzzer.
- **Added** REQ-SAF-05 rolling limits (3 per 2 min, 10 per hour) so the firmware and supervisor agree.
