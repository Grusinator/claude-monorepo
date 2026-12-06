#!/usr/bin/env python3
"""Worst-case SPICE verification of the collar's two home-made circuits (ngspice, open source).

    python hardware/sim/run.py                 # everything, worst case over all corners
    python hardware/sim/run.py gate            # pulse gate only
    python hardware/sim/run.py gate --topology rev1 --plot
    python hardware/sim/run.py buzzer --plot
    python hardware/sim/run.py gate --set c2=2.2u --set r3=2.2meg   # try other values

What it does
  * PULSE GATE (PB2): every topology x fault scenario x tolerance corner (MOSFET threshold
    spread, capacitor +-20 %, load current, battery voltage, Schmitt thresholds). Each run is
    checked against the safety and function requirements in REQUIREMENTS below.
  * BUZZER DRIVER (PB1): base current, saturation, collector spike with and without D1.

Needs ngspice: hardware/sim/.ngspice/Spice64/bin/ngspice_con.exe (see README.md), or
`ngspice` on PATH, or NGSPICE=/path/to/ngspice. No Python packages needed; --plot writes SVG.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import itertools
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
IMG = HERE / "img"
MODELS = HERE / "models.lib"
VPIN = 3.3          # nRF52840 GPIO high level on the RAK4631 (VDD = 3.3 V)
RPIN = 300.0        # GPIO output resistance, standard drive (roughly 2 mA at 0.6 V drop)


def find_ngspice() -> str:
    cand = [os.environ.get("NGSPICE", ""),
            str(HERE / ".ngspice/Spice64/bin/ngspice_con.exe"),
            shutil.which("ngspice_con") or "", shutil.which("ngspice") or ""]
    for c in cand:
        if c and Path(c).exists():
            return c
    sys.exit("ngspice not found: see hardware/sim/README.md")


# --------------------------------------------------------------------------------------------
# Pulse gate topologies. Nodes: stim (MCU pin through RPIN), g (MOSFET gate), d (drain),
# bat (battery side of the module). Parameters in {braces} are filled per corner.
# --------------------------------------------------------------------------------------------
TOPOLOGIES = {
    "rev1": dict(
        title="rev1 (as built in docs/04): C2 series, R2 to GND, D2 clamp",
        defaults=dict(c2="1u", r2="1meg"), ctol=[0.8, 1.0, 1.2],   # X7R ceramic
        net="""
C2 stim g {c2}
R2 g 0 {r2}
D2 0 g D1N4148
CISS g 0 630p
M1 d g 0 0 AO3400A_L1 w=1 l=1
""",
    ),
    "lockout": dict(
        title="lockout experiment: series BAT54 + R3 (tries to block re-triggering; rejected)",
        defaults=dict(c2="2.2u", r2="1meg", r3="2.2meg"), ctol=[0.8, 1.0, 1.2],
        net="""
C2 stim x {c2}
R3 x 0 {r3}
D3 x g DBAT54
R2 g 0 {r2}
CISS g 0 630p
M1 d g 0 0 AO3400A_L1 w=1 l=1
""",
    ),
    "rev2": dict(
        title="rev2 (proposed): film C2 + Schmitt buffer (74LVC1G17 on BAT+), gate hard on/off",
        defaults=dict(c2="2.2u", r2="680k"), ctol=[0.93, 1.0, 1.07],   # PET film 5 % + drift
        schmitt=True,
        net="""
