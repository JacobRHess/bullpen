"""How busy this PC and the other computers were, for the graphs. Kept in memory only, for a day.

Unlike the rest of the office this goes on while no page is open, or the graphs would start empty each time. That costs
one nvidia-smi every few seconds here, and one short line over the connection that is there already.
A figure that could not be read is None and stays a gap. It is never filled in.
"""

import json
import logging
import subprocess
import threading
import time
from collections import deque

import psutil

from .collect import Collector
from .far.computers import Computer

EVERY_SECONDS = 5
# Range on the page to seconds in one point of its line.
RANGES = {900: 5, 3600: 15, 6 * 3600: 60, 24 * 3600: 240}
LONGEST = max(RANGES)
FIELDS = ("cpu", "gpu", "ram", "vram")
log = logging.getLogger("bullpen")


class History:
    def __init__(self, name: str):
        self.name = name
        self.rows: deque[tuple] = deque()
        self.totals: dict[str, int] = {}
        self.guard = threading.Lock()

    def add(self, at: float, figures: dict, totals: dict) -> None:
        with self.guard:
            # When the clock is set back, what came after that time would stay in front and never go away.
            while self.rows and self.rows[-1][0] > at:
                self.rows.pop()
            self.rows.append((at, *(figures.get(f) for f in FIELDS)))
            self.totals |= totals
            while self.rows[0][0] < at - LONGEST:
                self.rows.popleft()

    def view(self, seconds: int, now: float) -> dict:
        with self.guard:
            rows, totals = [r for r in self.rows if r[0] >= now - seconds], dict(self.totals)
            last = self.rows[-1] if self.rows else None
        columns = [[v for v in column if v is not None] for column in zip(*(r[1:] for r in rows), strict=True)]
        columns = columns or [[] for _ in FIELDS]
        return {
            "name": self.name,
            "totals": totals,
            "last": last and last[0],
            # The latest reading itself: the last point of a line is an average.
            "now": last[1:] if last and now - last[0] < 4 * EVERY_SECONDS else None,
            # Not rounded here, or rounding twice could show an average above the peak.
            "average": [sum(c) / len(c) if c else None for c in columns],
            "peak": [max(c, default=None) for c in columns],
            "points": points(rows, RANGES[seconds]),
        }


def average(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def points(rows: list[tuple], width: int) -> list[list]:
    """One average for each stretch of time. A stretch without readings is left out."""
    groups: dict[int, list[tuple]] = {}
    for at, *figures in rows:
        groups.setdefault(int(at // width) * width, []).append(figures)
    return [
        [at, *(average([v for v in column if v is not None]) for column in zip(*group, strict=True))]
        for at, group in sorted(groups.items())
    ]


class Load:
    def __init__(self, collector: Collector):
        self.collector = collector
        self.here = History("This PC")
        self.far: list[tuple[Computer, History]] = []
        self.seen: dict[str, float] = {}

    def start(self) -> None:
        self.far = [(c, History(c.name)) for c in self.collector.computers]
        for computer, _ in self.far:
            computer.measure()
        threading.Thread(target=self._run, name="bullpen-load", daemon=True).start()

    def _run(self) -> None:
        psutil.cpu_percent()  # the first answer has nothing to compare with and is always 0
        while True:
            time.sleep(EVERY_SECONDS)
            try:
                self.look(time.time())
            except Exception:  # one odd reading must not end the graphs until the next start
                log.exception("Measuring the load failed")

    def look(self, now: float) -> None:
        memory = psutil.virtual_memory()
        figures = {"cpu": psutil.cpu_percent(), "ram": 100 * (memory.total - memory.available) / memory.total}
        totals = {"ram": memory.total}
        try:
            card = self.collector.gpu_reading()
        except (OSError, ValueError, subprocess.SubprocessError):  # logged where it happens
            card = None
        if card:
            figures |= {"gpu": card["util"], "vram": 100 * card["used"] / card["total"]}
            totals["vram"] = card["total"] * 2**20
        self.here.add(now, figures, totals)
        for computer, history in self.far:
            at, chip, system = computer.measured
            if at == self.seen.get(computer.slug, 0):
                continue
            self.seen[computer.slug] = at
            if time.monotonic() - at > 2 * EVERY_SECONDS:  # from before this PC slept
                continue
            figures, totals = {}, {}
            if chip:
                figures, totals = (
                    {"gpu": chip["busy"], "vram": 100 * chip["used"] / chip["total"]},
                    {"vram": chip["total"]},
                )
            if system:
                figures |= {"cpu": system["cpu"], "ram": 100 * system["used"] / system["total"]}
                totals["ram"] = system["total"]
            history.add(now, figures, totals)

    def view(self, seconds: str) -> bytes | None:
        if seconds not in map(str, RANGES):
            return None
        span, now = int(seconds), time.time()
        computers = [h.view(span, now) for h in (self.here, *(h for _, h in self.far))]
        return json.dumps({"at": now, "seconds": span, "every": RANGES[span], "computers": computers}).encode()
