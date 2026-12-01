"""The hardware-in-the-loop scenarios (tools/collar_bench.py) must pass on the Python mirror.

On real hardware the same scenarios run with:  python tools/collar_bench.py walk --port COMx
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import collar_bench as cb  # noqa: E402
from flockfence.geo import Fence  # noqa: E402
from flockfence.protocol import CollarConfig  # noqa: E402

FENCE = Fence(cb.DEMO_FENCE)


@pytest.mark.parametrize("name", list(cb.SCENARIOS))
# verifies: REQ-FUN-15 REQ-SAF-03
def test_scenario_passes_on_mirror(name):
    ok, problems = cb.run_scenario(cb.VirtualCollar(), cb.SCENARIOS[name], FENCE, verbose=False)
    assert ok, problems


@pytest.mark.parametrize("edge", range(len(cb.DEMO_FENCE)))
# verifies: REQ-FUN-15
def test_position_helper_is_signed_distance(edge):
    for d in (20, 3, -4):
        assert FENCE.signed_distance(*cb.position(FENCE, d, edge)) == pytest.approx(d, abs=0.3)


# verifies: REQ-SAF-04 REQ-SAF-05
def test_armed_crossing_pulses_at_most_three_times():
    cfg = CollarConfig(stim_enabled=True, learning_mode=False, min_audio_ms=3000, pulse_dist_m=10).clamp()
    sc = cb.Scenario("armed", "", cb.hold(40, 3) + cb.ramp(40, -20, 0.3))
    target = cb.VirtualCollar(cfg)
    target.fence_set(FENCE.vertices)
    lines = []
    for st in sc.steps:
        lines += target.tick(st, FENCE, 0)
    delivered = [l for l in lines if l == "PULSE result 0"]
    assert 1 <= len(delivered) <= 3
    assert any(l.startswith("EVENT 4") for l in lines)  # ESCAPED after the limit


# verifies: REQ-SAF-11
def test_low_battery_blocks_pulse():
    cfg = CollarConfig(stim_enabled=True, learning_mode=False, min_audio_ms=3000, pulse_dist_m=10).clamp()
    sc = cb.Scenario("lowbatt", "", [cb.Step(None, cmd="BATT 3300")] + cb.hold(40, 3) + cb.ramp(40, -3, 0.3))
    target = cb.VirtualCollar(cfg)
    target.fence_set(FENCE.vertices)
    lines = []
    for st in sc.steps:
        lines += target.tick(st, FENCE, 0)
    assert "PULSE result 0" not in lines
    assert "PULSE result 4" in lines
