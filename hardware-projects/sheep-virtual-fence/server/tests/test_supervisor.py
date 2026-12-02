"""Independent pulse supervisor (second channel of PB2 rev3): welfare limits under faults.

The supervisor's rules live in firmware/supervisor/supervisor_rules.h. supervisor_model.py reads
its constants from that header and transcribes the state machine.
"""
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "firmware" / "supervisor"))

from supervisor_model import C, Supervisor, legit_request, merge, run, square  # noqa: E402

from flockfence.collar_logic import STIM_BOOT_HOLDOFF_MS, Stimulus  # noqa: E402
from flockfence.protocol import CollarConfig  # noqa: E402

BOOT = C["SUP_BOOT_HOLDOFF_MS"]
HDR = (ROOT / "firmware/supervisor/supervisor_rules.h").read_text(encoding="utf-8")
FW_CFG = (ROOT / "firmware/collar/config.h").read_text(encoding="utf-8")


def pulses(trans):
    """EN transitions -> list of (start, duration_ms)."""
    out, start = [], None
    for t, en in trans:
        if en:
            start = t
        elif start is not None:
            out.append((start, t - start))
            start = None
    return out


def check_limits(ps):
    """The supervisor's hard guarantees, whatever STIM does (REQ-SAF-06)."""
    for _, d in ps:
        assert d <= C["SUP_MAX_PULSE_MS"]
    for (a, da), (b, _) in zip(ps, ps[1:]):
        assert b - (a + da) >= C["SUP_MIN_GAP_MS"]
    starts = [s for s, _ in ps]
    for i, s in enumerate(starts):
        assert sum(1 for x in starts[i:] if x - s < C["SUP_WIN_SHORT_MS"]) <= C["SUP_MAX_SHORT"]
        assert sum(1 for x in starts[i:] if x - s < C["SUP_WIN_HOUR_MS"]) <= C["SUP_MAX_HOUR"]


# verifies: REQ-SAF-06
def test_model_constants_come_from_the_c_header():
    for name in ("SUP_MAX_PULSE_MS", "SUP_MIN_GAP_MS", "SUP_MAX_SHORT", "SUP_MAX_DAY", "SUP_BOOT_HOLDOFF_MS"):
        assert re.search(rf"#define\s+{name}\s+{C[name]}", HDR), name


# verifies: REQ-SAF-06
def test_supervisor_is_looser_than_firmware_so_it_only_bites_on_faults():
    fw = {m.group(1): int(m.group(2)) for m in re.finditer(r"#define\s+(STIM_\w+)\s+(\d+)", FW_CFG)}
    assert C["SUP_MAX_PULSE_MS"] > fw["STIM_HARD_MAX_PULSE_MS"]
    assert C["SUP_MIN_GAP_MS"] < fw["STIM_HARD_MIN_GAP_MS"]
    assert C["SUP_MAX_SHORT"] >= fw["STIM_HARD_MAX_PER_2MIN"] and C["SUP_WIN_SHORT_MS"] < 120_000
    assert C["SUP_MAX_HOUR"] >= fw["STIM_HARD_MAX_PER_HOUR"] and C["SUP_WIN_HOUR_MS"] < 3_600_000
    assert C["SUP_MAX_DAY"] > fw["STIM_HARD_MAX_PER_DAY"]
    assert fw["STIM_PREAMBLE_HIGH_MS"] == fw["STIM_PREAMBLE_LOW_MS"] == 30
    assert C["SUP_PRE_MIN_MS"] < 30 < C["SUP_PRE_MAX_MS"]


# verifies: REQ-FUN-16 REQ-SAF-06
def test_legit_event_of_three_pulses_passes():
    t0 = BOOT + 1000
    trans, s = run(merge(*[legit_request(t0 + i * 6060, 1000) for i in range(3)]), t0 + 20_000)
    ps = pulses(trans)
    assert len(ps) == 3 and all(abs(d - 1000) <= 1 for _, d in ps), ps
    assert s.refused == 0