C2 stim t {c2}
R2 t 0 {r2}
D2 0 t D1N4148
S1 bat g t 0 SCHMITT
RPD g 0 100k
CISS g 0 630p
M1 d g 0 0 AO3400A_L1 w=1 l=1
""",
    ),
}


def pulses(starts: list[float], width: float, end: float) -> str:
    pts = ["0 0"]
    for s in starts:
        pts += [f"{s} 0", f"{s + 1e-6} {VPIN}", f"{s + width} {VPIN}", f"{s + width + 1e-6} 0"]
    pts.append(f"{end} 0")
    return "PWL(" + " ".join(pts) + ")"


@dataclass
class Scenario:
    id: str
    title: str
    source: str            # ngspice source spec for the pin
    tstop: float
    tmax: float
    kind: str              # "legit" (must deliver) or "fault" (must be limited)
    windows: list = field(default_factory=list)   # (from, to, required full-on seconds)
    limit_conduct: float = 0.0                     # fault: max total conduction (s)
    limit_after: float = 0.0                       # fault: conduction must end by this time (s)


SCENARIOS = [
    Scenario("pulse500", "one 500 ms pulse (firmware default)", pulses([1], 0.5, 4), 4, 1e-3,
             "legit", windows=[(1, 4, 0.49)]),
    Scenario("train1000", "3 x 1000 ms, 5 s apart (firmware worst legit event)",
             pulses([1, 7, 13], 1.0, 18), 18, 1e-3, "legit",
             windows=[(1, 7, 0.99), (7, 13, 0.99), (13, 18, 0.99)]),
    Scenario("stuck", "pin stuck HIGH (firmware hang during a pulse)",
             f"PWL(0 0 1 0 1.000001 {VPIN} 12 {VPIN})", 12, 2e-3, "fault",
             limit_conduct=3.0, limit_after=3.0),
    Scenario("tog10_50", "pin toggling 10 Hz, 50 % (bug in a loop)",
             f"PULSE(0 {VPIN} 1 1u 1u 0.05 0.1)", 31, 2e-4, "rate", limit_conduct=3.0),
    Scenario("tog10_10", "pin toggling 10 Hz, 10 % high",
             f"PULSE(0 {VPIN} 1 1u 1u 0.01 0.1)", 31, 2e-4, "rate", limit_conduct=3.0),
    Scenario("tog1_50", "pin toggling 1 Hz, 50 %",
             f"PULSE(0 {VPIN} 1 1u 1u 0.5 1)", 31, 2e-3, "rate", limit_conduct=3.0),
    Scenario("tone2k", "tone() accidentally on the STIM pin, 2 kHz",
             f"PULSE(0 {VPIN} 1 1u 1u 250u 500u)", 6, 2e-5, "rate", limit_conduct=2.0),
]

REQUIREMENTS = """\
legit  : every legit pulse is FULLY on (load current > 90 %) for its whole width
fault  : pin stuck high: conduction (load current > 10 %) ends within 3 s
rate   : pin toggling (firmware bug): total conduction <= 3 s in 30 s. A one-shot can't do this
         (every edge re-triggers it); shown as UNPROTECTED = needs the firmware/supervisor layer
heat   : MOSFET energy per scenario reported (linear-region heating during slow turn-off)"""

# Tolerance corners
VTH = [0.65, 1.05, 1.45]            # AO3400A Vgs(th) min/typ/max
LOAD = [(1.5, 4.2), (4.0, 3.4)]     # (module input resistance ohm, battery V): heavy/full, light/low
SCHMITT_T = [(1.3, 0.6), (2.2, 1.3)]  # (VT+, VT-) low and high corners: VERIFY on your datasheet


def si(v: str) -> float:
    m = re.fullmatch(r"([-\d.eE+]+)\s*(meg|[fpnumkg]?)", v.strip().lower())
    if not m:
        raise ValueError(v)
    mult = {"": 1, "f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3,
            "meg": 1e6, "g": 1e9}[m.group(2)]
    return float(m.group(1)) * mult


def gate_deck(topo: str, sc: Scenario, vals: dict, vth: float, ctol: float, rl: float,
              vbat: float, sch: tuple, plot_file: str | None) -> str:
    t = TOPOLOGIES[topo]
    p = dict(vals)
    p["c2"] = f"{si(p['c2']) * ctol:.4g}"
    net = t["net"].format(**p)
    ifull = vbat / (rl + 0.2)
    vt, vh = (sch[0] + sch[1]) / 2, (sch[0] - sch[1]) / 2
    meas = [f".meas tran t_cond INTEG v(on) from=0 to={sc.tstop}",
            f".meas tran t_full INTEG v(full) from=0 to={sc.tstop}",
            f".meas tran e_mos INTEG v(p) from=0 to={sc.tstop}",
            f".meas tran p_pk MAX v(p) from=0 to={sc.tstop}",
            f".meas tran vg_pk MAX v(g) from=0 to={sc.tstop}",
            f".meas tran t_last WHEN v(on)=0.5 FALL=LAST"]
    for i, (a, b, _) in enumerate(sc.windows):
        meas.append(f".meas tran w{i} INTEG v(full) from={a} to={b}")
    ctrl = ""
    if plot_file:
        ctrl = (f".control\nrun\nwrdata {plot_file} v(stim) v(g) v(x) v(t) i(vs)\n.endc\n")
    return f"""* {topo} / {sc.id}
