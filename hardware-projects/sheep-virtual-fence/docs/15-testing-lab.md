# 15: Testing without (and with) hardware: the Lab and the bench tool

There are four layers of testing. Use them in this order: each one catches problems before they
reach a sheep.

| Layer | What it tests | Needs | Command |
|---|---|---|---|
| 0. Design verification | the circuits on paper: SPICE worst case, FMEA, budgets | nothing | `hardware/sim/run.py`, [docs/16](16-design-verification.md) |
| 1. Unit + end-to-end tests | protocol, geometry, welfare rules, server flows, lab scenarios | nothing | `pytest` |
| 2. **Lab** (mock devices) | the whole server + UI against virtual collars with injected faults | nothing | `run --simulate` |
| 3. **Bench HIL** (hardware in the loop) | the *real firmware* on a real collar, fed scripted positions | one collar on USB | `collar_bench.py walk` |
| 4. Field tests | GPS, radio range and sound outdoors | collar + base station | [docs/11](11-testing-and-commissioning.md) |

## 1. Automated tests

```powershell
cd server; .\.venv\Scripts\python -m pytest -q
```

The 85 tests include `test_lab.py` (every Lab scenario must produce the expected alarms) and
`test_bench_scenarios.py` (the bench scenarios pass on the Python mirror of the firmware).

## 2. The Lab: virtual collars with fault injection

```powershell
python -m flockfence.cli init-demo
python -m flockfence.cli run --simulate          # open http://localhost:8080 → 🧪 Lab tab
```

While the Lab runs, the UI is clearly marked as a **test environment**: striped header, yellow
banner, "🧪 TEST" in the tab title, and a "🧪 virtual" badge on every simulated collar (list, map and
detail). Alerts from virtual collars are prefixed "🧪 TEST:" and are **never sent to ntfy or the
webhook**, so in mixed mode a simulated escape can't wake you at night.

The virtual collars use **the real radio protocol and encryption** and the firmware's fence logic
and power ladder (mirrored in Python). The server cannot tell them apart from real collars, so
everything you see in the Flock, Fences and Events tabs is the real code path.

### Scenarios (one click)

| Scenario | What you should see |
|---|---|
| Calm day | resets everything: all SAFE, regular reports |
| Fence tester | one sheep keeps walking to the line: WARNING_START → TURNED_BACK, or ESCAPED. "learned %" rises if stimulus is on |
| Breakout | three sheep bolt through one edge: rising tone, PULSE (if armed), ESCAPED alert, later RETURNED |
| Cast sheep | one sheep stops moving: **"No movement" alert** after 6 reports |
| Winter battery | fast drain: LOW_BATTERY economy → critical ("armed" flag disappears: no stimulus) → HIBERNATE |
| Bad GPS (woodland) | degraded accuracy everywhere and one collar with no fix: no warnings at all, GNSS_LOST event, 📡✗ in the list |
| Radio dead zone | one collar out of range: **greyed marker, "no contact", offline alert after 2 min**. One with 60 % loss: irregular reports |
| Base station outage | nothing gets through for 3 minutes, then everything catches up |

### Per-collar controls
- **behaviour**: `graze`, `wander` (heads for the fence), `bolt` (runs through it), `rest` (no motion),
  `follow` (stays with the flock), `goto` (set with 📍 Move)
- **GPS quality**: `good`, `degraded` (6–14 m), `none`
- **loss**: probability that any frame is lost (uplink or downlink). **in range** off = nothing gets through
- **powered** off/on: the collar disappears, then reboots with a HELLO
- **batt / drain**: set the voltage directly, or drain it per simulated minute
- **📍 Move**: click the map and the sheep walks there (into the fence to test warnings)
- **⚡ Teleport**: jump instantly, like a GPS glitch or a sheep carried in a trailer
- **+ add sheep**: registers a new virtual collar with the first fence

The map shows each virtual sheep's **true position (◌)** with a dashed line to the **last
reported position (🐑)**. The gap shows what missing or late data looks like in practice.
**Speed** runs the simulation faster: the fence logic uses simulated time, so the welfare timings
(5 s of tone before a pulse, and so on) stay correct.

### Mixed mode (real base station + virtual collars)

```powershell
python -m flockfence.cli run --port COM8 --simulate
```

Real collars stay real. Add virtual sheep in the Lab to load-test the UI, or to rehearse
scenarios next to your actual flock. Delete them afterwards with *Remove*, then remove the device
in the Flock tab.

### Lab offline threshold
In lab-only mode the offline alarm fires after **2 minutes** (instead of `FLOCK_OFFLINE_MINUTES`),
so the dead-zone scenario shows results quickly.

## 3. Bench hardware-in-the-loop (real firmware, fake GPS)

The collar firmware has a **test mode** on the USB console. The real GNSS is ignored and positions
come from the PC. The real buzzer, pulse gate, power ladder and (optionally) radio all react.
`tools/collar_bench.py` drives it:

```powershell
# checklist: GNSS/accelerometer found, battery plausible, stimulus off by default, fence stored
python tools/collar_bench.py diag --port COM7

# scripted scenarios against the real firmware (~4 min for all)
python tools/collar_bench.py walk --port COM7
python tools/collar_bench.py walk --port COM7 --scenario cross --fence myfield.geojson
python tools/collar_bench.py walk --port COM7 --radio      # also transmit: events show up in the UI

# the same scenarios on the Python mirror (no hardware): checks the scenario definitions
python tools/collar_bench.py walk --virtual
```

| Scenario | Checks |
|---|---|
| approach_turn | tone starts in the zone, TURNED_BACK when it turns, no pulse |
| cross | learning mode: walks through, no pulse, ESCAPED about 5 m outside |
| return | RETURNED when walking back in, silent |
| poor_fix | 8 m accuracy: every cue stays off |
| stale | GPS stops mid-warning: tone stops within 3 s |
| standing | standing still near the line: no warning |

You hear the tone from the real buzzer during the run. With the **pulse module disconnected and
an LED + 1 kΩ on the STIM line**, you can also check the pulse output: enable stimulus for that
collar in the UI and run `cross` (the LED flashes at most 3 times).

### Console test commands (firmware)

| Command | Effect |
|---|---|
| `SIM ON` / `SIM OFF` | ignore / use the real GNSS |
| `FIX <lat> <lon> <hacc_m> <sats>` | inject one position (send at 1 Hz like a receiver) |
| `NOFIX` | inject an invalid fix |
| `SIMFENCE lat,lon lat,lon …` | load a fence into RAM only (a reboot restores the stored fence) |
| `BATT <mv>` / `BATT 0` | override / restore the battery reading (tests the power ladder) |
| `RADIO OFF` / `RADIO ON` | mute / unmute transmissions (bench without a base station) |
| `STATE` | one machine-readable status line |

Machine-readable log lines (parsed by the tool): `EVENT <code> arg <n> d=<m>`, `AUDIO <hz>`,
`PULSE result <code>`, `STATE …`.

### Base station sniffer (coverage walk)

```powershell
python tools/collar_bench.py sniff --port COM8     # stop the server first
```

It prints every received frame: collar ID, type, RSSI and SNR, and the decrypted content. Carry a
collar around the pasture with a laptop on the base station, or run it on the Pi over SSH.
