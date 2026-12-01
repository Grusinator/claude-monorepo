# 11: Testing and commissioning

Tick these off per collar. Keep a copy per collar ID.

## Software (no hardware)
- [ ] `cd server; .\.venv\Scripts\python -m pytest -q`: all tests pass. They cover the protocol,
      geometry, the welfare rules of the fence logic, and server end-to-end flows.
- [ ] `python -m flockfence.cli run --simulate`: virtual sheep appear, warnings and escapes show
      up in Events, and fence edits reach the virtual collars (no ⏳).

## Rehearse first
Run every Lab scenario once ([docs/15](15-testing-lab.md)) so you know what an escape, a cast sheep,
a flat battery or a radio gap looks like in the UI *before* it happens for real.

## Bench tests: collar (pulse module **unplugged**)

Tests 1–4 and 9 are automated by `python tools/collar_bench.py diag --port COMx`. The fence
behaviour (F1–F5 below) can be checked on the desk first with
`python tools/collar_bench.py walk --port COMx`. The real firmware gets scripted positions and you
hear the real buzzer.

| # | Test | Pass |
|---|---|---|
| 0 | Before power: RAK12501 in **slot D**, RAK1904 in **slot C**, slots A/B empty, **nothing on J10** [REQ-SAF-14] | ☐ |
| 1 | USB power only: `DIAG` shows `gnss ok 1`, `motion ok 1` | ☐ |
| 2 | Battery connected: `DIAG` batt within ±50 mV of a multimeter (calibrate `VBAT_DIVIDER`) | ☐ |
| 3 | Outdoors: `fix valid 1`, sats ≥ 8, hacc ≤ 3 m (L76K: HDOP ≤ 1.2) within 2 min of a cold start. Then let it sleep through one periodic interval: the next fix must come within about 10 s (hot start on backup power) [REQ-PWR-05] | ☐ |
| 4 | `BEEP` and `SWEEP` are clearly audible at 1 m with the pod closed. The UI's locate command beeps the collar [REQ-FUN-17] | ☐ |
| 5 | Base station + server running: collar appears in the UI and status updates every 10 min (`REPORT` forces one) [REQ-FUN-06] | ☐ |
| 6 | Assign a fence: within 1–2 reports the collar chirps twice, `FENCE` lists the corners, and the UI shows no ⏳ | ☐ |
| 7 | Change a setting in the UI and confirm `DIAG` shows the new cfg version after the next report | ☐ |
| 8 | Charging: panel in sun → battery voltage rises. Put the pack in a freezer bag in the fridge freezer (−5 °C) for 30 min → bq24074 CHG LED off (no charging when cold) [REQ-PWR-04] | ☐ |
| 9 | Shake the collar → `activity` rises in DIAG/UI. Leave it still for 10 min → GNSS goes to rest interval | ☐ |
| 10 | STIM line: with an LED + 1 k in place of HV1, `STIMTEST YES` (stimulus enabled in UI) lights the LED once for `pulse_ms`. Repeat within 4 s: no light (gap). Disarm in the UI, reboot, `STIMTEST YES`: refused (disarm persists) [REQ-SAF-12] | ☐ |
| 11 | **Pulse module connected, 500 Ω test load on electrodes**: measure the energy per [docs/10](10-animal-welfare-and-legal.md#measuring-the-pulse-required-before-enabling). E ≤ 0.2 J [REQ-SAF-16] | ☐ |
| 12 | Second channel (LED in place of HV1): unplug the pod-to-pod connector and feed the bottom pod's STIM core a steady 3.3 V from a bench supply (BAT+/GND from the pack). **The LED must not light at all** (no preamble). Remove U6 from its socket: still no light. Refit U6, bridge Q2 drain–source with a wire (simulated short), `STIMTEST YES`: one flash ≤ 1.1 s. **Never** bridge J11.1 to a supply while the MCU drives it [REQ-SAF-14] | ☐ |
| 13 | Water: closed collar at 0.5 m depth (bucket) for 30 min, then open and check it is dry [REQ-MEC-01] | ☐ |
| 14 | Boot test: LED in place of HV1, power-cycle the collar 20× (unplug the battery). The LED never lights [REQ-SAF-14] | ☐ |
| 15 | Cold and heat: overnight in a freezer at −20 °C, then boots, gets a fix, reports. Two hours in direct sun: still runs, no deformation [REQ-MEC-02] | ☐ |
| 16 | Drop: the closed collar from 1.5 m onto concrete, 6 orientations; still works and seals [REQ-MEC-04] | ☐ |
| 17 | Weigh the complete collar with strap: ≤ 600 g [REQ-MEC-03] | ☐ |
| 18 | Bench HIL: `collar_bench.py diag` and `walk` pass on the real firmware (wait 2 min after boot: stimulus hold-off) [REQ-FUN-15] | ☐ |

## Field tests: carry the collar yourself (stimulus **disabled**, or module unplugged)

| # | Test | Pass |
|---|---|---|
| F1 | Walk slowly toward the line: the tone starts about 10 m before it, pitch rises toward the line, event WARNING_START | ☐ |
| F2 | Stop: the tone pauses. Walk back inward: TURNED_BACK within about 10 s | ☐ |
| F3 | Walk through the line slowly: in learning mode no pulse (STIM_INHIBITED reason 2). ESCAPED event about 5 m outside, alert on your phone | ☐ |
| F4 | Walk back in more than 10 m: RETURNED event | ☐ |
| F5 | Stand under trees or next to a barn wall: no cues (poor fix). Check that the logs show hacc > 5 m | ☐ |
| F6 | Leave the collar still for 1 h+ outdoors: "No movement" alert (shows the inactivity alarm works) | ☐ |
| F7 | Draw a 1 ha fence on the map, or walk it with the phone, and assign it, all within 15 min [REQ-FUN-07] [REQ-BLD-04] | ☐ |
| F8 | Rehearse the season's scenarios in the Lab first; the UI is clearly marked TEST [REQ-FUN-14] | ☐ |

## Coverage walk
Carry a collar around the whole pasture with `report_interval_s = 60`. In the UI, check the
signal (RSSI) of each report. Anything better than about **−120 dBm with SNR > −10 dB** at SF9 is
reliable. Fix weak spots by raising the base antenna, or by moving the fence away from dead zones.
The far corner of every paddock must be reliable [REQ-RF-01].

## Commissioning on animals
1. Collars in **learning mode** for the whole training protocol ([docs/10](10-animal-welfare-and-legal.md)).
2. Enable stimulus per animal only where it is legal and after test 11 passes.
3. For the first two weeks, review each animal's events daily.
