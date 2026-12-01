# FlockFence: a DIY virtual-fence collar for sheep

A solar-powered GPS collar that keeps sheep inside a boundary you draw on a map.
When a sheep walks toward the edge it hears a **rising tone**. If it turns back, the tone stops.
If it keeps going through the whole warning, the collar can give a **short, energy-limited
electric pulse**. The pulse is **off by default** and legal only where your local rules allow it;
see [docs/10-animal-welfare-and-legal.md](docs/10-animal-welfare-and-legal.md).

The collars talk over **LoRa (869.525 MHz, licence-free, no SIM cards)** to one base station
on your farm. The base station feeds a small **web server** with a live map, a fence editor
(draw on a map or walk the line with your phone), alerts and per-collar settings.

The design is inspired by Nofence (audio-then-pulse logic, solar collar) and by Halter and Vence
(farm-local radio instead of mobile data).

```
   ☀ solar 6 V                                         ┌───────────────────────────┐
 ┌──────────────── collar (×N) ────────────┐   LoRa    │ base station (barn roof)  │
 │ RAK4631 nRF52840+SX1262 ◄─ RAK12501 GPS │ 869.5 MHz │ RAK4631 + 5.8 dBi antenna │
 │ LIS3DH motion · buzzer · bq24074 charger│ ◄───────► │      │ USB                │
 │ ── cable ── bottom pod: 2×18650 + pulse │  2–5 km   │ Raspberry Pi: FlockFence  │
 └─────────────────────────────────────────┘           │ server (FastAPI + SQLite) │
                                                       └─────────────┬─────────────┘
                                                      browser/phone  │ LAN / Tailscale
                                                     map · fences · alerts (ntfy)
```

## Key numbers

| | |
|---|---|
| Collar parts cost | **≈ €120–145** per collar (see [BOM](docs/02-bom.md)) |
| Base station + server | **≈ €150–210** once per farm |
| Position accuracy | 1.5–3 m (GPS + EGNOS/SBAS). RTK is used for surveying fences, see [docs/12](docs/12-rtk-extension.md) |
| Radio range | 2–5 km line-of-sight with the base antenna on a roof |
| Power | 6 V 1.5 W panel + 7 Ah battery. Danish December is slightly negative, and a full battery bridges it with months to spare, or about 56 days with no sun at all ([power budget](docs/03-power-budget.md)) |
| Collar weight | about 400 g (top pod ~200 g, bottom pod with battery ~200 g) |
| Soldering | about 25 joints per collar (Sound) or about 45 (Sound + Stimulus: two-channel pulse gate with an ATtiny85 supervisor). Two small perfboards. No custom PCB. |

## Start here

1. **Read** [TASKS.md](TASKS.md): the full task list, what is done in the repo and what you do by hand.
2. [docs/00-use-cases.md](docs/00-use-cases.md): who it is for, and which preset fits your use.
   [docs/17-requirements.md](docs/17-requirements.md): what the product must do, and how each requirement is verified ([traceability](docs/18-traceability.md))
3. [docs/01-architecture.md](docs/01-architecture.md): how the system works and why it is built this way
4. [docs/02-bom.md](docs/02-bom.md): what to buy ([hardware/bom.csv](hardware/bom.csv))
5. [docs/15-testing-lab.md](docs/15-testing-lab.md): **rehearse everything in the Lab before the parts arrive**
   and [docs/16-design-verification.md](docs/16-design-verification.md): SPICE worst case, FMEA, power and radio budgets, **before you order**.
   Cheaper variants and the mesh question: [docs/19](docs/19-cost-down-and-mesh.md)
6. [docs/05-assembly-collar.md](docs/05-assembly-collar.md) and [docs/06-assembly-base-station.md](docs/06-assembly-base-station.md)
7. [docs/07-firmware-flashing.md](docs/07-firmware-flashing.md), then the bench test `tools/collar_bench.py`
8. [docs/08-server-setup.md](docs/08-server-setup.md) and [docs/09-boundary-setup.md](docs/09-boundary-setup.md)
9. [docs/11-testing-and-commissioning.md](docs/11-testing-and-commissioning.md), then the training protocol in [docs/10](docs/10-animal-welfare-and-legal.md)

![enclosure](hardware/enclosure/img/assembly.png)

## Try the software with no hardware

```powershell
cd hardware-projects/sheep-virtual-fence/server
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m flockfence.cli init-demo     # creates .env with a random key, a demo fence and 5 collars
python -m flockfence.cli run --simulate  # open http://localhost:8080, then the 🧪 Lab tab
```

The **Lab** runs virtual sheep that use the **real radio protocol and encryption**, so the whole
server path (decode, store, fence sync, alerts) runs exactly as it would with hardware. One click
starts scenarios such as breakout, cast sheep, winter battery, bad GPS, radio dead zone and base
outage. You can move or teleport sheep on the map, and break their GPS, radio or battery one at a
time ([docs/15](docs/15-testing-lab.md)).

**With a collar on your desk** (no GPS, no walking): `python tools/collar_bench.py walk --port COM7`
feeds the real firmware scripted positions and checks its reactions.

## Verification status

| | |
|---|---|
| Server, UI, simulator | 62 automated tests, plus manual browser testing of every tab (desktop + phone) |
| Collar + base firmware | **compile cleanly** (arduino-cli, RAK nRF52 1.3.3, RadioLib 7.8.1, `--warnings all`). Not yet run on hardware |
| Enclosure | renders without errors in OpenSCAD (STLs via `export.ps1`). Not yet printed |
| Fence logic | firmware C++ and Python mirror share the bench scenarios (`collar_bench.py walk --virtual`) |

## Repository map

```
docs/                       all build and operating documentation (numbered in reading order)
hardware/bom.csv            bill of materials
hardware/enclosure/         OpenSCAD parametric enclosure + print settings
firmware/collar/            collar firmware (Arduino, RAK nRF52 BSP)
firmware/base-station/      base station radio firmware (USB serial ↔ LoRa bridge)
firmware/scripts/           arduino-cli setup / build / flash scripts (PowerShell)
server/                     FastAPI server, web UI, Lab simulator, tests
tools/                      power budget, provisioning, collar_bench (diag / HIL walk / base sniffer)
```
