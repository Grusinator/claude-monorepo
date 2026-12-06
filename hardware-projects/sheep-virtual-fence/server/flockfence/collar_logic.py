"""Python mirror of firmware/collar/src/fence_logic.cpp + stimulus limits.

Used by the simulator and by unit tests that pin down the welfare rules. Keep it line-for-line
equivalent with the C++; when you change one, change the other and re-run the tests.
"""
from __future__ import annotations

from dataclasses import dataclass

from .geo import Fence
from .protocol import CollarConfig, Event, State

GNSS_MIN_SATS = 6
STIM_OUTSIDE_LIMIT_M = 5.0
STIM_HARD_MAX_PULSE_MS = 1000
STIM_BOOT_HOLDOFF_MS = 120_000
STIM_HARD_MAX_PER_2MIN = 3
STIM_HARD_MAX_PER_HOUR = 10
STIM_HARD_MIN_GAP_MS = 5000
STIM_HARD_MAX_PER_EVENT = 3
STIM_HARD_MAX_PER_DAY = 20
STIM_MIN_BATT_MV = 3350

OUTWARD_TREND_M = -0.8
INWARD_TREND_M = 0.5
TURNBACK_TIMEOUT_MS = 10000
OUTSIDE_ESCAPE_MS = 60000
NO_FIX_STATE_MS = 30000
RETURN_FIXES = 3
HIST = 12


@dataclass
class Fix:
    valid: bool
    lat: float
    lon: float
    hacc_dm: int
    sats: int
    ms: int


@dataclass
class Output:
    audio_on: bool = False
    audio_hz: int = 0
    request_pulse: bool = False
    event: int = 0
    event_arg: int = 0


class FenceLogic:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.state = State.NO_FENCE
        self.have_d = False
        self.d_ema = 0.0
        self.hist: list[tuple[int, float]] = []
        self.outward = self.inward = False
        self.last_fix_ms = 0
        self.last_outward_ms = 0
        self.audio_active_ms = 0
        self.outside_since_ms = 0
        self.bad_fix_since_ms = 0
        self.pulses_event = 0
        self.return_count = 0
        self.gnss_lost_reported = False
        self.escape_event_pending = False

    def clear_escape(self) -> None:
        if self.state == State.ESCAPED:
            self.state = State.NEAR
        self.pulses_event = 0
        self.return_count = 0
        self.outside_since_ms = 0
        self.escape_event_pending = False

    def needs_continuous_gnss(self, cfg: CollarConfig) -> bool:
        if self.state in (State.NEAR, State.WARNING, State.ESCAPED):
            return True
        return self.have_d and self.d_ema < cfg.near_dist_m

    def _trend(self, now: int) -> float:
        if len(self.hist) < 2:
            return 0.0
        newest_d = self.hist[-1][1]
        best, best_err = None, 1e9
        for ms, d in self.hist[:-1]:
            age = now - ms
            if age < 2500 or age > 8000:
                continue
            err = abs(age - 4000)
            if err < best_err:
                best, best_err = d, err
        return 0.0 if best is None else newest_d - best

    @staticmethod
    def pitch_for(d: float, warn: float) -> int:
        frac = max(0.0, min(1.0, (warn - d) / warn))
        return int(600 + frac * 2600)

    def on_pulse_delivered(self, max_per_event: int) -> Output:
        out = Output()
        self.pulses_event += 1
        self.audio_active_ms = 0
        out.event, out.event_arg = Event.PULSE, self.pulses_event
        if self.pulses_event >= max_per_event:
            self.state = State.ESCAPED
            self.return_count = 0
            self.escape_event_pending = True
        return out

    def on_fix(self, fix: Fix, fence: Fence | None, cfg: CollarConfig) -> Output:
        out = Output()
        now = fix.ms
        dt = now - self.last_fix_ms if self.last_fix_ms else 1000
        self.last_fix_ms = now

        if fence is None:
            self.state = State.NO_FENCE
            self.have_d = False
            return out

        good = fix.valid and fix.sats >= GNSS_MIN_SATS and fix.hacc_dm <= cfg.max_hacc_dm
        if not good:
            if not self.bad_fix_since_ms:
                self.bad_fix_since_ms = now
            if self.state == State.WARNING:
                self.state = State.NEAR
            if now - self.bad_fix_since_ms > NO_FIX_STATE_MS and self.state != State.ESCAPED:
                self.state = State.NO_FIX
                if not self.gnss_lost_reported:
                    self.gnss_lost_reported = True
                    out.event = Event.GNSS_LOST
            self.outward = self.inward = False
            return out
        self.bad_fix_since_ms = 0
        self.gnss_lost_reported = False

        d_raw = fence.signed_distance(fix.lat, fix.lon)
        if not self.have_d or dt > 10000:
            self.d_ema = d_raw
            self.hist = []
        else:
            self.d_ema = 0.5 * d_raw + 0.5 * self.d_ema
        self.have_d = True
        self.hist.append((now, self.d_ema))
        self.hist = self.hist[-HIST:]
        tr = self._trend(now)
        self.outward = tr < OUTWARD_TREND_M
        self.inward = tr > INWARD_TREND_M
        d = self.d_ema
        warn = float(cfg.warn_dist_m)

        if self.state == State.ESCAPED:
            if self.escape_event_pending:
                self.escape_event_pending = False
                out.event, out.event_arg = Event.ESCAPED, 1
                return out
            if d > warn:
                self.return_count += 1
                if self.return_count >= RETURN_FIXES:
                    self.state = State.SAFE if d > cfg.near_dist_m else State.NEAR
                    self.pulses_event = 0
                    self.return_count = 0
                    self.outside_since_ms = 0
                    out.event = Event.RETURNED
            else:
                self.return_count = 0
            return out

        if d < -STIM_OUTSIDE_LIMIT_M:
            self.state = State.ESCAPED
            self.return_count = 0
            self.outside_since_ms = now
            out.event, out.event_arg = Event.ESCAPED, 0
            return out

        if d < 0 and self.state != State.WARNING:
            if not self.outside_since_ms:
                self.outside_since_ms = now
            if now - self.outside_since_ms > OUTSIDE_ESCAPE_MS:
                self.state = State.ESCAPED
                self.return_count = 0
                out.event, out.event_arg = Event.ESCAPED, 2
                return out
        elif d >= 0:
            self.outside_since_ms = 0

        if self.state == State.WARNING:
            if self.outward:
                self.last_outward_ms = now
                self.audio_active_ms += min(dt, 2000)
                out.audio_on = True
                out.audio_hz = self.pitch_for(d, warn)
                if self.audio_active_ms >= cfg.min_audio_ms and d <= cfg.pulse_dist_m:
                    out.request_pulse = True
            else:
                back = self.inward and d > warn
                if back or now - self.last_outward_ms > TURNBACK_TIMEOUT_MS or d > warn + 3.0:
                    self.state = State.SAFE if d > cfg.near_dist_m else State.NEAR
                    out.event = Event.TURNED_BACK
            return out

        if 0 <= d <= warn and self.outward:
            self.state = State.WARNING
            self.audio_active_ms = 0
            self.pulses_event = 0
            self.last_outward_ms = now
            out.audio_on = True
            out.audio_hz = self.pitch_for(d, warn)
            out.event = Event.WARNING_START
            return out
        self.state = State.SAFE if d > cfg.near_dist_m else State.NEAR
        return out


