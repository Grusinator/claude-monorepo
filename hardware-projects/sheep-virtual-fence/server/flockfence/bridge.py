"""Serial bridge to the base station (firmware/base-station). Runs in a background thread."""
from __future__ import annotations

import logging
import threading
import time

from .service import FlockService

log = logging.getLogger("flockfence.bridge")


def parse_rx_line(line: str) -> tuple[float, float, bytes] | None:
    """'RX,<rssi>,<snr>,<hex>' -> (rssi, snr, frame)"""
    if not line.startswith("RX,"):
        return None
    try:
        _, rssi, snr, hexdata = line.split(",", 3)
        return float(rssi), float(snr), bytes.fromhex(hexdata)
    except ValueError:
        return None


class SerialBridge(threading.Thread):
    def __init__(self, port: str, service: FlockService, baud: int = 115200):
        super().__init__(daemon=True, name="serial-bridge")
        self.port = port
        self.service = service
        self.baud = baud
        self.connected = False
        self.base_version = ""
        self.last_error = ""
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict:
        return {"mode": "serial", "port": self.port, "connected": self.connected,
                "base_version": self.base_version, "last_error": self.last_error}

    def run(self) -> None:
        import serial  # pyserial

        while not self._stop.is_set():
            try:
                with serial.Serial(self.port, self.baud, timeout=0.2) as ser:
                    self.connected = True
                    self.last_error = ""
                    ser.write(b"PING\n")
                    log.info("connected to base station on %s", self.port)
                    self._loop(ser)
            except Exception as e:  # unplugged, permission, etc.
                self.connected = False
                self.last_error = str(e)
                log.error("serial %s: %s (retrying in 5 s)", self.port, e)
                self._stop.wait(5)

    def _readline(self, ser) -> str:
        raw = ser.readline()
        return raw.decode("ascii", errors="replace").strip() if raw else ""

    def _loop(self, ser) -> None:
        backlog: list[str] = []
        while not self._stop.is_set():
            line = backlog.pop(0) if backlog else self._readline(ser)
            if not line:
                continue
            if line.startswith(("PONG,", "BOOT,")):
                self.base_version = line.split(",", 2)[-1]
                continue
            if line.startswith("#"):
                log.debug("base: %s", line)
                continue
            rx = parse_rx_line(line)
            if not rx:
                continue
            rssi, snr, frame = rx
            for dl in self.service.handle_uplink(frame, rssi, snr):
                ser.write(b"TX," + dl.hex().encode() + b"\n")
                # wait for TXOK/TXERR; keep any RX lines that arrive meanwhile
                deadline = time.time() + 3
                while time.time() < deadline:
                    resp = self._readline(ser)
                    if resp.startswith(("TXOK", "TXERR")):
                        if resp.startswith("TXERR"):
                            log.warning("base TX failed: %s", resp)
                        break
                    if resp:
                        backlog.append(resp)


class NullBridge:
    """Used when no serial port is configured (UI-only / demo without simulator)."""

    def status(self) -> dict:
        return {"mode": "none", "connected": False}

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass
