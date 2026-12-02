"""SQLite storage (single file, thread-safe through one lock)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any

from .protocol import CollarConfig

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  fence_id INTEGER,
  config_json TEXT NOT NULL,
  cfg_ver INTEGER NOT NULL DEFAULT 1,
  up_counter INTEGER NOT NULL DEFAULT -1,
  down_counter INTEGER NOT NULL DEFAULT 0,
  reported_fence_ver INTEGER,
  reported_cfg_ver INTEGER,
  fw_version INTEGER,
  last_seen REAL,
  last_rssi REAL,
  last_snr REAL,
  status_json TEXT,
  zero_activity INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS fences (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  version INTEGER NOT NULL,
  vertices_json TEXT NOT NULL,
  created REAL NOT NULL,
  updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS positions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id INTEGER NOT NULL,
  ts REAL NOT NULL,
  lat REAL, lon REAL, hacc REAL, dist REAL, state INTEGER, batt_mv INTEGER
);
CREATE INDEX IF NOT EXISTS positions_dev_ts ON positions(device_id, ts);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id INTEGER NOT NULL,
  ts REAL NOT NULL,
  code INTEGER NOT NULL, arg INTEGER, lat REAL, lon REAL, dist REAL, batt_mv INTEGER,
  acknowledged INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS commands (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id INTEGER NOT NULL,
  cmd INTEGER NOT NULL, arg INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL, sent REAL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class DB:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    # ------------------------------------------------------------------ helpers
    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def _x(self, sql: str, args: tuple = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.lastrowid

    def meta_get(self, key: str, default: str | None = None) -> str | None:
        r = self._q("SELECT value FROM meta WHERE key=?", (key,))
        return r[0]["value"] if r else default

    def meta_set(self, key: str, value: str) -> None:
        self._x("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value))

    def next_fence_version(self) -> int:
        """Globally unique 16-bit fence versions (1..65535)."""
        with self.lock:
            v = int(self.meta_get("fence_version_seq", "0")) % 65535 + 1
            self.meta_set("fence_version_seq", str(v))
            return v

    # ------------------------------------------------------------------ devices
    def add_device(self, device_id: int, name: str, fence_id: int | None = None) -> None:
        if not 1 <= device_id <= 65535:
            raise ValueError("device id must be 1..65535")
        cfg = CollarConfig(cfg_ver=1).to_dict()
        self._x("INSERT INTO devices(id,name,fence_id,config_json,cfg_ver,created) VALUES(?,?,?,?,1,?)",
                (device_id, name, fence_id, json.dumps(cfg), time.time()))

    def delete_device(self, device_id: int) -> None:
        with self.lock:
            for t in ("positions", "events", "commands"):
                self.conn.execute(f"DELETE FROM {t} WHERE device_id=?", (device_id,))
            self.conn.execute("DELETE FROM devices WHERE id=?", (device_id,))
            self.conn.commit()

    def device(self, device_id: int) -> dict | None:
        r = self._q("SELECT * FROM devices WHERE id=?", (device_id,))
        return self._dev(r[0]) if r else None

    def devices(self) -> list[dict]:
        return [self._dev(r) for r in self._q("SELECT * FROM devices ORDER BY id")]

    @staticmethod
    def _dev(r: sqlite3.Row) -> dict:
        d = dict(r)
        d["config"] = json.loads(d.pop("config_json"))
        d["status"] = json.loads(d.pop("status_json")) if d.get("status_json") else None
        return d

    def update_device(self, device_id: int, **fields: Any) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        self._x(f"UPDATE devices SET {cols} WHERE id=?", (*fields.values(), device_id))

    def set_config(self, device_id: int, cfg: CollarConfig) -> CollarConfig:
        with self.lock:
            dev = self.device(device_id)
            if not dev:
                raise KeyError(device_id)
            cfg.cfg_ver = dev["cfg_ver"] % 65535 + 1
            cfg.clamp()
            self.update_device(device_id, config_json=json.dumps(cfg.to_dict()), cfg_ver=cfg.cfg_ver)
            return cfg

    def get_config(self, device_id: int) -> CollarConfig:
        dev = self.device(device_id)
        cfg = CollarConfig.from_dict(dev["config"])
        cfg.cfg_ver = dev["cfg_ver"]
        return cfg

    # ------------------------------------------------------------------ fences
    def add_fence(self, name: str, vertices: list[tuple[float, float]]) -> int:
        now = time.time()
        return self._x("INSERT INTO fences(name,version,vertices_json,created,updated) VALUES(?,?,?,?,?)",
                       (name, self.next_fence_version(), json.dumps(vertices), now, now))

    def update_fence(self, fence_id: int, name: str | None, vertices: list[tuple[float, float]] | None) -> None:
        with self.lock:
            f = self.fence(fence_id)
            if not f:
                raise KeyError(fence_id)
            if vertices is not None:
                self._x("UPDATE fences SET vertices_json=?, version=?, updated=? WHERE id=?",
                        (json.dumps(vertices), self.next_fence_version(), time.time(), fence_id))
            if name is not None:
                self._x("UPDATE fences SET name=?, updated=? WHERE id=?", (name, time.time(), fence_id))

    def delete_fence(self, fence_id: int) -> None:
        with self.lock:
            self.conn.execute("UPDATE devices SET fence_id=NULL WHERE fence_id=?", (fence_id,))
            self.conn.execute("DELETE FROM fences WHERE id=?", (fence_id,))
            self.conn.commit()

    def fence(self, fence_id: int | None) -> dict | None:
        if fence_id is None:
            return None
        r = self._q("SELECT * FROM fences WHERE id=?", (fence_id,))
        return self._fence(r[0]) if r else None

    def fences(self) -> list[dict]:
        return [self._fence(r) for r in self._q("SELECT * FROM fences ORDER BY id")]

    @staticmethod
    def _fence(r: sqlite3.Row) -> dict:
        d = dict(r)
        d["vertices"] = [tuple(v) for v in json.loads(d.pop("vertices_json"))]
        return d

    # ------------------------------------------------------------------ data
    def add_position(self, device_id: int, ts: float, lat: float, lon: float, hacc: float,
                     dist: float | None, state: int, batt_mv: int) -> None:
        self._x("INSERT INTO positions(device_id,ts,lat,lon,hacc,dist,state,batt_mv) VALUES(?,?,?,?,?,?,?,?)",
                (device_id, ts, lat, lon, hacc, dist, state, batt_mv))

    def track(self, device_id: int, since: float) -> list[dict]:
        return [dict(r) for r in self._q(
            "SELECT ts,lat,lon,hacc,dist,state,batt_mv FROM positions WHERE device_id=? AND ts>=? ORDER BY ts",
            (device_id, since))]

    def add_event(self, device_id: int, ts: float, code: int, arg: int, lat: float, lon: float,
                  dist: float | None, batt_mv: int) -> int:
        return self._x("INSERT INTO events(device_id,ts,code,arg,lat,lon,dist,batt_mv) VALUES(?,?,?,?,?,?,?,?)",
                       (device_id, ts, code, arg, lat, lon, dist, batt_mv))

    def events(self, limit: int = 200, device_id: int | None = None) -> list[dict]:
        if device_id is None:
            rows = self._q("SELECT * FROM events ORDER BY ts DESC LIMIT ?", (limit,))
        else:
            rows = self._q("SELECT * FROM events WHERE device_id=? ORDER BY ts DESC LIMIT ?", (device_id, limit))
        return [dict(r) for r in rows]

    def ack_event(self, event_id: int) -> None:
        self._x("UPDATE events SET acknowledged=1 WHERE id=?", (event_id,))

    def queue_command(self, device_id: int, cmd: int, arg: int = 0) -> int:
        return self._x("INSERT INTO commands(device_id,cmd,arg,created) VALUES(?,?,?,?)",
                       (device_id, cmd, arg, time.time()))

    def pending_commands(self, device_id: int) -> list[dict]:
        return [dict(r) for r in self._q(
            "SELECT * FROM commands WHERE device_id=? AND sent IS NULL ORDER BY id", (device_id,))]

    def mark_command_sent(self, command_id: int) -> None:
        self._x("UPDATE commands SET sent=? WHERE id=?", (time.time(), command_id))

    def prune(self, keep_days: int = 180) -> None:
        cutoff = time.time() - keep_days * 86400
        self._x("DELETE FROM positions WHERE ts<?", (cutoff,))
