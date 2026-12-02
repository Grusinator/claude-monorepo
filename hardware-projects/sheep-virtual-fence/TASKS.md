# FlockFence: full task list

Legend: `[x]` done in this repository · `[ ]` still to do · **(you)** needs hands-on work by the
builder, with instructions linked.

## 1. Requirements and constraints
- [x] Use cases, users and presets per use case ([00](docs/00-use-cases.md))
- [x] Use cases: keep sheep inside a drawn boundary, warn with sound, optional pulse, live map, alerts
- [x] Constraints: no SIM, solar, Danish winter, durable, no custom PCB, cost vs ease ([01](docs/01-architecture.md))
- [x] Regulations identified: EU SRD radio band and duty cycle, animal-welfare law, battery safety ([06](docs/06-assembly-base-station.md#legal-note-eu), [10](docs/10-animal-welfare-and-legal.md))
- [ ] **(you)** Check the current legal status of electric stimulus with Fødevarestyrelsen before enabling it

## 2. Research
- [x] Prior art: Nofence (logic + solar collar), Halter / Vence / eShepherd (farm radio), Meshtastic hardware ([01](docs/01-architecture.md#prior-art-what-the-design-borrows))
- [x] Positioning options compared: GNSS vs RTK vs UWB vs LoRa ranging ([01](docs/01-architecture.md#positioning-gnss-rather-than-a-local-positioning-system), [12](docs/12-rtk-extension.md))

## 3. Architecture
- [x] Block diagram, data flow, collar state machine ([01](docs/01-architecture.md))
- [x] Radio protocol: encrypted, authenticated, replay-protected, fence/config sync ([14](docs/14-radio-protocol.md))

## 4. Components and BOM
- [x] Module selection with reasons and alternatives ([02](docs/02-bom.md))
- [x] Machine-readable BOM with prices ([hardware/bom.csv](hardware/bom.csv))
- [ ] **(you)** Order parts (≈ €130 per collar, ≈ €160 base station + server)

## 5. Power
- [x] Consumption model + month-by-month solar harvest at 56° N ([tools/power_budget.py](tools/power_budget.py), [03](docs/03-power-budget.md))
- [x] Cold-weather charging protection (bq24074 + NTC) and low-battery ladder in firmware
- [ ] **(you)** Measure real current per mode on your first collar and re-run the calculator

## 6. Wiring
- [x] Pin map, block wiring, cable colour code ([04](docs/04-wiring.md))
- [x] Buzzer driver perfboard (PB1) and pulse gate with hardware time limit (PB2)
- [ ] **(you)** Solder PB1 and PB2, crimp/solder the connectors ([05](docs/05-assembly-collar.md))

## 7. Mechanical
- [x] Parametric OpenSCAD enclosure: two pods, lids, strap loops, O-ring groove, gland, electrode cups, GNSS window, buzzer window ([flockfence_enclosure.scad](hardware/enclosure/flockfence_enclosure.scad))
- [x] Print settings, material choice, leak test ([PRINTING.md](hardware/enclosure/PRINTING.md))
- [x] SCAD renders without errors. Preview images in [hardware/enclosure/img](hardware/enclosure/img)
- [ ] **(you)** Measure your panel, pack and boards, set the SCAD parameters, export STLs, print
- [ ] **(you)** Test-fit on a sheep and adjust `neck_r`, the pod spacing and the strap length

## 8. Firmware
- [x] Collar: GNSS duty cycling, fence logic, audio, stimulus with layered limits, motion, battery ladder, watchdog, flash storage, LoRa sessions, serial console ([firmware/collar](firmware/collar))
- [x] Base station: transparent LoRa ↔ USB modem with duty-cycle guard ([firmware/base-station](firmware/base-station))
- [x] Build/flash scripts for arduino-cli ([firmware/scripts](firmware/scripts))
- [x] Python mirror of the fence logic, with tests pinning the welfare rules ([collar_logic.py](server/flockfence/collar_logic.py))
- [x] Both firmwares compile cleanly with pinned libraries (RadioLib 7.8.1: 8.x changed the API)
- [x] Hardware-in-the-loop test mode in the firmware (SIM / FIX / SIMFENCE / BATT / RADIO OFF / STATE)
- [ ] **(you)** Flash, run `tools/collar_bench.py diag` and `walk`, then bench tests 1–13 ([11](docs/11-testing-and-commissioning.md))

## 9. Server, UI, tools
- [x] FastAPI server, SQLite, serial bridge, WebSocket live map ([server/](server))
- [x] Web UI: live map, collar list and detail, settings, commands, events and alerts
- [x] Fence tools: draw on satellite map, walk with phone GPS (averaged corners, auto-trace + simplify), GeoJSON/KML import/export, validation (crossing edges, size)
- [x] Alerts: escape, return, low battery, GNSS lost, offline, **no movement** (cast-sheep warning). ntfy push / webhook
- [x] Provisioning tool: per-device key derivation, secrets.h generation, registration ([tools/provision.py](tools/provision.py))
- [x] **Lab** (🧪 tab): virtual collars on the real protocol, 8 one-click scenarios, per-collar faults (GPS, radio loss, out of range, power, battery drain), click-to-move / teleport, true-vs-reported positions, mixed mode with a real base station ([15](docs/15-testing-lab.md))
- [x] Bench tool `tools/collar_bench.py`: automated bench checklist, scripted HIL scenarios (real firmware or Python mirror), base station sniffer
- [x] Use-case presets (never enable the stimulus), first-run setup checklist, warning before assigning a fence with sheep outside it
- [x] UI tested in the browser (desktop + phone). Fixed lost clicks and wiped forms during live updates, phone header, stale-asset caching
- [x] Automated tests (62): protocol, geometry, fence-logic welfare rules, end-to-end sync, API, lab scenarios, bench scenarios
- [x] systemd service file ([server/deploy](server/deploy))
- [ ] **(you)** Install on a Raspberry Pi ([08](docs/08-server-setup.md)), set up ntfy and Tailscale

## 10. Security
- [x] ChaCha20-Poly1305 per-device keys derived from a server master key
- [x] Replay protection (monotonic counters persisted on both sides)
- [x] Admin token for all changes, and remote access via Tailscale instead of port forwarding
- [ ] **(you)** Back up `server/.env` (master key) offline

## Design verification (before ordering)
- [x] Worst-case SPICE of the pulse gate and buzzer driver with ngspice, 500+ corner runs ([hardware/sim](hardware/sim), [16](docs/16-design-verification.md))
- [x] FMEA of the stimulus path, pessimistic winter power budget, radio link budget, pin audit ([16](docs/16-design-verification.md))
- [x] Datasheets read (AO3400A, 74LVC1G17, 74HC14, RAK4631/19007/12500/1904 + RAK19007 schematic). Found the slot A UART conflict on STIM (F5) and fixed it: GNSS slot C, accelerometer slot D
- [x] Iterated the pulse gate rev1 → lockout → rev2 → **rev3: two channels (main MCU + ATtiny85 supervisor) in series, request preamble**. Passes all 14 co-simulated scenarios × corners ([04](docs/04-wiring.md), [16](docs/16-design-verification.md))
- [x] Supervisor firmware ([firmware/supervisor](firmware/supervisor)) + Python model + tests (fuzzing, crash loop, channel agreement)
- [x] Firmware: 2 min boot hold-off, daily count in flash, rolling limits 3/2 min and 10/h, request preamble
- [x] Requirements doc ([17](docs/17-requirements.md)), traceability tool + matrix ([18](docs/18-traceability.md)): 54/54 requirements verified as planned, 85 automated tests
- [x] Cost-down and mesh study ([19](docs/19-cost-down-and-mesh.md))
- [x] ATTinyCore installed; supervisor compiles (`build.ps1 supervisor`): 2.2 KB flash, 175 B RAM
- [ ] **(you)** Flash the supervisor with a USBasp or an Arduino as ISP (`build.ps1 supervisor -Programmer usbasp`), then bench test 12
- [ ] **(you)** KiCad schematic of docs/04 + electrical rules check
- [ ] **(you)** First article: PPK2 currents, LED pulse test with scope, boot test, freezer/sun/dunk/drop

## 11–13. Build, flash, test
- [x] Collar assembly guide with checkpoints ([05](docs/05-assembly-collar.md))
- [x] Base station assembly and installation guide ([06](docs/06-assembly-base-station.md))
- [x] Flashing and provisioning guide ([07](docs/07-firmware-flashing.md))
- [x] Boundary setup guide ([09](docs/09-boundary-setup.md))
- [x] Bench, field and coverage test checklists ([11](docs/11-testing-and-commissioning.md))
- [ ] **(you)** Build the base station and do the coverage walk
- [ ] **(you)** Build collar #1 and pass bench + field tests (carried by you)
- [ ] **(you)** Measure the pulse energy into 500 Ω before any stimulus use

## 14. Safety, welfare, compliance
- [x] Welfare design rules and hard limits, training protocol, unsuitable animals, breakaway ([10](docs/10-animal-welfare-and-legal.md))
- [x] Defaults: learning mode ON, stimulus OFF. Sound-only build documented
- [x] HV and lithium safety notes
- [ ] **(you)** Training period alongside a physical fence. Review the per-animal data daily

## 15. Operations
- [x] Troubleshooting and maintenance schedule ([13](docs/13-troubleshooting.md))
- [x] RTK survey extension and dual-band collar upgrade path ([12](docs/12-rtk-extension.md))

## Known limitations / ideas for v2
- No over-the-air firmware updates (USB needed). BLE DFU could be added.
- One polygon per collar (no exclusion zones inside the paddock yet). The protocol has room for a "zone type" field.
- Single-channel base station. Past about 150 collars, add a second base on another g3 frequency, or move to LoRaWAN.
- The pulse module is a generic part. A purpose-built, energy-limited stimulus circuit (capacitor discharge into a pulse transformer) would make the output predictable.
