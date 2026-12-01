"""FlockFence radio protocol v1.

Spec: docs/14-radio-protocol.md. Mirror of firmware/collar/src/proto.cpp: change both together.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import struct
from dataclasses import dataclass, field
from enum import IntEnum

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

VERSION = 0xF1
HEADER_LEN = 8
TAG_LEN = 16
MAX_FRAME = 255
MAX_PAYLOAD = MAX_FRAME - HEADER_LEN - TAG_LEN
DIR_UP = 0
DIR_DOWN = 1
DL_FLAG_MORE = 0x01
CFG_FLAG_STIM = 0x01
CFG_FLAG_LEARNING = 0x02
FENCE_VERTS_PER_CHUNK = 12
MAX_FENCE_VERTICES = 64
DIST_UNKNOWN = -32768


class MsgType(IntEnum):
    UP_STATUS = 0x01
    UP_EVENT = 0x02
    UP_HELLO = 0x03
    UP_PULL = 0x05
    DN_ACK = 0x81
    DN_CONFIG = 0x82
    DN_FENCE_CHUNK = 0x83
    DN_COMMAND = 0x84


class Event(IntEnum):
    WARNING_START = 1
    TURNED_BACK = 2
    PULSE = 3
    ESCAPED = 4
    RETURNED = 5
    LOW_BATTERY = 6
    GNSS_LOST = 7
    STIM_INHIBITED = 9
    FENCE_APPLIED = 10
    CONFIG_APPLIED = 11


class Command(IntEnum):
    LOCATE = 1
    DISARM = 2
    REARM = 3
    REBOOT = 4
    CLEAR_ESCAPE = 6
    TEST_TONE = 7


class State(IntEnum):
    NO_FENCE = 0
    SAFE = 1
    NEAR = 2
    WARNING = 3
    ESCAPED = 4
    NO_FIX = 5
    HIBERNATE = 6


STATUS_FLAGS = {
    0x01: "fix", 0x02: "armed", 0x04: "learning", 0x08: "economy",
    0x10: "critical", 0x20: "moving", 0x40: "disarmed", 0x80: "accel_ok",
}


class ProtocolError(Exception):
    pass


# --------------------------------------------------------------------------- keys / crypto

def derive_device_key(master_key: bytes, device_id: int) -> bytes:
    if len(master_key) != 32:
        raise ValueError("master key must be 32 bytes")
    return hmac.new(master_key, b"flockfence-device-key" + struct.pack("<H", device_id),
                    hashlib.sha256).digest()


def _nonce(device_id: int, direction: int, counter: int) -> bytes:
    return struct.pack("<HBBI", device_id, direction, 0, counter) + b"\x00" * 4


@dataclass
class Frame:
    type: int
    device_id: int
    counter: int
    payload: bytes


def seal(key: bytes, type_: int, device_id: int, counter: int, direction: int, payload: bytes) -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ProtocolError("payload too long")
    header = struct.pack("<BBHI", VERSION, type_, device_id, counter)
    ct = ChaCha20Poly1305(key).encrypt(_nonce(device_id, direction, counter), payload, header)
    return header + ct  # ct already ends with the 16-byte tag


def peek_header(frame: bytes) -> tuple[int, int, int]:
    """(type, device_id, counter) without authenticating. Use only to pick the key."""
    if len(frame) < HEADER_LEN + TAG_LEN or len(frame) > MAX_FRAME:
        raise ProtocolError("bad frame length")
    ver, type_, dev, ctr = struct.unpack_from("<BBHI", frame)
    if ver != VERSION:
        raise ProtocolError(f"bad version 0x{ver:02x}")
    return type_, dev, ctr


def unseal(key: bytes, direction: int, frame: bytes) -> Frame:
    type_, dev, ctr = peek_header(frame)
    try:
        pt = ChaCha20Poly1305(key).decrypt(_nonce(dev, direction, ctr), frame[HEADER_LEN:],
                                           frame[:HEADER_LEN])
    except InvalidTag as e:
        raise ProtocolError("authentication failed") from e
    return Frame(type_, dev, ctr, pt)


# --------------------------------------------------------------------------- uplink payloads

_STATUS = struct.Struct("<iiHhHbBBBHHHHHH")  # 30 bytes
_EVENT = struct.Struct("<BBiihH")            # 14 bytes
_HELLO = struct.Struct("<HBHH")              # 7 bytes
_PULL = struct.Struct("<HHHB")               # 7 bytes


@dataclass
class Status:
    lat: float
    lon: float
    hacc_m: float
    dist_m: float | None
    batt_mv: int
    temp_c: int
    sats: int
    state: int
    flags: int
    fence_ver: int
    cfg_ver: int
    warn_today: int
    pulse_today: int
    activity: int
    uptime_h: int

    @property
    def flag_names(self) -> list[str]:
        return [n for b, n in STATUS_FLAGS.items() if self.flags & b]

    def encode(self) -> bytes:
        dist = DIST_UNKNOWN if self.dist_m is None else max(-32767, min(32767, round(self.dist_m * 10)))
        return _STATUS.pack(round(self.lat * 1e7), round(self.lon * 1e7),
                            min(65535, round(self.hacc_m * 10)), dist, self.batt_mv, self.temp_c,
                            self.sats, self.state, self.flags, self.fence_ver, self.cfg_ver,
                            self.warn_today, self.pulse_today, self.activity, self.uptime_h)

    @classmethod
    def decode(cls, b: bytes) -> "Status":
        if len(b) != _STATUS.size:
            raise ProtocolError("STATUS length")
        (lat, lon, hacc, dist, batt, temp, sats, state, flags, fv, cv, wt, pt, act, up) = _STATUS.unpack(b)
        return cls(lat / 1e7, lon / 1e7, hacc / 10, None if dist == DIST_UNKNOWN else dist / 10,
                   batt, temp, sats, state, flags, fv, cv, wt, pt, act, up)


@dataclass
class EventMsg:
    code: int
    arg: int
    lat: float
    lon: float
    dist_m: float | None
    batt_mv: int

    def encode(self) -> bytes:
        dist = DIST_UNKNOWN if self.dist_m is None else max(-32767, min(32767, round(self.dist_m * 10)))
        return _EVENT.pack(self.code, self.arg, round(self.lat * 1e7), round(self.lon * 1e7), dist,
                           self.batt_mv)

    @classmethod
    def decode(cls, b: bytes) -> "EventMsg":
        if len(b) != _EVENT.size:
            raise ProtocolError("EVENT length")
        code, arg, lat, lon, dist, batt = _EVENT.unpack(b)
        return cls(code, arg, lat / 1e7, lon / 1e7, None if dist == DIST_UNKNOWN else dist / 10, batt)


@dataclass
class Hello:
    fw_version: int
    reset_reason: int
    fence_ver: int
    cfg_ver: int

    def encode(self) -> bytes:
        return _HELLO.pack(self.fw_version, self.reset_reason, self.fence_ver, self.cfg_ver)

    @classmethod
    def decode(cls, b: bytes) -> "Hello":
        if len(b) != _HELLO.size:
            raise ProtocolError("HELLO length")
        return cls(*_HELLO.unpack(b))


@dataclass
class Pull:
    fence_ver: int
    cfg_ver: int
    rx_fence_ver: int
    next_chunk: int  # 0xFF = none in progress

    def encode(self) -> bytes:
        return _PULL.pack(self.fence_ver, self.cfg_ver, self.rx_fence_ver, self.next_chunk)

    @classmethod
    def decode(cls, b: bytes) -> "Pull":
        if len(b) != _PULL.size:
            raise ProtocolError("PULL length")
        return cls(*_PULL.unpack(b))


def decode_uplink(frame: Frame):
    t = frame.type
    if t == MsgType.UP_STATUS:
        return Status.decode(frame.payload)
    if t == MsgType.UP_EVENT:
        return EventMsg.decode(frame.payload)
    if t == MsgType.UP_HELLO:
        return Hello.decode(frame.payload)
    if t == MsgType.UP_PULL:
        return Pull.decode(frame.payload)
    raise ProtocolError(f"unknown uplink type 0x{t:02x}")


# --------------------------------------------------------------------------- downlink payloads

@dataclass
class CollarConfig:
    cfg_ver: int = 0
    warn_dist_m: int = 10
    near_dist_m: int = 30
    pulse_dist_m: int = 2
    stim_enabled: bool = False
    learning_mode: bool = True
    report_interval_s: int = 600
    far_interval_s: int = 30
    rest_interval_s: int = 900
    pulse_ms: int = 500
    min_audio_ms: int = 5000
    max_pulses_event: int = 3
    max_pulses_day: int = 20
    max_hacc_dm: int = 50

    _S = struct.Struct("<HBBBBHHHHHBBH")

    def clamp(self) -> "CollarConfig":
        """Same limits as firmware settings.h clamp()."""
        c = lambda v, lo, hi: max(lo, min(hi, int(v)))  # noqa: E731
        self.warn_dist_m = c(self.warn_dist_m, 3, 50)
        self.near_dist_m = c(self.near_dist_m, self.warn_dist_m + 5, 200)
        self.pulse_dist_m = c(self.pulse_dist_m, 0, self.warn_dist_m)
        self.report_interval_s = c(self.report_interval_s, 60, 3600)
        self.far_interval_s = c(self.far_interval_s, 10, 600)
        self.rest_interval_s = c(self.rest_interval_s, 60, 3600)
        self.pulse_ms = c(self.pulse_ms, 100, 1000)
        self.min_audio_ms = c(self.min_audio_ms, 3000, 30000)
        self.max_pulses_event = c(self.max_pulses_event, 0, 3)
        self.max_pulses_day = c(self.max_pulses_day, 0, 20)
        self.max_hacc_dm = c(self.max_hacc_dm, 10, 100)
        return self

    def encode(self, dl_flags: int = 0) -> bytes:
        flags = (CFG_FLAG_STIM if self.stim_enabled else 0) | (CFG_FLAG_LEARNING if self.learning_mode else 0)
        return bytes([dl_flags]) + self._S.pack(
            self.cfg_ver, self.warn_dist_m, self.near_dist_m, self.pulse_dist_m, flags,
            self.report_interval_s, self.far_interval_s, self.rest_interval_s, self.pulse_ms,
            self.min_audio_ms, self.max_pulses_event, self.max_pulses_day, self.max_hacc_dm)

    @classmethod
    def decode(cls, b: bytes) -> tuple[int, "CollarConfig"]:
        if len(b) != 1 + cls._S.size:
            raise ProtocolError("CONFIG length")
        (ver, warn, near, pdist, flags, rep, far, rest, pms, maud, mpe, mpd, hacc) = cls._S.unpack(b[1:])
        return b[0], cls(ver, warn, near, pdist, bool(flags & CFG_FLAG_STIM), bool(flags & CFG_FLAG_LEARNING),
                         rep, far, rest, pms, maud, mpe, mpd, hacc)

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__ if not k.startswith("_")}

    @classmethod
    def from_dict(cls, d: dict) -> "CollarConfig":
        fields = {k for k in cls.__dataclass_fields__ if not k.startswith("_")}
        return cls(**{k: v for k, v in d.items() if k in fields})


def encode_ack(unix_time: int, dl_flags: int = 0) -> bytes:
    return struct.pack("<BI", dl_flags, unix_time)


def encode_command(cmd: int, arg: int = 0, dl_flags: int = 0) -> bytes:
    return struct.pack("<BBH", dl_flags, cmd, arg)


def fence_chunk_count(n_vertices: int) -> int:
    return max(1, math.ceil(n_vertices / FENCE_VERTS_PER_CHUNK)) if n_vertices else 1


def encode_fence_chunk(fence_ver: int, vertices: list[tuple[float, float]], idx: int,
                       dl_flags: int = 0) -> bytes:
    """vertices: [(lat, lon), ...]. Empty list => 'clear fence' chunk."""
    if len(vertices) > MAX_FENCE_VERTICES:
        raise ProtocolError("too many vertices")
    count = fence_chunk_count(len(vertices))
    part = vertices[idx * FENCE_VERTS_PER_CHUNK:(idx + 1) * FENCE_VERTS_PER_CHUNK]
    out = struct.pack("<BHBBBB", dl_flags, fence_ver, idx, count, len(vertices), len(part))
    for lat, lon in part:
        out += struct.pack("<ii", round(lat * 1e7), round(lon * 1e7))
    return out


@dataclass
class FenceChunk:
    dl_flags: int
    fence_ver: int
    idx: int
    count: int
    total: int
    vertices: list[tuple[float, float]] = field(default_factory=list)


def decode_fence_chunk(b: bytes) -> FenceChunk:
    dl, ver, idx, count, total, n = struct.unpack_from("<BHBBBB", b)
    if len(b) != 7 + 8 * n:
        raise ProtocolError("FENCE_CHUNK length")
    verts = [tuple(v / 1e7 for v in struct.unpack_from("<ii", b, 7 + 8 * i)) for i in range(n)]
    return FenceChunk(dl, ver, idx, count, total, verts)


def lora_airtime_ms(payload_len: int, sf: int = 9, bw_hz: int = 125_000, cr: int = 1,
                    preamble: int = 8) -> float:
    t_sym = (2 ** sf) / bw_hz * 1000.0
    de = 1 if (sf >= 11 and bw_hz == 125_000) else 0
    num = 8 * payload_len - 4 * sf + 28 + 16
    n_payload = 8 + max(math.ceil(num / (4 * (sf - 2 * de))) * (cr + 4), 0)
    return (preamble + 4.25) * t_sym + n_payload * t_sym