.param vth={vth} vt={vt} vh={vh}
.include "{MODELS.as_posix()}"
VPIN pin 0 {sc.source}
RPIN pin stim {RPIN}
VB bat0 0 {vbat}
RB bat0 bat 0.15
RF1 bat hv 0.05
C3 hv c3n 470u
RC3 c3n 0 0.1
RL hv dm {rl}
VS dm d 0
{net}
* probes: conduction (>10 % of full current), full-on (>90 %), MOSFET dissipation
BON on 0 V=u(i(VS)-{0.1 * ifull})
BFULL full 0 V=u(i(VS)-{0.9 * ifull})
BP p 0 V=v(d)*i(VS)
RON on 0 1g
RFULL full 0 1g
RP p 0 1g
* keep unused probe nodes defined
RX1 x 0 1t
RT1 t 0 1t
.tran {sc.tmax} {sc.tstop} 0 {sc.tmax}
.options method=gear reltol=1e-3
{chr(10).join(meas)}
{ctrl}.end
"""


MEAS_RE = re.compile(r"^\s*(\w+)\s*=\s*([-+\d.eE]+)", re.M)


def run_deck(ng: str, deck: str) -> dict[str, float]:
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "deck.cir"
        f.write_text(deck)
        r = subprocess.run([ng, "-b", str(f)], capture_output=True, text=True, cwd=td,
                           timeout=600)
    out = r.stdout + r.stderr
    vals = {k.lower(): float(v) for k, v in MEAS_RE.findall(out)}
    if "t_cond" not in vals:
        raise RuntimeError("ngspice failed:\n" + out[-2000:])
    return vals


def gate_corners(topo: str):
    t = TOPOLOGIES[topo]
    sch = SCHMITT_T if t.get("schmitt") else [SCHMITT_T[0]]
    for vth, ctol, (rl, vb), s in itertools.product(VTH, t["ctol"], LOAD, sch):
        yield dict(vth=vth, ctol=ctol, rl=rl, vbat=vb, sch=s)


def check(sc: Scenario, m: dict) -> tuple[bool, str]:
    if sc.kind == "legit":
        short = [(i, m.get(f"w{i}", 0)) for i, w in enumerate(sc.windows)
                 if m.get(f"w{i}", 0) < w[2]]
        if short:
            return False, "pulse cut short: " + ", ".join(f"#{i + 1} {v:.2f}s" for i, v in short)
        return True, f"full-on {min(m[f'w{i}'] for i in range(len(sc.windows))):.2f}s"
    ok = m["t_cond"] <= sc.limit_conduct
    msg = f"conducts {m['t_cond']:.2f}s total"
    if sc.limit_after and "t_last" in m:
        end = m["t_last"] - 1.0
        msg += f", ends {end:.2f}s after start"
        ok = ok and end <= sc.limit_after
    return ok, msg


def cmd_gate(args, ng):
    topos = [args.topology] if args.topology else list(TOPOLOGIES)
    scs = [s for s in SCENARIOS if not args.scenario or s.id == args.scenario]
    jobs = []
    for topo in topos:
        vals = dict(TOPOLOGIES[topo]["defaults"])
        for kv in args.set or []:
            k, v = kv.split("=", 1)
            if k in vals:
                vals[k] = v
        for sc in scs:
            for c in gate_corners(topo):
                jobs.append((topo, sc, vals, c))
    print(f"{len(jobs)} simulations ...", flush=True)
    results = []
    with cf.ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as ex:
        futs = {ex.submit(run_deck, ng, gate_deck(t, s, v, c["vth"], c["ctol"], c["rl"],
                                                   c["vbat"], c["sch"], None)): (t, s, v, c)
                for t, s, v, c in jobs}
        for f in cf.as_completed(futs):
            t, s, v, c = futs[f]
            m = f.result()
            ok, msg = check(s, m)
            results.append(dict(topology=t, scenario=s.id, ok=ok, msg=msg, values=v, **c, **m))

    OUT.mkdir(exist_ok=True)
    with open(OUT / "gate_results.csv", "w", newline="") as fh:
        keys = ["topology", "scenario", "ok", "msg", "vth", "ctol", "rl", "vbat", "sch",
                "t_cond", "t_full", "t_last", "e_mos", "p_pk", "vg_pk"]
        w = csv.DictWriter(fh, keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)

    print("\nRequirements:\n" + REQUIREMENTS)
    summary = {}
    for topo in topos:
        vals = dict(TOPOLOGIES[topo]["defaults"])
        for kv in args.set or []:
            k, v = kv.split("=", 1)
            if k in vals:
                vals[k] = v
        print(f"\n== {TOPOLOGIES[topo]['title']}\n   values: "
              + ", ".join(f"{k}={v}" for k, v in vals.items()))
        for sc in scs:
            rs = [r for r in results if r["topology"] == topo and r["scenario"] == sc.id]
            bad = [r for r in rs if not r["ok"]]
            worst = (min(rs, key=lambda r: min(r.get(f"w{i}", 0) for i in range(len(sc.windows))))
                     if sc.kind == "legit" else max(rs, key=lambda r: r["t_cond"]))
            emos = max(r["e_mos"] for r in rs)
            tag = "PASS" if not bad else (f"UNPROT {len(bad)}/{len(rs)}" if sc.kind == "rate"
                                          else f"FAIL {len(bad)}/{len(rs)}")
            corner = (f"vth={worst['vth']} C2x{worst['ctol']} RL={worst['rl']} "
                      f"Vb={worst['vbat']}" + (f" VT={worst['sch']}" if TOPOLOGIES[topo].get("schmitt") else ""))
            print(f"   {tag:<12} {sc.id:<10} worst: {worst['msg']:<44} "
                  f"MOSFET {emos:6.3f} J max   [{corner}]")
            summary[(topo, sc.id)] = not bad
    print(f"\nCSV: {OUT / 'gate_results.csv'}")
    if args.plot:
        for topo in topos:
            vals = dict(TOPOLOGIES[topo]["defaults"])
            for sc in scs:
                plot_gate(ng, topo, sc, vals)
    return summary


# --------------------------------------------------------------------------------------------
# Buzzer driver
# --------------------------------------------------------------------------------------------
def buzzer_deck(with_d1: bool, vbat: float, rcoil: float, hfe_note: str, plot_file: str | None):
    d1 = "D1 c bat D1N4148" if with_d1 else "* D1 removed"
    ctrl = f".control\nrun\nwrdata {plot_file} v(c) i(vcoil) v(pin)\n.endc\n" if plot_file else ""
    return f"""* buzzer driver PB1 ({hfe_note})
