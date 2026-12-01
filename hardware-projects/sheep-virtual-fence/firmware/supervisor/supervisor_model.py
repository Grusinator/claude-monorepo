"""Python model of the pulse supervisor (supervisor_rules.h), line for line.

The constants are READ FROM the C header, so the model and the firmware cannot drift apart on
numbers. The state machine is a direct transcription; server/tests/test_supervisor.py runs it
against the welfare requirements, and hardware/sim/run.py uses it to drive Q3 in the SPICE
co-simulation of PB2 rev3.
"""
from __future__ import annotations

import re
from pathlib import Path

_H = Path(__file__).with_name("supervisor_rules.h").read_text(encoding="utf-8")
C = {m.group(1): int(m.group(2)) for m in
     re.finditer(r"#define\s+(SUP_\w+)\s+(\d+)UL?\b", _H)}
C.update({m.group(1): int(m.group(2)) for m in re.finditer(r"#define\s+(SUP_\w+)\s+(\d+)\s", _H)})
C["SUP_RING"] = C["SUP_MAX_DAY"]

IDLE, PRE_HIGH, PRE_LOW, PULSE, WAIT_LOW = range(5)


class Supervisor:
    def __init__(self) -> None:
        self.state = IDLE
        self.en = 0
        self.t_edge = 0
        self.t_on = 0
        self.t_end = 0
        self.ever = False
        self.locked = False
        self.lockout_until = 0
        self.ring: list[int] = []        # pulse start times, newest last (max SUP_RING)
        self.edges: list[int] = []       # last SUP_TOGGLE_EDGES rising edges
        self.last_stim = 0
        self.delivered = 0
        self.refused = 0

    def count_since(self, now: int, win: int) -> int:
        return sum(1 for t in self.ring if now - t < win)

    def allowed(self, now: int) -> bool:
        if now < C["SUP_BOOT_HOLDOFF_MS"]:
            return False
        if self.locked and now < self.lockout_until:
            return False
        if self.ever and now - self.t_end < C["SUP_MIN_GAP_MS"]:
            return False
        if self.count_since(now, C["SUP_WIN_SHORT_MS"]) >= C["SUP_MAX_SHORT"]:
            return False
        if self.count_since(now, C["SUP_WIN_HOUR_MS"]) >= C["SUP_MAX_HOUR"]:
            return False
        if self.count_since(now, C["SUP_WIN_DAY_MS"]) >= C["SUP_MAX_DAY"]:
            return False
        return True

    def _rising(self, now: int) -> None:
        self.edges.append(now)
        n = C["SUP_TOGGLE_EDGES"]
        if len(self.edges) > n:
            self.edges.pop(0)
        if len(self.edges) == n and now - self.edges[0] < C["SUP_TOGGLE_WIN_MS"]:
            self.locked = True
            self.lockout_until = now + C["SUP_LOCKOUT_MS"]

    def step(self, now: int, stim: int) -> int:
        rise = stim and not self.last_stim
        fall = (not stim) and self.last_stim
        self.last_stim = stim
        if rise:
            self._rising(now)
        dt = now - self.t_edge
        lo, hi = C["SUP_PRE_MIN_MS"], C["SUP_PRE_MAX_MS"]
        if self.state == IDLE:
            if rise:
                self.state, self.t_edge = PRE_HIGH, now
        elif self.state == PRE_HIGH:
            if fall:
                self.state = PRE_LOW if lo <= dt <= hi else IDLE
                self.t_edge = now
            elif dt > hi:
                self.state = WAIT_LOW
        elif self.state == PRE_LOW:
            if rise:
                self.t_edge = now
                if lo <= dt <= hi and self.allowed(now):
                    self.state, self.en, self.t_on, self.ever = PULSE, 1, now, True
                    self.ring.append(now)
                    if len(self.ring) > C["SUP_RING"]:
                        self.ring.pop(0)
                    self.delivered += 1
                else:
                    self.state = WAIT_LOW
                    self.refused += 1
            elif dt > hi:
                self.state = IDLE
        elif self.state == PULSE:
            if fall:
                self.en, self.t_end, self.state, self.t_edge = 0, now, IDLE, now
            elif now - self.t_on >= C["SUP_MAX_PULSE_MS"]:
                self.en, self.t_end, self.state = 0, now, WAIT_LOW
        elif self.state == WAIT_LOW:
            if fall:
                self.state, self.t_edge = IDLE, now
        if self.locked and now >= self.lockout_until:
            self.locked = False
        return self.en


def run(edges: list[tuple[int, int]], t_end_ms: int, sup: Supervisor | None = None
        ) -> tuple[list[tuple[int, int]], Supervisor]:
    """Event-driven run. edges: sorted [(t_ms, level)] of the STIM line (starts LOW).
    Steps every 1 ms only while the state machine is timing something, else jumps to the next
    edge. Returns EN transitions [(t, en)] and the model."""
    s = sup or Supervisor()
    out: list[tuple[int, int]] = []
    last_en, level, i, t = 0, 0, 0, 0
    n = len(edges)
    while t < t_end_ms:
        while i < n and edges[i][0] <= t:
            level = edges[i][1]
            i += 1
        en = s.step(t, level)
        if en != last_en:
            out.append((t, en))
            last_en = en
        nxt = edges[i][0] if i < n else t_end_ms
        busy = s.state in (PRE_HIGH, PRE_LOW, PULSE)
        t = t + 1 if busy or nxt <= t + 1 else nxt
    return out, s


def merge(*edge_lists: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """OR of several non-overlapping STIM patterns."""
    return sorted(e for el in edge_lists for e in el)


def legit_request(start_ms: int, pulse_ms: int, pre_hi: int = 30, pre_lo: int = 30) -> list[tuple[int, int]]:
    """STIM edges the main firmware produces (Stimulus::fire)."""
    a = start_ms
    return [(a, 1), (a + pre_hi, 0), (a + pre_hi + pre_lo, 1), (a + pre_hi + pre_lo + pulse_ms, 0)]


def square(t0: int, t1: int, period: int, high: int) -> list[tuple[int, int]]:
    out = []
    t = t0
    while t < t1:
        out += [(t, 1), (t + high, 0)]
        t += period
    return out
