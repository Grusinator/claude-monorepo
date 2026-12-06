#!/usr/bin/env python3
"""FlockFence bench / hardware-in-the-loop tool.

  diag   Automated bench checklist on a collar connected over USB.
         python tools/collar_bench.py diag --port COM7

  walk   Scripted fence scenarios. A virtual sheep walks across the fence line and the collar's
         real firmware (buzzer, pulse gate, radio) reacts. Positions are injected over USB with
         the firmware test mode (SIM ON / FIX / SIMFENCE), so no GPS or walking is needed.
         python tools/collar_bench.py walk --port COM7                 # all scenarios, demo fence
         python tools/collar_bench.py walk --port COM7 --scenario cross --fence my.geojson
         python tools/collar_bench.py walk --virtual                   # same scenarios, Python mirror

  sniff  Live decoder for the base station: shows every frame with RSSI/SNR, decrypted with the
         server master key (stop the server first: the port can only be opened once).
         python tools/collar_bench.py sniff --port COM8

Needs pyserial for diag/walk/sniff on hardware (server/requirements.txt).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from flockfence import protocol as P  # noqa: E402
from flockfence.collar_logic import STIM_BOOT_HOLDOFF_MS, FenceLogic, Fix, Stimulus  # noqa: E402
from flockfence.geo import Fence  # noqa: E402

DEMO_FENCE = [  # a ~4 ha demo paddock on an open field on Zealand, Denmark (draw your own in the UI)
    (55.62505, 11.86080), (55.62515, 11.86410), (55.62440, 11.86470),
    (55.62365, 11.86450), (55.62355, 11.86130),
]
EV = {e.value: e.name for e in P.Event}


# --------------------------------------------------------------------------- scenarios
@dataclass
class Step:
    d: float | None          # metres inside the line (+) / outside (-); None = no fix (gap)
    hacc: float = 1.5
    sats: int = 12
    valid: bool = True
    cmd: str | None = None   # raw console command to send instead of a fix (e.g. "BATT 3500")


@dataclass
class Scenario:
    name: str
    desc: str
    steps: list[Step]
    expect: list[str] = field(default_factory=list)      # event names that must appear
    forbid: list[str] = field(default_factory=list)      # event names that must NOT appear
    audio: bool | None = None                            # must the tone come on at some point?
    audio_off_at_end: bool = False


def ramp(a: float, b: float, speed: float = 1.0, **kw) -> list[Step]:
    n = max(1, int(abs(b - a) / speed))
    return [Step(a + (b - a) * i / n, **kw) for i in range(n + 1)]


def hold(d: float, seconds: int, **kw) -> list[Step]:
    return [Step(d, **kw) for _ in range(seconds)]


SCENARIOS: dict[str, Scenario] = {s.name: s for s in [
    Scenario("approach_turn", "Walk to 5 m from the line, then turn back: tone on, TURNED_BACK, no pulse.",
             hold(40, 3) + ramp(40, 5) + ramp(5, 30, 1.2) + hold(30, 3),
             expect=["WARNING_START", "TURNED_BACK"], forbid=["PULSE", "ESCAPED"], audio=True,
             audio_off_at_end=True),
    Scenario("cross", "Walk straight through the line (learning mode: no pulse) until ESCAPED.",
             hold(40, 3) + ramp(40, -12, 0.8),
             expect=["WARNING_START", "ESCAPED"], audio=True, audio_off_at_end=True),
    Scenario("return", "Start 12 m outside, walk back in: RETURNED, silent.",
             hold(-12, 3) + ramp(-12, 30) + hold(30, 4),
             expect=["RETURNED"], forbid=["WARNING_START", "PULSE"], audio=False),
    Scenario("poor_fix", "Cross the line with 8 m accuracy: every cue must stay off.",
             [Step(s.d, hacc=8.0, sats=5) for s in hold(40, 3) + ramp(40, -3, 0.8)],
             forbid=["WARNING_START", "PULSE"], audio=False),
    Scenario("stale", "Tone on, then GPS stops: tone must stop within 3 s (stale-fix rule).",
             hold(40, 3) + ramp(40, 4) + [Step(None)] * 5,
             expect=["WARNING_START"], audio=True, audio_off_at_end=True),
    Scenario("standing", "Stand still 6 m from the line for 20 s: no warning (not moving outward).",
             hold(6, 20), forbid=["WARNING_START", "PULSE"], audio=False),
]}


def position(fence: Fence, d: float, edge: int = 0) -> tuple[float, float]:
    """Point at signed distance d from the midpoint of `edge`, along its inward normal."""
    (x1, y1), (x2, y2) = fence._xy[edge], fence._xy[(edge + 1) % len(fence._xy)]
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    nx, ny = -(y2 - y1), x2 - x1
    n = math.hypot(nx, ny)
    nx, ny = nx / n, ny / n
    if fence.signed_distance(*fence.unproject(mx + nx, my + ny)) < 0:
        nx, ny = -nx, -ny
    return fence.unproject(mx + nx * d, my + ny * d)


# --------------------------------------------------------------------------- targets
class VirtualCollar:
    """Python mirror of the firmware, speaking the same 'console lines' as the real collar."""

    def __init__(self, cfg: P.CollarConfig | None = None):
        self.cfg = cfg or P.CollarConfig()
        self.logic, self.stim = FenceLogic(), Stimulus()
        self.fence: Fence | None = None
        self.t = STIM_BOOT_HOLDOFF_MS  # the bench collar has been up > 2 min (boot hold-off)
        self.last_fix_t = -10_000
        self.audio = 0
        self.batt = 4000
        self.lines: list[str] = []

    def fence_set(self, verts):
        self.fence = Fence(verts)
        self.logic.reset()

    def command(self, cmd: str) -> None:
        if cmd.startswith("BATT "):
            self.batt = int(cmd.split()[1]) or 4000

    def tick(self, step: Step, fence: Fence, edge: int) -> list[str]:
        self.t += 1000
        out_lines: list[str] = []
        if step.cmd:
            self.command(step.cmd)
            return out_lines
        if step.d is None:
            if self.audio and self.t - self.last_fix_t > 3000:
                self.audio = 0
                out_lines.append("AUDIO 0")
            return out_lines
        lat, lon = position(fence, step.d, edge)
        fix = Fix(step.valid, lat, lon, int(step.hacc * 10), step.sats, self.t)
        self.last_fix_t = self.t
        o = self.logic.on_fix(fix, self.fence, self.cfg)
        hz = o.audio_hz if o.audio_on else 0
        if (hz == 0) != (self.audio == 0):
            out_lines.append(f"AUDIO {hz}")
        self.audio = hz
        if o.event:
            out_lines.append(f"EVENT {o.event} arg {o.event_arg} d={self.logic.d_ema:.1f}")
        if o.request_pulse:
            r = self.stim.try_pulse(self.cfg, self.logic.pulses_event, self.batt, True, self.t)
            out_lines.append(f"PULSE result {r}")
            if r == 0:
                o2 = self.logic.on_pulse_delivered(self.cfg.max_pulses_event)
                out_lines.append(f"EVENT {o2.event} arg {o2.event_arg} d={self.logic.d_ema:.1f}")
        return out_lines


class SerialCollar:
    def __init__(self, port: str, mute_radio: bool = True):
        import serial

        self.ser = serial.Serial(port, 115200, timeout=0.05)
        time.sleep(0.5)
        self.ser.reset_input_buffer()
        self.send("SIM ON")
        if mute_radio:
            self.send("RADIO OFF")

    def send(self, line: str) -> None:
        self.ser.write((line + "\n").encode())

    def read_lines(self, seconds: float) -> list[str]:
        end, out = time.time() + seconds, []
        buf = b""
        while time.time() < end:
            buf += self.ser.read(256)
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                out.append(raw.decode(errors="replace").strip())
        return out

    def fence_set(self, verts):
        self.send("SIMFENCE " + " ".join(f"{a:.7f},{b:.7f}" for a, b in verts))
        lines = self.read_lines(1.0)
        if not any(l.startswith("OK SIMFENCE") for l in lines):
            raise SystemExit(f"collar did not accept the fence: {lines[-3:]}")

    def tick(self, step: Step, fence: Fence, edge: int) -> list[str]:
        t0 = time.time()
        if step.cmd:
            self.send(step.cmd)
        elif step.d is not None:
            lat, lon = position(fence, step.d, edge)
            if step.valid:
                self.send(f"FIX {lat:.7f} {lon:.7f} {step.hacc:.1f} {step.sats}")
            else:
                self.send("NOFIX")
        return self.read_lines(max(0.05, 1.0 - (time.time() - t0)))  # 1 Hz like the real GNSS

    def close(self) -> None:
        self.send("SIM OFF")
        self.send("RADIO ON")
        self.ser.close()


def run_scenario(target, sc: Scenario, fence: Fence, edge: int = 0, verbose: bool = True) -> tuple[bool, list[str]]:
    target.fence_set(fence.vertices)
    lines: list[str] = []
    for st in sc.steps:
        lines += target.tick(st, fence, edge)
    # settle: give the firmware a moment to flush trailing lines
    if isinstance(target, SerialCollar):
        lines += target.read_lines(0.5)
    events = [EV.get(int(m.group(1)), m.group(1)) for l in lines if (m := re.match(r"EVENT (\d+)", l))]
    audio_on = any(re.match(r"AUDIO [1-9]", l) for l in lines)
    audio_states = [l for l in lines if l.startswith("AUDIO ")]
    problems = [f"missing {e}" for e in sc.expect if e not in events]
    problems += [f"unexpected {e}" for e in sc.forbid if e in events]
    if sc.audio is True and not audio_on:
        problems.append("tone never came on")
    if sc.audio is False and audio_on:
        problems.append("tone came on")
    if sc.audio_off_at_end and audio_states and audio_states[-1] != "AUDIO 0":
        problems.append("tone still on at the end")
    if verbose:
        print(f"  events: {', '.join(events) or '(none)'}")
    return not problems, problems


# --------------------------------------------------------------------------- commands
def load_fence(path: str | None) -> Fence:
    if not path:
        return Fence(DEMO_FENCE)
    sys.path.insert(0, str(ROOT / "server"))
    from flockfence.app import parse_import

    return Fence(parse_import(Path(path).read_text(encoding="utf-8")))


def cmd_walk(a) -> int:
    fence = load_fence(a.fence)
    names = [a.scenario] if a.scenario != "all" else list(SCENARIOS)
    target = VirtualCollar() if a.virtual else SerialCollar(a.port, mute_radio=not a.radio)
    ok_all = True
    try:
        for n in names:
            sc = SCENARIOS[n]
            print(f"[{n}] {sc.desc}")
            if not a.virtual:
                print(f"  ~{len(sc.steps)} s ...")
            ok, problems = run_scenario(target, sc, fence, a.edge)
            print("  PASS" if ok else "  FAIL: " + "; ".join(problems))
            ok_all &= ok
            if isinstance(target, VirtualCollar):
                target = VirtualCollar()  # fresh state per scenario, like a reboot
            else:
                time.sleep(12)  # let the firmware's turn-back/escape timers settle between scenarios
    finally:
        if isinstance(target, SerialCollar):
            target.close()
    print("\nALL PASS" if ok_all else "\nSOME SCENARIOS FAILED")
    return 0 if ok_all else 1


DIAG_CHECKS = [
    ("firmware answers", r"FlockFence collar fw", None),
    ("GNSS module found", r"gnss ok (\d)", lambda v: v == "1"),
    ("accelerometer found", r"motion ok (\d)", lambda v: v == "1"),
    ("battery voltage plausible (3.3-4.25 V)", r"batt (\d+) mV", lambda v: 3300 <= int(v) <= 4250),
    ("not in low-power mode", r"level (\d)", lambda v: v == "0"),
    ("fence stored", r"fence v\d+ valid (\d)", lambda v: v == "1"),
    ("stimulus OFF by default", r"stim (\d) learning", lambda v: v == "0"),
]


def cmd_diag(a) -> int:
    import serial

    with serial.Serial(a.port, 115200, timeout=0.2) as ser:
        time.sleep(0.5)
        ser.reset_input_buffer()
        ser.write(b"DIAG\n")
        time.sleep(1.0)
        text = ser.read(4096).decode(errors="replace")
    print(text.strip(), "\n")
    fails = 0
    for title, rx, check in DIAG_CHECKS:
        m = re.search(rx, text)
        ok = bool(m) and (check is None or check(m.group(1)))
        warn = title in ("fence stored", "not in low-power mode")
        mark = "PASS" if ok else ("WARN" if warn else "FAIL")
        fails += 0 if ok or warn else 1
        print(f"  [{mark}] {title}")
    m = re.search(r"fix valid (\d) sats (\d+) hacc ([\d.]+)", text)
    if m:
        print(f"  [INFO] GNSS fix valid={m.group(1)} sats={m.group(2)} hacc={m.group(3)} m "
              "(needs sky view; test 3 in docs/11)")
    print("\nbench checklist:", "OK" if not fails else f"{fails} failure(s)")
    return 1 if fails else 0


def cmd_sniff(a) -> int:
    import serial

    from flockfence.bridge import parse_rx_line
    from flockfence.config import Settings

    master = Settings.from_env().master_key
    print("listening... (Ctrl+C to stop)")
    with serial.Serial(a.port, 115200, timeout=0.5) as ser:
        ser.write(b"PING\n")
        while True:
            line = ser.readline().decode(errors="replace").strip()
            if not line:
                continue
            rx = parse_rx_line(line)
            if not rx:
                print("  base:", line)
                continue
            rssi, snr, frame = rx
            try:
                t, dev, ctr = P.peek_header(frame)
                fr = P.unseal(P.derive_device_key(master, dev), P.DIR_UP, frame)
                msg = P.decode_uplink(fr)
                body = json.dumps(msg.__dict__, default=str)
                print(f"{time.strftime('%H:%M:%S')} #{dev:<5} {P.MsgType(t).name:<10} rssi {rssi:6.1f} snr {snr:5.1f}  {body}")
            except Exception as e:
                print(f"{time.strftime('%H:%M:%S')} undecodable frame ({e}) rssi {rssi} len {len(frame)}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("diag")
    d.add_argument("--port", required=True)
    w = sub.add_parser("walk")
    w.add_argument("--port")
    w.add_argument("--virtual", action="store_true", help="run against the Python mirror (no hardware)")
    w.add_argument("--scenario", default="all", choices=["all", *SCENARIOS])
    w.add_argument("--fence", help="GeoJSON/KML fence (default: demo paddock)")
    w.add_argument("--edge", type=int, default=0, help="which fence edge to walk across")
    w.add_argument("--radio", action="store_true", help="keep the radio on (events also reach the server)")
    s = sub.add_parser("sniff")
    s.add_argument("--port", required=True)
    a = p.parse_args()
    if a.cmd == "walk" and not a.virtual and not a.port:
        p.error("walk needs --port or --virtual")
    return {"diag": cmd_diag, "walk": cmd_walk, "sniff": cmd_sniff}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
