"""Core server logic: authenticate uplinks, store data, raise alerts, choose downlinks."""
from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict
from typing import Callable

from . import protocol as P
from .alerts import Alerts
from .db import DB

log = logging.getLogger("flockfence.service")

EVENT_NAMES = {e.value: e.name for e in P.Event}
STATE_NAMES = {s.value: s.name for s in P.State}
INHIBIT_REASONS = {1: "poor GNSS fix", 2: "not armed / learning mode", 3: "pulse limit reached",
                   4: "battery low", 5: "too soon"}


class FlockService:
    def __init__(self, db: DB, master_key: bytes, alerts: Alerts | None = None,
                 low_batt_mv: int = 3550, inactivity_reports: int = 6,
                 on_update: Callable[[dict], None] | None = None,
                 clock: Callable[[], float] = time.time):
        self.db = db
        self.master_key = master_key
        self.alerts = alerts or Alerts()
        self.low_batt_mv = low_batt_mv
        self.inactivity_reports = inactivity_reports
        self.on_update = on_update or (lambda msg: None)
        self.clock = clock
        self._keys: dict[int, bytes] = {}
        self._last_ack: dict[int, float] = {}
        self.virtual_ids: set[int] = set()  # collars simulated by the Lab (test only)
        self.offline_s = 3600  # "online" = heard within this; create_app aligns it with the offline alert
        self.ack_interval_s = 3600  # time-sync ACKs; skipped otherwise to save base airtime
        self.stats = {"rx": 0, "rx_bad": 0, "tx": 0, "unknown_device": 0, "replay": 0}

    def key(self, device_id: int) -> bytes:
        if device_id not in self._keys:
            self._keys[device_id] = P.derive_device_key(self.master_key, device_id)
        return self._keys[device_id]

    # ------------------------------------------------------------------ uplink
    def handle_uplink(self, frame: bytes, rssi: float = 0.0, snr: float = 0.0) -> list[bytes]:
        """Process one received frame. Returns downlink frames to transmit (0 or 1)."""
        self.stats["rx"] += 1
        try:
            _, dev_id, counter = P.peek_header(frame)
        except P.ProtocolError as e:
            self.stats["rx_bad"] += 1
            log.debug("bad frame: %s", e)
            return []
        dev = self.db.device(dev_id)
        if not dev:
            self.stats["unknown_device"] += 1
            log.info("frame from unknown device %d (provision it first)", dev_id)
            return []
        try:
            fr = P.unseal(self.key(dev_id), P.DIR_UP, frame)
            msg = P.decode_uplink(fr)
        except P.ProtocolError as e:
            self.stats["rx_bad"] += 1
            log.warning("device %d: %s", dev_id, e)
            return []
        if counter <= dev["up_counter"]:
            self.stats["replay"] += 1
            log.warning("device %d: replayed/old counter %d <= %d", dev_id, counter, dev["up_counter"])
            return []

        now = self.clock()
        self.db.update_device(dev_id, up_counter=counter, last_seen=now, last_rssi=rssi, last_snr=snr)
        pull = None
        if isinstance(msg, P.Status):
            self._on_status(dev, msg, now)
        elif isinstance(msg, P.EventMsg):
            self._on_event(dev, msg, now)
        elif isinstance(msg, P.Hello):
            self.db.update_device(dev_id, fw_version=msg.fw_version, reported_fence_ver=msg.fence_ver,
                                  reported_cfg_ver=msg.cfg_ver)
            log.info("device %d booted fw %04x reset 0x%02x", dev_id, msg.fw_version, msg.reset_reason)
            self.on_update({"type": "hello", "device_id": dev_id, **asdict(msg)})
        elif isinstance(msg, P.Pull):
            pull = msg
            self.db.update_device(dev_id, reported_fence_ver=msg.fence_ver, reported_cfg_ver=msg.cfg_ver)

        self.on_update({"type": "device", "device": self.public_device(self.db.device(dev_id))})
        force_ack = isinstance(msg, P.Hello)
        dl = self._choose_downlink(self.db.device(dev_id), pull, force_ack)
        return [dl] if dl else []

    def _on_status(self, dev: dict, s: P.Status, now: float) -> None:
        d = asdict(s)
        d["state_name"] = STATE_NAMES.get(s.state, str(s.state))
        d["flag_names"] = s.flag_names
        d["ts"] = now
        zero = dev["zero_activity"] + 1 if s.activity == 0 and (s.flags & 0x80) else 0
        self.db.update_device(dev["id"], status_json=json.dumps(d),
                              reported_fence_ver=s.fence_ver, reported_cfg_ver=s.cfg_ver, zero_activity=zero)
        if s.lat or s.lon:
            self.db.add_position(dev["id"], now, s.lat, s.lon, s.hacc_m, s.dist_m, s.state, s.batt_mv)

        name = f"{dev['name']} (#{dev['id']})"
        if s.batt_mv and s.batt_mv < self.low_batt_mv:
            self._alert(dev["id"], "battery", f"Low battery: {name}",
                             f"{s.batt_mv} mV. Check the panel is clean, or swap the battery.", "high", "battery")
        if s.state == P.State.ESCAPED:
            self._alert(dev["id"], "escaped", f"Outside the fence: {name}",
                             f"Last position {s.lat:.6f},{s.lon:.6f}", "urgent", "warning,sheep")
        if zero >= self.inactivity_reports:
            self._alert(dev["id"], "inactive", f"No movement: {name}",
                             f"No motion for {zero} reports. Sheep may be stuck on its back or ill. "
                             f"Check at {s.lat:.6f},{s.lon:.6f}", "urgent", "rotating_light")

    def _on_event(self, dev: dict, e: P.EventMsg, now: float) -> None:
        eid = self.db.add_event(dev["id"], now, e.code, e.arg, e.lat, e.lon, e.dist_m, e.batt_mv)
        ename = EVENT_NAMES.get(e.code, str(e.code))
        name = f"{dev['name']} (#{dev['id']})"
        self.on_update({"type": "event", "event": {**asdict(e), "id": eid, "device_id": dev["id"],
                                                    "name": ename, "ts": now}})
        if e.code == P.Event.ESCAPED:
            why = {0: "more than 5 m outside", 1: "kept going after the maximum pulses",
                   2: "outside for over a minute"}.get(e.arg, "")
            self._alert(dev["id"], "escaped", f"Escaped: {name}",
                             f"{why}. Position {e.lat:.6f},{e.lon:.6f}", "urgent", "warning,sheep")
        elif e.code == P.Event.RETURNED:
            self.alerts.reset((dev["id"], "escaped"))
            self._alert(dev["id"], "returned", f"Back inside: {name}", "Sheep returned inside the fence.",
                             "low", "white_check_mark")
        elif e.code == P.Event.LOW_BATTERY and e.arg >= 2:
            self._alert(dev["id"], "battery", f"Battery critical: {name}",
                             f"{e.batt_mv} mV. The stimulus is disabled (sound only).", "high", "battery")
        elif e.code == P.Event.GNSS_LOST:
            self._alert(dev["id"], "gnss", f"No GPS fix: {name}",
                             "Fence inactive until GPS returns (sheep in a shed? antenna covered?)", "default")
        elif e.code == P.Event.PULSE:
            log.info("device %d pulse #%d at %.1f m", dev["id"], e.arg, e.dist_m or 0)

    # ------------------------------------------------------------------ downlink selection
    def _alert(self, dev_id: int, key: str, title: str, message: str, priority: str = "default",
               tags: str = "sheep") -> None:
        """Alerts for Lab (virtual) collars are marked TEST and never leave the server."""
        if dev_id in self.virtual_ids:
            self.alerts.send((dev_id, key), "🧪 TEST: " + title, message, "low", tags, external=False)
        else:
            self.alerts.send((dev_id, key), title, message, priority, tags)

    def _target_fence(self, dev: dict) -> tuple[int, list[tuple[float, float]]]:
        f = self.db.fence(dev["fence_id"])
        return (f["version"], f["vertices"]) if f else (0, [])

    def pending_summary(self, dev: dict) -> dict:
        fver, _ = self._target_fence(dev)
        return {
            "commands": len(self.db.pending_commands(dev["id"])),
            "config": dev["reported_cfg_ver"] is not None and dev["reported_cfg_ver"] != dev["cfg_ver"],
            "fence": dev["reported_fence_ver"] is not None and dev["reported_fence_ver"] != fver,
        }

    def _choose_downlink(self, dev: dict, pull: P.Pull | None, force_ack: bool = False) -> bytes | None:
        cmds = self.db.pending_commands(dev["id"])
        fver, verts = self._target_fence(dev)
        cfg_pending = dev["reported_cfg_ver"] is not None and dev["reported_cfg_ver"] != dev["cfg_ver"]
        fence_pending = dev["reported_fence_ver"] is not None and dev["reported_fence_ver"] != fver
        now = int(self.clock())

        if cmds:
            c = cmds[0]
            more = len(cmds) > 1 or cfg_pending or fence_pending
            self.db.mark_command_sent(c["id"])
            return self._seal(dev, P.MsgType.DN_COMMAND,
                              P.encode_command(c["cmd"], c["arg"], P.DL_FLAG_MORE if more else 0))
        if cfg_pending:
            cfg = self.db.get_config(dev["id"])
            # Optimistic: assume delivered. EVENT uplinks carry no versions, so without this every
            # event would resend the config; the next STATUS/PULL corrects it if the frame was lost.
            self.db.update_device(dev["id"], reported_cfg_ver=cfg.cfg_ver)
            return self._seal(dev, P.MsgType.DN_CONFIG, cfg.encode(P.DL_FLAG_MORE if fence_pending else 0))
        if fence_pending:
            count = P.fence_chunk_count(len(verts))
            idx = 0
            if pull and pull.rx_fence_ver == fver and pull.next_chunk != 0xFF and pull.next_chunk < count:
                idx = pull.next_chunk
            more = idx < count - 1
            if not more:  # last chunk sent: optimistic, as for CONFIG above
                self.db.update_device(dev["id"], reported_fence_ver=fver)
            return self._seal(dev, P.MsgType.DN_FENCE_CHUNK,
                              P.encode_fence_chunk(fver, verts, idx, P.DL_FLAG_MORE if more else 0))
        if force_ack or now - self._last_ack.get(dev["id"], 0) > self.ack_interval_s:
            self._last_ack[dev["id"]] = now
            return self._seal(dev, P.MsgType.DN_ACK, P.encode_ack(now))
        return None

    def _seal(self, dev: dict, type_: int, payload: bytes) -> bytes:
        with self.db.lock:
            ctr = self.db.device(dev["id"])["down_counter"] + 1
            self.db.update_device(dev["id"], down_counter=ctr)
        self.stats["tx"] += 1
        return P.seal(self.key(dev["id"]), type_, dev["id"], ctr, P.DIR_DOWN, payload)

    # ------------------------------------------------------------------ views
    def public_device(self, dev: dict | None) -> dict | None:
        if dev is None:
            return None
        out = {k: dev[k] for k in ("id", "name", "fence_id", "cfg_ver", "reported_fence_ver",
                                    "reported_cfg_ver", "fw_version", "last_seen", "last_rssi", "last_snr")}
        out["status"] = dev["status"]
        out["config"] = dev["config"]
        out["pending"] = self.pending_summary(dev)
        out["virtual"] = dev["id"] in self.virtual_ids
        out["online"] = bool(dev["last_seen"] and self.clock() - dev["last_seen"] < self.offline_s)
        return out

    def check_offline(self, offline_minutes: int) -> None:
        """Call periodically: alert on collars that stopped reporting."""
        now = self.clock()
        for dev in self.db.devices():
            if dev["last_seen"] and now - dev["last_seen"] > offline_minutes * 60:
                self._alert(dev["id"], "offline", f"No contact: {dev['name']} (#{dev['id']})",
                                 f"Last heard {int((now - dev['last_seen']) / 60)} min ago.", "high", "satellite")
