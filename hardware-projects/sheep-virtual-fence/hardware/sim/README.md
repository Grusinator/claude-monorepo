# Circuit simulation (ngspice)

Worst-case SPICE runs for the collar's home-made circuits: the **pulse gate** (PB2) and the
**buzzer driver** (PB1). The current pulse gate is **rev3**: two MOSFETs in series, one driven by
the main MCU, one by an ATtiny85 supervisor. `run.py rev3` co-simulates it: the Python model of
the supervisor (`firmware/supervisor/supervisor_model.py`) produces Q3's gate waveform for each
STIM pattern, and ngspice simulates the power path. `run.py gate` keeps the rejected designs
(rev1, lockout, rev2) for reference. Everything else is a bought module. Results and conclusions are in
[docs/16](../../docs/16-design-verification.md).

ngspice is open source (BSD licence), and it's the same engine KiCad uses.

## Install ngspice

**Windows:** download `ngspice-47_64.7z` (about 14 MB) from
<https://sourceforge.net/projects/ngspice/files/ng-spice-rework/> and unpack it here:

```powershell
cd hardware\sim; mkdir .ngspice; cd .ngspice
tar -xf $HOME\Downloads\ngspice-47_64.7z     # Windows tar reads .7z
```

The runner finds `hardware/sim/.ngspice/Spice64/bin/ngspice_con.exe` (gitignored).
**Linux/macOS:** `sudo apt install ngspice` or `brew install ngspice`. Any `ngspice` on PATH
works, or set `NGSPICE=/path/to/ngspice`.

## Run

```powershell
python hardware/sim/run.py                    # all: rev3 + history + buzzer, about 1 minute
python hardware/sim/run.py rev3 --plot        # the current design; exit code 1 on any FAIL
python hardware/sim/run.py gate --topology rev2 --plot
python hardware/sim/run.py gate --set c2=3.3u --set r2=470k   # try other values
python hardware/sim/run.py buzzer --plot
```

No Python packages are needed. `--plot` writes SVG waveforms to `img/`, and the full table goes
to `out/gate_results.csv`.

## What is swept

| Corner | Values | Why |
|---|---|---|
| AO3400A Vgs(th) | 0.65 / 1.05 / 1.45 V | datasheet min/typ/max: the biggest spread in the circuit |
| C2 | X7R ±20 % (rev1), PET film ±7 % (rev2) | tolerance plus temperature |
| Load | 1.5 Ω at 4.2 V, 4 Ω at 3.4 V | heavy module on a full battery, light module on a low one |
| Schmitt VT+/VT− | (1.3, 0.6) and (2.2, 1.3) V | **placeholder**: check your 74LVC1G17 datasheet at 3.4–4.2 V |

| Scenario | Kind | Requirement |
|---|---|---|
| `pulse500` | legit | fully on for 500 ms |
| `train1000` | legit | 3 × 1000 ms, 5 s apart: each one fully on |
| `stuck` | fault | pin stuck high: conduction ends within 3 s |
| `tog10_50`, `tog10_10`, `tog1_50`, `tone2k` | rate | pin toggling: no passive one-shot can limit this. Reported as UNPROT |

## Files

- `models.lib`: approximate device models. Swap in vendor models (AOS AO3400A, onsemi
  BC337, 1N4148, BAT54) for final numbers. Only the model names matter.
- `run.py`: builds each netlist, runs ngspice in batch mode, parses `.meas` results, checks
  the requirements, and draws SVGs.
- `img/`: waveforms used in docs/16.
