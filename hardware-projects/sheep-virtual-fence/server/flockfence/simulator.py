"""Mock lab: virtual collars that speak the real radio protocol to the real service.

Each SimCollar runs the Python mirror of the firmware fence logic (collar_logic.py), the firmware's
power ladder, and handles downlinks exactly like collar.ino (CONFIG, FENCE_CHUNK, COMMAND, PULL).
Everything a real deployment can do wrong can be injected: behaviours (graze, wander to the fence,
bolt through it, lie still), GNSS quality, radio loss, offline collars, battery drain, teleports.

Logic runs on *simulated* time (so --speed keeps the welfare timings consistent); reports go out
on wall-clock time so the server sees a realistic stream.
"""
from __future__ import annotations

import logging
import math
import random
import threading
import time
from dataclasses import dataclass

from . import protocol as P
from .collar_logic import STIM_MIN_BATT_MV, FenceLogic, Fix, Stimulus, STIM_BOOT_HOLDOFF_MS
from .geo import Fence
from .service import FlockService

log = logging.getLogger("flockfence.sim")

M_PER_DEG_LAT = 111195.0
BEHAVIOURS = ("graze", "wander", "bolt", "rest", "follow", "goto")
GNSS_MODES = ("good", "degraded", "none")

# firmware power ladder (config.h)
BATT_ECONOMY_MV, BATT_CRITICAL_MV, BATT_HIBERNATE_MV, BATT_RESUME_MV = 3550, 3350, 3200, 3500


@dataclass
class SheepTraits:
    curiosity: float   # chance per minute to head for the fence (behaviour "graze")
    learn_rate: float  # how fast the tone alone starts working


