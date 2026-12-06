"""Alerts: ntfy push (phone app, no SIM needed on the collar) and/or a generic JSON webhook."""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("flockfence.alerts")


class Alerts:
    def __init__(self, ntfy_url: str = "", webhook_url: str = "", min_interval_s: float = 1800):
        self.ntfy_url = ntfy_url
        self.webhook_url = webhook_url
        self.min_interval_s = min_interval_s
        self._last: dict[tuple, float] = {}
        self.history: list[dict] = []  # recent alerts, shown in the UI

    def send(self, key: tuple, title: str, message: str, priority: str = "default",
             tags: str = "sheep", external: bool = True) -> bool:
        """Deduplicated per key (e.g. (device_id, 'escaped')). Returns True if sent."""
        now = time.time()
        if now - self._last.get(key, 0) < self.min_interval_s:
            return False
        self._last[key] = now
        item = {"ts": now, "title": title, "message": message, "priority": priority, "test": not external}
        self.history = ([item] + self.history)[:100]
        log.warning("ALERT %s: %s", title, message)
        if external and (self.ntfy_url or self.webhook_url):
            threading.Thread(target=self._deliver, args=(title, message, priority, tags), daemon=True).start()
        return True

    def reset(self, key: tuple) -> None:
        self._last.pop(key, None)

    def _deliver(self, title: str, message: str, priority: str, tags: str) -> None:
        import httpx

        try:
            if self.ntfy_url:
                httpx.post(self.ntfy_url, content=message.encode(), timeout=10,
                           headers={"Title": title, "Priority": priority, "Tags": tags})
            if self.webhook_url:
                httpx.post(self.webhook_url, json={"title": title, "message": message, "priority": priority},
                           timeout=10)
        except Exception as e:  # never let alerting break the radio path
            log.error("alert delivery failed: %s", e)