class Stimulus:
    """Mirror of stimulus.cpp limits (no hardware)."""

    def __init__(self) -> None:
        self.pulses_today = 0
        self.last_pulse_ms: int | None = None
        self.recent: list[int] = []
        self.disarmed = False

    def armed(self, cfg: CollarConfig) -> bool:
        return (cfg.stim_enabled and not cfg.learning_mode and not self.disarmed
                and cfg.max_pulses_event > 0 and cfg.max_pulses_day > 0)

    def try_pulse(self, cfg: CollarConfig, pulses_this_event: int, batt_mv: int, fix_fresh: bool,
                  now: int) -> int:
        """Returns 0 delivered, else STIM_INHIBITED reason code."""
        if not self.armed(cfg):
            return 2
        if not fix_fresh:
            return 1
        if (pulses_this_event >= min(cfg.max_pulses_event, STIM_HARD_MAX_PER_EVENT)
                or self.pulses_today >= min(cfg.max_pulses_day, STIM_HARD_MAX_PER_DAY)):
            return 3
        if (sum(1 for t in self.recent if now - t < 120_000) >= STIM_HARD_MAX_PER_2MIN
                or sum(1 for t in self.recent if now - t < 3_600_000) >= STIM_HARD_MAX_PER_HOUR):
            return 3
        if batt_mv < STIM_MIN_BATT_MV:
            return 4
        if now < STIM_BOOT_HOLDOFF_MS:
            return 5
        if self.last_pulse_ms is not None and now - self.last_pulse_ms < STIM_HARD_MIN_GAP_MS:
            return 5
        self.last_pulse_ms = now
        self.pulses_today += 1
        self.recent = (self.recent + [now])[-10:]
        return 0