class SimCollar:
    def __init__(self, device_id: int, key: bytes, start: tuple[float, float], rng: random.Random,
                 report_interval_s: float = 20):
        self.id = device_id
        self.key = key
        self.rng = rng
        self.lat, self.lon = start
        self.heading = rng.uniform(0, 2 * math.pi)
        self.speed = 0.0
        # monotonic across server restarts (the DB remembers the last counter it accepted)
        self.counter = int(time.time() * 10) & 0x7FFFFFFF
        self.last_down = 0
        self.cfg = P.CollarConfig()
        self.fence: Fence | None = None
        self.fence_ver = 0
        self.rx: dict | None = None
        self.logic = FenceLogic()
        self.stim = Stimulus()
        self.batt = rng.randint(3850, 4150)
        self.traits = SheepTraits(curiosity=rng.uniform(0.05, 0.4), learn_rate=rng.uniform(0.15, 0.5))
        self.respect = 0.0
        self.goal: tuple[float, float] | None = None
        self.turning_back_until = 0.0
        self.report_interval_s = report_interval_s
        self.next_report = 0.0
        self.events: list[tuple[int, int]] = []
        self.warn_today = 0
        self.activity = 0
        self.locate_until = 0.0
        self.audio_hz = 0
        self.sim_ms = 0
        self.boot_ms = -STIM_BOOT_HOLDOFF_MS  # lab collars start as 'booted long ago'
        # ---- injectable faults / modes (Lab)
        self.behaviour = "graze"
        self.gnss = "good"
        self.radio_loss = 0.0      # probability an uplink or downlink frame is lost
        self.online = True         # False = out of range: nothing reaches the base
        self.powered = True
        self.drain_mv_per_min = 0.0
        self.power_level = 0       # 0 normal, 1 economy, 2 critical, 3 hibernate
        self.stats = {"tx": 0, "lost": 0, "rx": 0}
        self.last_fix_ok = True

    # ------------------------------------------------------------------ radio
    def _frame(self, type_: int, payload: bytes) -> bytes:
        self.counter += 1
        return P.seal(self.key, type_, self.id, self.counter, P.DIR_UP, payload)

    def _lost(self, global_loss: float) -> bool:
        return not self.online or self.rng.random() < max(self.radio_loss, global_loss)

    def uplink(self, service: FlockService, type_: int, payload: bytes, global_loss: float = 0.0) -> bool:
        frame = self._frame(type_, payload)  # the counter advances even if the frame is lost
        self.stats["tx"] += 1
        if self._lost(global_loss):
            self.stats["lost"] += 1
            return False
        downs = service.handle_uplink(frame, rssi=-80 - self.rng.random() * 30, snr=5 + self.rng.random() * 5)
        for _ in range(12):
            if not downs or self._lost(global_loss):
                return True
            self.stats["rx"] += 1
            if not self._handle_downlink(downs[0]):
                return True
            pull = self._frame(P.MsgType.UP_PULL, self._pull().encode())
            downs = service.handle_uplink(pull)
        return True

    def _pull(self) -> P.Pull:
        nxt = 0xFF
        if self.rx:
            for i in range(self.rx["count"]):
                if i not in self.rx["chunks"]:
                    nxt = i
                    break
        return P.Pull(self.fence_ver, self.cfg.cfg_ver, self.rx["ver"] if self.rx else 0, nxt)

    def _handle_downlink(self, frame: bytes) -> bool:
        fr = P.unseal(self.key, P.DIR_DOWN, frame)
        if fr.counter <= self.last_down:
            return False
        self.last_down = fr.counter
        more = bool(fr.payload[0] & P.DL_FLAG_MORE)
        if fr.type == P.MsgType.DN_CONFIG:
            _, cfg = P.CollarConfig.decode(fr.payload)
            if cfg.cfg_ver != self.cfg.cfg_ver:  # duplicates are ignored, like the firmware
                self.cfg = cfg.clamp()
                self.events.append((P.Event.CONFIG_APPLIED, 0))
        elif fr.type == P.MsgType.DN_FENCE_CHUNK:
            ch = P.decode_fence_chunk(fr.payload)
            if ch.fence_ver == self.fence_ver and not self.rx:
                pass  # already have this version
            elif ch.total == 0:
                self.fence, self.fence_ver = None, ch.fence_ver
                self.logic.reset()
                self.events.append((P.Event.FENCE_APPLIED, 0))
            else:
                if not self.rx or self.rx["ver"] != ch.fence_ver:
                    self.rx = {"ver": ch.fence_ver, "count": ch.count, "total": ch.total, "chunks": {}}
                self.rx["chunks"][ch.idx] = ch.vertices
                if len(self.rx["chunks"]) == self.rx["count"]:
                    verts = [v for i in range(self.rx["count"]) for v in self.rx["chunks"][i]]
                    self.fence, self.fence_ver = Fence(verts), ch.fence_ver
                    self.rx = None
                    self.logic.reset()
                    self.events.append((P.Event.FENCE_APPLIED, 0))
        elif fr.type == P.MsgType.DN_COMMAND:
            cmd, arg = fr.payload[1], int.from_bytes(fr.payload[2:4], "little")
            if cmd == P.Command.LOCATE:
                self.locate_until = time.time() + (arg or 30)
            elif cmd == P.Command.DISARM:
                self.stim.disarmed = True
            elif cmd == P.Command.REARM:
                self.stim.disarmed = False
            elif cmd == P.Command.CLEAR_ESCAPE:
                self.logic.clear_escape()
            elif cmd == P.Command.REBOOT:
                self.logic.reset()
                self.events.append((-1, 0))  # marker: send HELLO
        return more

    # ------------------------------------------------------------------ movement
    def _toward(self, lat: float, lon: float) -> float:
        m_lon = M_PER_DEG_LAT * math.cos(math.radians(self.lat))
        return math.atan2((lat - self.lat) * M_PER_DEG_LAT, (lon - self.lon) * m_lon)

    def _dist_to(self, lat: float, lon: float) -> float:
        m_lon = M_PER_DEG_LAT * math.cos(math.radians(self.lat))
        return math.hypot((lat - self.lat) * M_PER_DEG_LAT, (lon - self.lon) * m_lon)

    def _point_outside(self, metres: float) -> tuple[float, float] | None:
        """A point `metres` beyond the nearest fence vertex/edge direction."""
        if not self.fence:
            return None
        cx, cy = self.fence.project(self.lat, self.lon)
        best = min(self.fence._xy, key=lambda p: math.dist(p, (cx, cy)))
        vx, vy = best[0] - cx, best[1] - cy
        n = math.hypot(vx, vy) or 1
        return self.fence.unproject(best[0] + vx / n * metres, best[1] + vy / n * metres)

    def _move(self, dt: float, now: float, flock_centre: tuple[float, float] | None) -> None:
        r = self.rng
        b = self.behaviour
        if b == "rest":
            self.speed = 0.0
        elif now < self.turning_back_until and self.fence:
            self.heading = self._toward(*self.fence.centroid())
            self.speed = 1.0
        elif b == "goto" and self.goal:
            self.heading = self._toward(*self.goal)
            self.speed = 0.8
            if self._dist_to(*self.goal) < 1.5:
                self.goal, self.behaviour = None, "graze"
        elif b == "bolt":
            if self.goal is None:
                self.goal = self._point_outside(40)
            if self.goal:
                self.heading = self._toward(*self.goal)
                self.speed = 2.0
                if self._dist_to(*self.goal) < 2:
                    self.goal, self.behaviour = None, "graze"
        elif b == "wander" or (b == "graze" and self.fence and self.goal is None
                               and r.random() < self.traits.curiosity * dt / 60):
            if self.goal is None:
                self.goal = self._point_outside(15)
            if self.goal:
                self.heading = self._toward(*self.goal)
                self.speed = 0.6
                if self._dist_to(*self.goal) < 2:
                    self.goal = None
        elif self.goal and b == "graze":
            self.heading = self._toward(*self.goal)
            self.speed = 0.6
            if self._dist_to(*self.goal) < 2:
                self.goal = None
        else:  # grazing random walk, staying loosely with the flock
            self.heading += r.gauss(0, 0.4)
            self.speed = max(0.0, min(0.5, self.speed + r.gauss(0, 0.1)))
            if b == "follow" and flock_centre and self._dist_to(*flock_centre) > 10:
                self.heading = self._toward(*flock_centre)
            if self.fence and self.fence.signed_distance(self.lat, self.lon) < 20:
                self.heading = self._toward(*self.fence.centroid())
        m_lon = M_PER_DEG_LAT * math.cos(math.radians(self.lat))
        self.lat += math.sin(self.heading) * self.speed * dt / M_PER_DEG_LAT
        self.lon += math.cos(self.heading) * self.speed * dt / m_lon
        if self.speed > 0.15:
            self.activity += int(round(dt))

    def teleport(self, lat: float, lon: float) -> None:
        self.lat, self.lon = lat, lon
        self.goal = None

    # ------------------------------------------------------------------ power ladder (mirror)
    def _update_power(self) -> None:
        mv, lvl = self.batt, self.power_level
        nxt = lvl
        if lvl == 0 and mv < BATT_ECONOMY_MV:
            nxt = 1
        elif lvl == 1:
            nxt = 2 if mv < BATT_CRITICAL_MV else (0 if mv > BATT_ECONOMY_MV + 100 else 1)
        elif lvl == 2:
            nxt = 3 if mv < BATT_HIBERNATE_MV else (1 if mv > BATT_CRITICAL_MV + 100 else 2)
        elif lvl == 3 and mv > BATT_RESUME_MV:
            nxt = 1
        if nxt > lvl:
            self.events.append((P.Event.LOW_BATTERY, nxt))
        self.power_level = nxt

    # ------------------------------------------------------------------ main step
    def _fix(self) -> Fix:
        noise = 0.7
        hacc, sats, valid = int(max(8, self.rng.gauss(18, 5))), self.rng.randint(8, 16), True
        if self.gnss == "degraded":
            noise, hacc, sats = 6.0, int(self.rng.uniform(60, 140)), self.rng.randint(4, 7)
        elif self.gnss == "none":
            valid, hacc, sats = False, 9999, self.rng.randint(0, 3)
        m_lon = M_PER_DEG_LAT * math.cos(math.radians(self.lat))
        return Fix(valid, self.lat + self.rng.gauss(0, noise) / M_PER_DEG_LAT,
                   self.lon + self.rng.gauss(0, noise) / m_lon, hacc, sats, self.sim_ms)

    def step(self, service: FlockService, dt: float, global_loss: float = 0.0,
             flock_centre: tuple[float, float] | None = None) -> None:
        if not self.powered:
            return
        now = time.time()
        self.sim_ms += int(dt * 1000)
        self.batt = max(3000, min(4180, self.batt - self.drain_mv_per_min * dt / 60
                                  + self.rng.choice((-1, 0, 0, 1)) * 0.2))
        self._update_power()
        if self.power_level == 3:  # hibernate: silent apart from rare status
            self.audio_hz = 0
            if now >= self.next_report:
                self.next_report = now + max(self.report_interval_s * 6, 60)
                self.send_status(service, global_loss)
            return

        self._move(dt, now, flock_centre)
        fix = self._fix()
        self.last_fix_ok = fix.valid and fix.hacc_dm <= self.cfg.max_hacc_dm
        out = self.logic.on_fix(fix, self.fence, self.cfg)
        self.audio_hz = out.audio_hz if out.audio_on else 0
        if out.event:
            if out.event == P.Event.WARNING_START:
                self.warn_today += 1
                if self.behaviour != "bolt" and self.rng.random() < self.respect:
                    self.goal = None
                    self.turning_back_until = now + 15 / max(dt, 0.1)
            self.events.append((out.event, out.event_arg))
        if out.request_pulse:
            batt = int(self.batt) if self.power_level < 2 else min(int(self.batt), STIM_MIN_BATT_MV - 1)
            res = self.stim.try_pulse(self.cfg, self.logic.pulses_event, batt, self.last_fix_ok,
                                     self.sim_ms - self.boot_ms)  # uptime, like millis()
            if res == 0:
                o2 = self.logic.on_pulse_delivered(min(self.cfg.max_pulses_event, 3))
                self.events.append((o2.event, o2.event_arg))
                if self.behaviour != "bolt":
                    self.goal = None
                    self.turning_back_until = now + 20 / max(dt, 0.1)
                self.respect = min(1.0, self.respect + self.traits.learn_rate)
        if self.logic.state == P.State.ESCAPED and self.behaviour not in ("bolt", "goto") \
                and self.rng.random() < 0.01:
            self.turning_back_until = now + 60

        if self.events:
            code, arg = self.events.pop(0)
            if code == -1:
                self.uplink(service, P.MsgType.UP_HELLO, P.Hello(0x0100, 0x04, self.fence_ver, self.cfg.cfg_ver).encode(),
                            global_loss)
            elif self.logic.state != P.State.WARNING or code != P.Event.CONFIG_APPLIED:
                d = self.logic.d_ema if self.logic.have_d else None
                self.uplink(service, P.MsgType.UP_EVENT, P.EventMsg(code, arg, self.lat, self.lon, d, int(self.batt)).encode(),
                            global_loss)
        elif now >= self.next_report:
            mult = {0: 1, 1: 3, 2: 6}.get(self.power_level, 6)
            self.next_report = now + self.report_interval_s * mult
            self.send_status(service, global_loss)

    def send_status(self, service: FlockService, global_loss: float = 0.0) -> None:
        d = self.logic.d_ema if self.logic.have_d else None
        flags = 0x80
        flags |= 0x01 if self.last_fix_ok else 0
        flags |= 0x02 if (self.stim.armed(self.cfg) and self.power_level < 2) else 0
        flags |= 0x04 if self.cfg.learning_mode else 0
        flags |= 0x08 if self.power_level == 1 else 0
        flags |= 0x10 if self.power_level >= 2 else 0
        flags |= 0x20 if self.speed > 0.15 else 0
        flags |= 0x40 if self.stim.disarmed else 0
        state = P.State.HIBERNATE if self.power_level == 3 else self.logic.state
        hacc = 1.8 if self.gnss == "good" else (9.5 if self.gnss == "degraded" else 99.0)
        st = P.Status(self.lat, self.lon, hacc, d, int(self.batt), 12, 11 if self.gnss == "good" else 3,
                      int(state), flags, self.fence_ver, self.cfg.cfg_ver, self.warn_today,
                      self.stim.pulses_today, self.activity, int(self.sim_ms / 3600000))
        if self.uplink(service, P.MsgType.UP_STATUS, st.encode(), global_loss):
            self.activity = 0

    def lab_view(self) -> dict:
        return {
            "id": self.id, "lat": self.lat, "lon": self.lon, "behaviour": self.behaviour,
            "gnss": self.gnss, "radio_loss": self.radio_loss, "online": self.online,
            "powered": self.powered, "batt_mv": int(self.batt), "drain_mv_per_min": self.drain_mv_per_min,
            "power_level": self.power_level, "state": P.State(self.logic.state).name,
            "audio_hz": self.audio_hz, "respect": round(self.respect, 2), "stats": dict(self.stats),
            "fence_ver": self.fence_ver, "cfg_ver": self.cfg.cfg_ver,
            "goal": list(self.goal) if self.goal else None,
            "locating": time.time() < self.locate_until,
        }