.include "{MODELS.as_posix()}"
VPIN pin0 0 PULSE(0 {VPIN} 0 100n 100n 125u 250u)
RPIN pin0 pin {RPIN}
R1 pin b 1k
Q1 c b 0 BC337
VB bat 0 {vbat}
* magnetic transducer: coil resistance + inductance
VCOIL bat l1 0
LCOIL l1 l2 2m
RCOIL l2 c {rcoil}
{d1}
.tran 0.5u 2m 1m 0.5u
.meas tran vc_pk MAX v(c)
.meas tran vce_sat MIN v(c) from=1.05m to=1.1m
.meas tran ib_pk MIN i(VPIN)
.meas tran icoil_pk MAX i(VCOIL)
.meas tran icoil_avg AVG i(VCOIL)
.meas tran p_q1 AVG par('v(c)*(i(VCOIL))')
{ctrl}.end
"""


def cmd_buzzer(args, ng):
    print("\n== Buzzer driver PB1 (BC337-40, R1 1k, 4 kHz square, 2 mH coil)")
    print(f"   {'case':<34} {'Vc peak':>8} {'Vce(sat)':>9} {'Ipin':>7} {'Icoil pk':>9} "
          f"{'Icoil avg':>9}  verdict")
    ok_all = True
    for with_d1, vbat, rc in [(True, 4.2, 16), (True, 3.3, 16), (True, 4.2, 42), (False, 4.2, 16)]:
        m = run_deck_any(ng, buzzer_deck(with_d1, vbat, rc, "", None))
        name = f"{'D1' if with_d1 else 'NO D1'}, Vbat {vbat} V, coil {rc} ohm"
        ipin = abs(m.get("ib_pk", 0)) * 1e3
        verdicts = []
        if m["vc_pk"] > 30:
            verdicts.append("SPIKE exceeds BC337 Vceo 45 V margin" if m["vc_pk"] > 40
                            else "spike high")
        if m["vce_sat"] > 0.4:
            verdicts.append("not saturated")
        if ipin > 4:
            verdicts.append("pin current high")
        v = "OK" if not verdicts else "; ".join(verdicts)
        if with_d1:
            ok_all &= v == "OK"
        print(f"   {name:<34} {m['vc_pk']:7.2f}V {m['vce_sat']:8.3f}V {ipin:6.2f}m "
              f"{m['icoil_pk'] * 1e3:8.1f}m {m['icoil_avg'] * 1e3:8.1f}m  {v}")
    print("   (the NO D1 row shows why D1 is there; it is not a supported build)")
    if args.plot:
        for with_d1 in (True, False):
            f = OUT / f"buzzer_{'d1' if with_d1 else 'nod1'}.txt"
            run_deck_any(ng, buzzer_deck(with_d1, 4.2, 16, "", f.as_posix()))
            svg_plot(f, ["V(pin)", "V(collector)", "I(coil) x100"], [5, 1, 3], [1, 1, 100],
                     IMG / f"buzzer_{'d1' if with_d1 else 'nod1'}.svg",
                     f"Buzzer driver {'with' if with_d1 else 'WITHOUT'} D1, 4.2 V, 16 ohm coil",
                     "V / A x100")
    return {("buzzer", "all"): ok_all}


def run_deck_any(ng, deck):
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "deck.cir"
        f.write_text(deck)
        r = subprocess.run([ng, "-b", str(f)], capture_output=True, text=True, cwd=td)
    vals = {k.lower(): float(v) for k, v in MEAS_RE.findall(r.stdout + r.stderr)}
    if not vals:
        raise RuntimeError(r.stdout[-2000:] + r.stderr[-2000:])
    return vals


# --------------------------------------------------------------------------------------------
# Minimal SVG plotting (no dependencies)
# --------------------------------------------------------------------------------------------
COLORS = ["#2563eb", "#dc2626", "#16a34a", "#9333ea", "#ea580c"]


def read_wrdata(f: Path) -> list[list[float]]:
    rows = []
    for line in f.read_text().split("\n"):
        parts = line.split()
        if parts:
            try:
                rows.append([float(x) for x in parts])
            except ValueError:
                pass
    return rows


def svg_plot(f: Path, names, cols, scales, out: Path, title: str, ylabel: str):
    rows = read_wrdata(f)
    if len(rows) > 4000:
        step = len(rows) // 4000
        rows = rows[::step]
    xs = [r[0] for r in rows]
    series = [[r[c] * s for r in rows] for c, s in zip(cols, scales)]
    x0, x1 = min(xs), max(xs)
    y0 = min(min(s) for s in series)
    y1 = max(max(s) for s in series)
    y0, y1 = min(y0, 0), y1 + 0.1 * (y1 - y0 or 1)
    W, H, L, R, T, B = 760, 300, 55, 15, 30, 40

    def px(x):
        return L + (x - x0) / (x1 - x0 or 1) * (W - L - R)

    def py(y):
        return T + (y1 - y) / (y1 - y0 or 1) * (H - T - B)

    out.parent.mkdir(exist_ok=True)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="sans-serif" '
         f'font-size="11"><rect width="{W}" height="{H}" fill="white"/>',
         f'<text x="{L}" y="18" font-size="13" font-weight="bold">{title}</text>']
    for i in range(6):
        yv = y0 + (y1 - y0) * i / 5
        yv = 0.0 if abs(yv) < 1e-6 * (y1 - y0) else yv
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{py(yv):.1f}" y2="{py(yv):.1f}" stroke="#e5e7eb"/>'
                 f'<text x="{L - 5}" y="{py(yv) + 4:.1f}" text-anchor="end">{yv:.2g}</text>')
    for i in range(7):
        xv = x0 + (x1 - x0) * i / 6
        unit, k = ("ms", 1e3) if x1 < 0.1 else ("s", 1)
        s.append(f'<text x="{px(xv):.1f}" y="{H - B + 15}" text-anchor="middle">'
                 f'{xv * k:.3g}</text>')
    s.append(f'<text x="{W / 2}" y="{H - 8}" text-anchor="middle">time ({unit})</text>'
             f'<text x="12" y="{H / 2}" transform="rotate(-90 12 {H / 2})" '
             f'text-anchor="middle">{ylabel}</text>')
    for j, (n, ys) in enumerate(zip(names, series)):
        pts = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in zip(xs, ys))
        s.append(f'<polyline fill="none" stroke="{COLORS[j]}" stroke-width="1.3" points="{pts}"/>')
        s.append(f'<text x="{W - R - 150}" y="{T + 14 + 14 * j}" fill="{COLORS[j]}">{n}</text>')
    s.append("</svg>")
    out.write_text("\n".join(s))
    print(f"   plot: {out.relative_to(HERE.parent.parent)}")


def plot_gate(ng, topo, sc, vals):
    if sc.id not in ("stuck", "tog10_10", "train1000"):
        return
    OUT.mkdir(exist_ok=True)
    f = OUT / f"gate_{topo}_{sc.id}.txt"
    # worst-case corner for the hardware limit: lowest Vth, largest C2, heavy load
    deck = gate_deck(topo, sc, vals, 0.65, 1.2, 1.5, 4.2, SCHMITT_T[0], f.as_posix())
    run_deck_any(ng, deck)
    # wrdata columns: t v(stim) t v(g) t v(x) t v(t) t i(vs)
    svg_plot(f, ["STIM pin (V)", "gate (V)", "load current (A)"], [1, 3, 9], [1, 1, 1],
             IMG / f"gate_{topo}_{sc.id}.svg",
             f"{topo}: {sc.title}  [Vth 0.65 V, C2 +20 %, 1.5 ohm load]", "V / A")


# --------------------------------------------------------------------------------------------
# PB2 rev3: two channels in series. Q2 gate <- STIM (main MCU), Q3 gate <- EN (supervisor).
# Co-simulation: the Python model of the supervisor (firmware/supervisor/supervisor_model.py,
# constants read from supervisor_rules.h) turns each STIM pattern into an EN waveform, then
# ngspice simulates the power path with both gates.
# --------------------------------------------------------------------------------------------
sys.path.insert(0, str(HERE.parent.parent / "firmware" / "supervisor"))
import supervisor_model as SM  # noqa: E402

UP = SM.C["SUP_BOOT_HOLDOFF_MS"] + 600_000  # supervisor has been up 11 min unless 'boot'


@dataclass
class R3:
    id: str
    title: str
    edges: list
    tstop: float
    kind: str                 # legit / fault
    req: str
    windows: list = field(default_factory=list)
    limit_conduct: float = 0.0
    limit_pulse: float = 0.0
    fault: str = ""           # "", "q2short", "q3short"
    boot: bool = False


R3_SCENARIOS = [
    R3("pulse500", "one 500 ms pulse (firmware default)", SM.legit_request(1000, 500), 3, "legit",
       "REQ-FUN-16", windows=[(1.0, 3.0, 0.49)]),
    R3("train1000", "3 x 1000 ms, 5 s apart (worst legit event)",
       SM.merge(*[SM.legit_request(1000 + i * 6060, 1000) for i in range(3)]), 16, "legit",
       "REQ-FUN-16", windows=[(1, 7, 0.99), (7, 13, 0.99), (13, 16, 0.99)]),
    R3("lowbatt", "legit pulse at 3.35 V (lowest battery that allows stimulus)",
       SM.legit_request(1000, 1000), 3, "legit", "REQ-FUN-16", windows=[(1, 3, 0.99)]),
    R3("stuck", "STIM stuck high, no preamble", [(1000, 1)], 10, "fault", "REQ-SAF-09",
       limit_conduct=0.0),
    R3("hang", "firmware hangs mid-pulse (preamble, then stuck high)",
       [(1000, 1), (1030, 0), (1060, 1)], 10, "fault", "REQ-SAF-06",
       limit_conduct=1.11, limit_pulse=1.11),
    R3("tog10_50", "STIM toggling 10 Hz 50 %", SM.square(1000, 31000, 100, 50), 31, "fault",
       "REQ-SAF-09", limit_conduct=0.0),
    R3("tog10_10", "STIM toggling 10 Hz 10 %", SM.square(1000, 31000, 100, 10), 31, "fault",
       "REQ-SAF-09", limit_conduct=0.0),
    R3("tog_key", "STIM toggling 30/30 ms (looks like a preamble)", SM.square(1000, 31000, 60, 30),
       31, "fault", "REQ-SAF-06", limit_conduct=0.1, limit_pulse=0.05),
    R3("tone", "tone() on the STIM pin (500 Hz)", SM.square(1000, 6000, 2, 1), 6, "fault",
       "REQ-SAF-09", limit_conduct=0.0),
    R3("crashloop", "main MCU reboot loop, legit request every 3 s",
       SM.merge(*[SM.legit_request(1000 + i * 3000, 1000) for i in range(10)]), 31, "fault",
       "REQ-SAF-06", limit_conduct=3.01, limit_pulse=1.11),
    R3("boot", "legit request 1 s after the supervisor powers up", SM.legit_request(1000, 1000),
       4, "fault", "REQ-SAF-07", limit_conduct=0.0, boot=True),
    R3("q2short", "Q2 failed short + STIM stuck high", [(1000, 1)], 10, "fault",
       "REQ-SAF-10", limit_conduct=0.0, fault="q2short"),
    R3("q2short_hang", "Q2 failed short + firmware hang mid-pulse",
       [(1000, 1), (1030, 0), (1060, 1)], 10, "fault", "REQ-SAF-10",
       limit_conduct=1.11, limit_pulse=1.11, fault="q2short"),
    R3("q3short", "Q3 failed short (supervisor bypassed) + legit pulse",
       SM.legit_request(1000, 500), 3, "fault", "REQ-SAF-10", limit_conduct=0.56,
       fault="q3short"),
]


def pwl(edges, v, tstop):
    pts = ["0 0"]
    lvl = 0
    for t_ms, lv in edges:
        t = t_ms / 1000
        if t >= tstop:
            break
        if lv != lvl:
            pts += [f"{t:.6f} {lvl * v}", f"{t + 2e-6:.6f} {lv * v}"]
            lvl = lv
    pts.append(f"{tstop} {lvl * v}")
    return "PWL(" + " ".join(pts) + ")"


def rev3_en(sc: R3):
    off = 0 if sc.boot else UP
    shifted = [(t + off, lv) for t, lv in sc.edges]
    trans, sup = SM.run(shifted, off + int(sc.tstop * 1000))
    return [(t - off, en) for t, en in trans], sup


def en_pulses(trans):
    out, start = [], None
    for t, en in trans:
        if en:
            start = t
        elif start is not None:
            out.append((start, t - start))
            start = None
    return out


def rev3_deck(sc: R3, vth, rl, vbat, plot_file=None):
    en_edges, _ = rev3_en(sc)
    ifull = vbat / (rl + 0.2)
    q2 = "RQ2SHORT d s3 0.01" if sc.fault == "q2short" else "M2 d g2 s3 s3 AO3400A_L1 w=1 l=1"
    q3 = "RQ3SHORT s3 0 0.01" if sc.fault == "q3short" else "M3 s3 g3 0 0 AO3400A_L1 w=1 l=1"
    tmax = 2e-4 if len(sc.edges) > 200 else 1e-3
    meas = [f".meas tran t_cond INTEG v(on) from=0 to={sc.tstop}",
            f".meas tran e_mos INTEG v(p) from=0 to={sc.tstop}"]
    for i, (a, b, _) in enumerate(sc.windows):
        meas.append(f".meas tran w{i} INTEG v(full) from={a} to={b}")
    ctrl = f".control\nrun\nwrdata {plot_file} v(stim) v(g3) i(vs)\n.endc\n" if plot_file else ""
    return f"""* rev3 / {sc.id}