# verifies: REQ-SAF-09
def test_stuck_high_without_preamble_never_conducts():
    trans, _ = run([(BOOT + 1000, 1)], BOOT + 30_000)
    assert pulses(trans) == []


# verifies: REQ-SAF-06
def test_firmware_hang_during_a_pulse_is_cut_at_1100_ms():
    t0 = BOOT + 1000
    stuck = [(t0, 1), (t0 + 30, 0), (t0 + 60, 1)]  # preamble, then stuck high
    ps = pulses(run(stuck, t0 + 20_000)[0])
    assert len(ps) == 1 and ps[0][1] == C["SUP_MAX_PULSE_MS"]


# verifies: REQ-SAF-07
def test_supervisor_boot_holdoff():
    ps = pulses(run(legit_request(5000, 500), 10_000)[0])
    assert ps == []


# verifies: REQ-SAF-09 REQ-SAF-06
def test_toggling_patterns_never_conduct_or_stay_bounded():
    for period, high in [(100, 50), (100, 10), (1000, 500), (2, 1), (66, 33), (60, 30)]:
        t0 = BOOT + 1000
        ps = pulses(run(square(t0, t0 + 300_000, period, high), t0 + 300_000)[0])
        check_limits(ps)
        # 33/33 and 30/30 ms toggles look like a preamble: at most one short pulse, then lockout
        assert sum(d for _, d in ps) <= 100, (period, high, ps)


# verifies: REQ-SAF-06 REQ-SAF-10
def test_random_stim_fuzz_respects_all_limits():
    rng = random.Random(7)
    for trial in range(30):
        edges, t, level = [], BOOT, 0
        while t < BOOT + 900_000:
            t += rng.choice([rng.randint(20, 45), rng.randint(1, 2000), rng.randint(2000, 20000)])
            level ^= 1
            edges.append((t, level))
        check_limits(pulses(run(edges, BOOT + 900_000)[0]))


# verifies: REQ-SAF-06 REQ-SAF-08
def test_main_mcu_crash_loop_cannot_bypass_supervisor():
    """Main MCU reboots every 3 s and fires a legit-looking request right away (a firmware bug that
    also defeats its own boot hold-off). The supervisor keeps its own counts."""
    t0 = BOOT + 1000
    edges = merge(*[legit_request(t0 + i * 3000, 1000) for i in range(200)])
    ps = pulses(run(edges, t0 + 600_000)[0])
    check_limits(ps)
    assert len(ps) <= 3 * (600_000 // C["SUP_WIN_SHORT_MS"] + 1)


# verifies: REQ-SAF-05 REQ-SAF-06 REQ-FUN-16
def test_channels_agree_on_every_firmware_legit_sequence():
    """Whatever the main firmware's own limits allow, the supervisor also allows (so it never
    silently swallows a pulse the firmware logged as delivered)."""
    rng = random.Random(3)
    cfg = CollarConfig(stim_enabled=True, learning_mode=False, max_pulses_day=20).clamp()
    for trial in range(40):
        st = Stimulus()
        t = STIM_BOOT_HOLDOFF_MS + rng.randint(0, 60_000)  # same uptime base on both
        reqs, ev = [], 0
        while t < STIM_BOOT_HOLDOFF_MS + 2 * 3_600_000:
            if st.try_pulse(cfg, ev, 4000, True, t) == 0:
                reqs.append(t)
                ev = (ev + 1) % 3
            t += rng.choice([5000, 6000, 30_000, 120_000, 300_000])
        # the firmware's `now` is taken before the preamble; the pulse starts 60 ms later
        edges = merge(*[legit_request(r, cfg.pulse_ms) for r in reqs])
        trans, sup = run(edges, reqs[-1] + 2000 if reqs else 0)
        assert sup.refused == 0 and len(pulses(trans)) == len(reqs), (trial, sup.refused, len(reqs))
