"""Pins down the animal-welfare rules of the fence logic (mirror of the firmware)."""
from flockfence.collar_logic import STIM_BOOT_HOLDOFF_MS as B, FenceLogic, Fix, Stimulus
from flockfence.geo import Fence
from flockfence.protocol import CollarConfig, Event, State

from .conftest import SQUARE

FENCE = Fence(SQUARE)
SOUTH_LAT = 55.6200
LON = 11.8516
M = 1 / 111195.0  # degrees latitude per metre


def walk(logic, cfg, start_d, end_d, speed=1.0, t0=0, hacc=15, sats=10, stim=None, batt=4000):
    """Walk north->south across the south edge. d>0 inside. Returns list of (t, d, output)."""
    out = []
    t = t0
    d = start_d
    step = -speed if end_d < start_d else speed
    while (d > end_d) if step < 0 else (d < end_d):
        fix = Fix(True, SOUTH_LAT + d * M, LON, hacc, sats, t)
        o = logic.on_fix(fix, FENCE, cfg)
        if o.request_pulse and stim is not None:
            if stim.try_pulse(cfg, logic.pulses_event, batt, True, B + t) == 0:
                o2 = logic.on_pulse_delivered(cfg.max_pulses_event)
                o.event, o.event_arg = o2.event, o2.event_arg
        out.append((t, d, o))
        t += 1000
        d += step
    return out


def events(trace):
    return [o.event for _, _, o in trace if o.event]


def armed_cfg(**kw):
    c = CollarConfig(stim_enabled=True, learning_mode=False, **kw)
    return c.clamp()


# verifies: REQ-FUN-01
def test_far_inside_is_safe_and_silent():
    lg = FenceLogic()
    tr = walk(lg, CollarConfig(), 90, 60)
    assert lg.state == State.SAFE
    assert not any(o.audio_on for _, _, o in tr)


# verifies: REQ-FUN-01
def test_warning_starts_only_when_moving_outward_in_zone():
    lg = FenceLogic()
    tr = walk(lg, CollarConfig(), 40, 6)
    assert Event.WARNING_START in events(tr)
    first = next(d for _, d, o in tr if o.event == Event.WARNING_START)
    assert first <= 10.5  # warn_dist 10 m (+ smoothing lag)
    assert lg.state == State.WARNING


# verifies: REQ-FUN-01
def test_pitch_rises_toward_the_line():
    lg = FenceLogic()
    tr = walk(lg, CollarConfig(), 30, 1, speed=0.5)
    hz = [o.audio_hz for _, _, o in tr if o.audio_on]
    assert hz and hz[-1] > hz[0]


# verifies: REQ-SAF-02
def test_no_pulse_before_minimum_audio():
    lg, st = FenceLogic(), Stimulus()
    cfg = armed_cfg(min_audio_ms=8000)
    tr = walk(lg, cfg, 40, -3, speed=1.0, stim=st)
    pulses = [(t, d) for t, d, o in tr if o.event == Event.PULSE]
    warn_t = next(t for t, _, o in tr if o.event == Event.WARNING_START)
    assert pulses, "an armed collar should pulse a sheep that ignores the tone"
    assert pulses[0][0] - warn_t >= 8000


# verifies: REQ-SAF-01
def test_learning_mode_never_pulses():
    lg, st = FenceLogic(), Stimulus()
    cfg = CollarConfig(stim_enabled=True, learning_mode=True)
    tr = walk(lg, cfg, 40, -4, stim=st)
    assert Event.PULSE not in events(tr)
    assert st.pulses_today == 0


# verifies: REQ-SAF-03
def test_poor_fix_silences_and_never_pulses():
    lg, st = FenceLogic(), Stimulus()
    cfg = armed_cfg()
    tr = walk(lg, cfg, 40, -4, hacc=80, stim=st)  # 8 m accuracy > 5 m limit
    assert not any(o.audio_on or o.request_pulse for _, _, o in tr)


# verifies: REQ-FUN-02
def test_turning_back_stops_warning():
    lg = FenceLogic()
    cfg = CollarConfig()
    tr1 = walk(lg, cfg, 30, 5)
    assert lg.state == State.WARNING
    tr2 = walk(lg, cfg, 5, 25, t0=tr1[-1][0] + 1000)
    assert Event.TURNED_BACK in events(tr2)
    assert lg.state in (State.NEAR, State.SAFE)
    assert not tr2[-1][2].audio_on


# verifies: REQ-SAF-04 REQ-FUN-03
def test_max_pulses_then_escape_and_silence():
    lg, st = FenceLogic(), Stimulus()
    cfg = armed_cfg(min_audio_ms=3000, pulse_dist_m=10)
    # a determined sheep walking slowly through the zone and beyond
    tr = walk(lg, cfg, 40, -20, speed=0.4, stim=st)
    ev = events(tr)
    assert ev.count(Event.PULSE) <= 3
    assert Event.ESCAPED in ev
    i = ev.index(Event.ESCAPED)
    assert Event.PULSE not in ev[i:]
    after = [o for t, d, o in tr if lg.state == State.ESCAPED and d < -6]
    assert all(not o.audio_on for o in after)


# verifies: REQ-SAF-04
def test_far_outside_escapes_without_pulse():
    lg, st = FenceLogic(), Stimulus()
    cfg = armed_cfg()
    walk(lg, cfg, 50, 40, stim=st)  # establish inside
    # GNSS gap then sheep is 20 m outside (e.g. pushed through by the flock)
    o = lg.on_fix(Fix(True, SOUTH_LAT - 20 * M, LON, 15, 10, 200000), FENCE, cfg)
    assert o.event == Event.ESCAPED and not o.request_pulse


# verifies: REQ-FUN-03
def test_return_after_escape():
    lg = FenceLogic()
    cfg = CollarConfig()
    lg.on_fix(Fix(True, SOUTH_LAT - 20 * M, LON, 15, 10, 1000), FENCE, cfg)
    assert lg.state == State.ESCAPED
    tr = walk(lg, cfg, 5, 30, t0=20000)
    assert Event.RETURNED in events(tr)


# verifies: REQ-SAF-05 REQ-SAF-11 REQ-SAF-12
def test_stimulus_hard_limits():
    st = Stimulus()
    cfg = armed_cfg(max_pulses_day=20)
    assert st.try_pulse(cfg, 0, 4000, True, B) == 0
    assert st.try_pulse(cfg, 1, 4000, True, B + 1000) == 5      # < 5 s gap
    assert st.try_pulse(cfg, 3, 4000, True, B + 10000) == 3     # per-event limit
    assert st.try_pulse(cfg, 1, 3200, True, B + 20000) == 4     # battery
    assert st.try_pulse(cfg, 1, 4000, False, B + 30000) == 1    # stale fix
    st.disarmed = True
    assert st.try_pulse(cfg, 1, 4000, True, B + 40000) == 2


def test_stimulus_boot_holdoff():
    """REQ-SAF-07: no stimulus for 2 min after any reboot (crash loops cannot pulse)."""
    st = Stimulus()
    cfg = armed_cfg()
    assert st.try_pulse(cfg, 0, 4000, True, 0) == 5
    assert st.try_pulse(cfg, 0, 4000, True, B - 1) == 5
    assert st.try_pulse(cfg, 0, 4000, True, B) == 0
