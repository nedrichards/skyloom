"""Keep recently visited feed widgets while the desktop has memory to spare."""

import asyncio
import re
from pathlib import Path
from time import monotonic

from gi.repository import Gio

DEFAULT_FEED_VIEWS = 2
GIB_IN_KIB = 1024 * 1024
SAMPLE_INTERVAL = 30
PRESSURE_COOLDOWN = 120


def feed_view_capacity(path=Path("/proc/meminfo")):
    try:
        memory = dict(
            re.findall(
                r"^(MemTotal|MemAvailable):[ \t]+(\d+)[ \t]+kB$",
                path.read_text(encoding="ascii"),
                re.MULTILINE,
            )
        )
        total = int(memory["MemTotal"])
        available = int(memory["MemAvailable"])
    except OSError, KeyError, ValueError:
        return DEFAULT_FEED_VIEWS

    if available < GIB_IN_KIB // 2:
        return 1
    if total >= 24 * GIB_IN_KIB and available >= 4 * GIB_IN_KIB:
        return 4
    if total >= 12 * GIB_IN_KIB and available >= 2 * GIB_IN_KIB:
        return 3
    return DEFAULT_FEED_VIEWS


class FeedMemory:
    def __init__(self, window):
        self.window = window
        self.limit = DEFAULT_FEED_VIEWS
        self.sample_after = self.pressure_until = 0
        self.request = None
        self.closed = False
        self.monitor = Gio.MemoryMonitor.dup_default()
        self.warning_signal = self.monitor.connect("low-memory-warning", self.warning)
        self.sample()

    def sample(self):
        now = monotonic()
        if self.closed or self.request is not None or now < self.sample_after:
            return
        self.sample_after = now + SAMPLE_INTERVAL
        warning_deadline = self.pressure_until

        def ready(limit):
            self.request = None
            if self.closed or warning_deadline != self.pressure_until:
                return
            now = monotonic()
            if limit < self.limit:
                self.pressure_until = now + PRESSURE_COOLDOWN
            if limit <= self.limit or now >= self.pressure_until:
                self.set_limit(limit)

        def failed(_message):
            self.request = None

        self.request = self.window.worker.submit(
            asyncio.to_thread(feed_view_capacity), ready, failed
        )

    def warning(self, _monitor, level):
        self.pressure_until = monotonic() + PRESSURE_COOLDOWN
        target = 1 if level >= Gio.MemoryMonitorWarningLevel.MEDIUM else DEFAULT_FEED_VIEWS
        self.set_limit(min(self.limit, target))

    def set_limit(self, limit):
        self.limit = limit
        self.window.trim_feed_views(limit)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.monitor.disconnect(self.warning_signal)
        if self.request is not None:
            self.request.cancel()
            self.request = None