.param vth={vth} vt=1 vh=0.5
.include "{MODELS.as_posix()}"
VPIN stim0 0 {pwl(sc.edges, VPIN, sc.tstop)}
RPIN stim0 stim {RPIN}
RG2 stim g2 1k
RPD2 g2 0 100k
CISS2 g2 s3 630p
VEN en0 0 {pwl(en_edges, vbat, sc.tstop)}
RG3 en0 g3 100
RPD3 g3 0 100k
CISS3 g3 0 630p
VB bat0 0 {vbat}
RB bat0 bat 0.15
RF1 bat hv 0.05
C3 hv c3n 470u
RC3 c3n 0 0.1
RL hv dm {rl}
VS dm d 0
{q2}
{q3}
RS3 s3 0 1meg
BON on 0 V=u(i(VS)-{0.1 * ifull})
BFULL full 0 V=u(i(VS)-{0.9 * ifull})
BP p 0 V=v(d)*i(VS)
RON on 0 1g
RFULL full 0 1g
RP p 0 1g
.tran {tmax} {sc.tstop} 0 {tmax}
.options method=gear reltol=1e-3
{chr(10).join(meas)}
{ctrl}.end
"""


def cmd_rev3(args, ng):
    jobs = []
    for sc in R3_SCENARIOS:
        loads = [(1.5, 3.35), (4.0, 3.35)] if sc.id == "lowbatt" else LOAD
        for vth in VTH:
            for rl, vb in loads:
                jobs.append((sc, vth, rl, vb))
    print(f"\n== PB2 rev3: Q2 (main MCU) in series with Q3 (supervisor). {len(jobs)} co-simulations")
    res = {}
    with cf.ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as ex:
        futs = {ex.submit(run_deck, ng, rev3_deck(*j)): j for j in jobs}
        for f in cf.as_completed(futs):
            sc, vth, rl, vb = futs[f]
            res.setdefault(sc.id, []).append((vth, rl, vb, f.result()))
    ok_all = True
    rows = []
    for sc in R3_SCENARIOS:
        en_ps = en_pulses(rev3_en(sc)[0])
        worst_cond = max(m["t_cond"] for *_, m in res[sc.id])
        emos = max(m["e_mos"] for *_, m in res[sc.id])
        if sc.kind == "legit":
            ok = all(m.get(f"w{i}", 0) >= w[2] for *_, m in res[sc.id] for i, w in enumerate(sc.windows))
            worst = min(m.get(f"w{i}", 0) for *_, m in res[sc.id] for i in range(len(sc.windows)))
            msg = f"every pulse fully on, worst {worst:.2f} s"
        else:
            longest = max([d for _, d in en_ps] + [0]) / 1000
            ok = worst_cond <= sc.limit_conduct + 1e-3 and (not sc.limit_pulse or longest <= sc.limit_pulse)
            msg = f"conducts {worst_cond:.2f} s total (limit {sc.limit_conduct:.2f})"
        ok_all &= ok
        rows.append((sc, ok, msg, emos))
        print(f"   {'PASS' if ok else 'FAIL':<5} {sc.id:<13} {msg:<42} MOSFETs {emos:6.3f} J  "
              f"{sc.req}  {sc.title}")
    OUT.mkdir(exist_ok=True)
    with open(OUT / "rev3_results.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["scenario", "req", "ok", "msg", "e_mos_J"])
        for sc, ok, msg, e in rows:
            w.writerow([sc.id, sc.req, ok, msg, f"{e:.4f}"])
    if args.plot:
        for sid in ("train1000", "hang", "tog_key"):
            sc = next(x for x in R3_SCENARIOS if x.id == sid)
            f = OUT / f"rev3_{sid}.txt"
            run_deck_any(ng, rev3_deck(sc, 1.45, 1.5, 3.35, f.as_posix()))
            svg_plot(f, ["STIM / Q2 gate (V)", "EN / Q3 gate (V)", "load current (A)"], [1, 3, 5],
                     [1, 1, 1], IMG / f"rev3_{sid}.svg",
                     f"rev3: {sc.title}  [Vth 1.45 V, 1.5 ohm, 3.35 V]", "V / A")
    print("   " + ("ALL PASS" if ok_all else "SOME FAIL"))
    return {("rev3", "all"): ok_all}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", nargs="?", default="all", choices=["all", "rev3", "gate", "buzzer"])
    ap.add_argument("--topology", choices=list(TOPOLOGIES))
    ap.add_argument("--scenario", choices=[s.id for s in SCENARIOS])
    ap.add_argument("--set", action="append", metavar="NAME=VALUE",
                    help="override a component value, e.g. c2=2.2u r3=4.7meg")
    ap.add_argument("--plot", action="store_true", help="write SVG waveforms to hardware/sim/img/")
    args = ap.parse_args()
    ng = find_ngspice()
    summary = {}
    if args.what in ("all", "rev3"):
        summary.update(cmd_rev3(args, ng))
    if args.what in ("all", "gate"):
        summary.update(cmd_gate(args, ng))
    if args.what in ("all", "buzzer"):
        summary.update(cmd_buzzer(args, ng))
    rev3_ok = summary.get(("rev3", "all"), True) and summary.get(("buzzer", "all"), True)
    sys.exit(0 if rev3_ok else 1)


if __name__ == "__main__":
    main()