SCENARIOS: dict[str, tuple[str, str]] = {
    "calm": ("Calm day", "Reset: everyone grazes, perfect GPS and radio, healthy batteries."),
    "fence_test": ("Fence tester", "The first sheep repeatedly walks to the line: warnings, turn-backs, learning."),
    "breakout": ("Breakout", "Three sheep bolt through the same edge: pulses (if armed), ESCAPED alarms, return."),
    "cast_sheep": ("Cast sheep", "One sheep stops moving entirely: 'No movement' alarm after 6 reports."),
    "winter_battery": ("Winter battery", "Batteries drain fast: economy -> critical (stimulus off) -> hibernate."),
    "bad_gps": ("Bad GPS (woodland)", "Degraded accuracy for all, one with no fix: cues are suppressed, GNSS_LOST."),
    "dead_zone": ("Radio dead zone", "One collar out of range (offline alarm), one with 60 % packet loss (gaps)."),
    "base_outage": ("Base station outage", "Nothing gets through for 3 minutes, then traffic resumes."),
}


class Simulator(threading.Thread):
    def __init__(self, service: FlockService, device_ids: list[int], start: tuple[float, float],
                 speed: float = 1.0, seed: int | None = None, report_interval_s: float = 20):
        super().__init__(daemon=True, name="simulator")
        self.service = service
        self.speed = speed
        self.paused = False
        self.global_loss = 0.0
        self.rng = random.Random(seed)
        self.start_pos = start
        self.report_interval_s = report_interval_s
        self.lock = threading.RLock()
        self.collars: dict[int, SimCollar] = {}
        self.log: list[dict] = []
        self._timers: list[tuple[float, callable]] = []
        for i in device_ids:
            self._add(i)
        self._stop = threading.Event()

    # ------------------------------------------------------------------ control API (Lab)
    def _note(self, msg: str) -> None:
        self.log = ([{"ts": time.time(), "msg": msg}] + self.log)[:50]
        log.info("lab: %s", msg)

    def _add(self, device_id: int) -> SimCollar:
        c = SimCollar(device_id, self.service.key(device_id),
                      (self.start_pos[0] + self.rng.gauss(0, 0.0002), self.start_pos[1] + self.rng.gauss(0, 0.0003)),
                      self.rng, self.report_interval_s)
        self.collars[device_id] = c
        self.service.virtual_ids.add(device_id)
        return c

    def add_collar(self, device_id: int) -> SimCollar:
        with self.lock:
            c = self._add(device_id)
            c.uplink(self.service, P.MsgType.UP_HELLO, P.Hello(0x0100, 0, 0, 0).encode())
            self._note(f"virtual collar #{device_id} added")
            return c

    def remove_collar(self, device_id: int) -> None:
        with self.lock:
            self.collars.pop(device_id, None)
            self.service.virtual_ids.discard(device_id)
            self._note(f"virtual collar #{device_id} removed")

    def set_global(self, speed: float | None = None, paused: bool | None = None, loss: float | None = None) -> None:
        with self.lock:
            if speed is not None:
                self.speed = max(0.1, min(20.0, speed))
            if paused is not None:
                self.paused = paused
            if loss is not None:
                self.global_loss = max(0.0, min(1.0, loss))
            self._note(f"global: speed {self.speed}x, paused {self.paused}, loss {self.global_loss:.0%}")

    def set_collar(self, device_id: int, **kw) -> SimCollar:
        with self.lock:
            c = self.collars[device_id]
            if "behaviour" in kw and kw["behaviour"] is not None:
                if kw["behaviour"] not in BEHAVIOURS:
                    raise ValueError(f"behaviour must be one of {BEHAVIOURS}")
                c.behaviour, c.goal = kw["behaviour"], None
            if kw.get("gnss") is not None:
                if kw["gnss"] not in GNSS_MODES:
                    raise ValueError(f"gnss must be one of {GNSS_MODES}")
                c.gnss = kw["gnss"]
            if kw.get("radio_loss") is not None:
                c.radio_loss = max(0.0, min(1.0, float(kw["radio_loss"])))
            if kw.get("online") is not None:
                c.online = bool(kw["online"])
            if kw.get("powered") is not None:
                was = c.powered
                c.powered = bool(kw["powered"])
                if c.powered and not was:  # boot like the firmware
                    c.logic.reset()
                    c.boot_ms = c.sim_ms  # boot hold-off: no stimulus for 2 min
                    c.events.append((-1, 0))
            if kw.get("batt_mv") is not None:
                c.batt = max(3000, min(4200, int(kw["batt_mv"])))
            if kw.get("drain_mv_per_min") is not None:
                c.drain_mv_per_min = float(kw["drain_mv_per_min"])
            if kw.get("goto") is not None:
                c.goal, c.behaviour = tuple(kw["goto"]), "goto"
            if kw.get("teleport") is not None:
                c.teleport(*kw["teleport"])
            changed = {k: v for k, v in kw.items() if v is not None}
            self._note(f"#{device_id}: {changed}")
            return c

    def run_scenario(self, name: str) -> None:
        if name not in SCENARIOS:
            raise KeyError(name)
        with self.lock:
            cs = list(self.collars.values())
            self._timers.clear()
            self.global_loss = 0.0
            for c in cs:  # common reset
                c.behaviour, c.gnss, c.radio_loss, c.online, c.powered = "graze", "good", 0.0, True, True
                c.drain_mv_per_min, c.goal, c.turning_back_until = 0.0, None, 0.0
                if c.batt < 3700 or name == "calm":
                    c.batt = self.rng.randint(3900, 4150)
                    c.power_level = 0
            if name == "fence_test" and cs:
                cs[0].behaviour = "wander"
            elif name == "breakout":
                target = cs[0]._point_outside(40) if cs else None
                for c in cs[:3]:
                    c.behaviour = "goto" if target else "bolt"
                    c.goal = target
                    c.respect = 0.0
            elif name == "cast_sheep" and cs:
                cs[0].behaviour = "rest"
            elif name == "winter_battery":
                for c in cs:
                    c.batt = self.rng.randint(3600, 3700)
                    c.drain_mv_per_min = 40.0
            elif name == "bad_gps":
                for c in cs:
                    c.gnss = "degraded"
                if len(cs) > 1:
                    cs[1].gnss = "none"
            elif name == "dead_zone":
                if cs:
                    cs[0].online = False
                if len(cs) > 1:
                    cs[1].radio_loss = 0.6
            elif name == "base_outage":
                self.global_loss = 1.0
                self._timers.append((time.time() + 180, lambda: self.set_global(loss=0.0)))
            self._note(f"scenario: {SCENARIOS[name][0]}")

    def view(self) -> dict:
        with self.lock:
            return {
                "speed": self.speed, "paused": self.paused, "global_loss": self.global_loss,
                "collars": [c.lab_view() for c in self.collars.values()],
                "scenarios": [{"id": k, "title": t, "desc": d} for k, (t, d) in SCENARIOS.items()],
                "behaviours": BEHAVIOURS, "gnss_modes": GNSS_MODES, "log": self.log,
                "timers": [round(t - time.time()) for t, _ in self._timers],
            }

    # ------------------------------------------------------------------ thread
    def status(self) -> dict:
        return {"mode": "simulator", "connected": True, "collars": len(self.collars), "speed": self.speed,
                "paused": self.paused}

    def stop(self) -> None:
        self._stop.set()

    def tick(self) -> None:
        with self.lock:
            now = time.time()
            for t, fn in list(self._timers):
                if now >= t:
                    self._timers.remove((t, fn))
                    fn()
            if self.paused:
                return
            cs = [c for c in self.collars.values() if c.powered]
            centre = (sum(c.lat for c in cs) / len(cs), sum(c.lon for c in cs) / len(cs)) if cs else None
            for c in list(self.collars.values()):
                try:
                    c.step(self.service, 1.0 * self.speed, self.global_loss, centre)
                except Exception:
                    log.exception("sim collar %d", c.id)

    def run(self) -> None:
        with self.lock:
            for c in self.collars.values():  # HELLO at boot, like the firmware
                c.uplink(self.service, P.MsgType.UP_HELLO, P.Hello(0x0100, 0, 0, 0).encode())
        while not self._stop.is_set():
            self.tick()
            self._stop.wait(1.0)
