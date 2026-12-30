"""The running agents that released helpers attach themselves to, and what a helper is told about its agent.

Targets(office) is called for a list of them, those with the fewest helpers first, then those at work, then the
most recently busy. An agent counts if it is a main one, here or on another computer, with a conversation to read.
Those of OpenCode never do.
What it said and did is text by others: a helper gets it as material, redacted, and never as an order.
"""

import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from bullpen.brain import read_brain
from bullpen.far.ids import is_far
from bullpen.manager.digest import has_transcript, line, short

from .need import MOST_TOLD, RECENT_STEPS, shown

log = logging.getLogger("bullpen")

MAX_SAID = 1500
MAX_NAME = 100
MOST_STEPS = 12


@dataclass(frozen=True)
class Target:
    """folder is None if it works on another computer or on no project. look() reads anew what it is doing."""

    id: str
    name: str
    place: str
    busy: bool
    folder: Path | None
    look: Callable[[], dict | None]


def told(worker: dict, brain: dict) -> dict | None:
    """What a helper hears of its agent, or None if there is nothing to go by."""
    steps = brain.get("steps") or []
    did = [s for s in steps if s["kind"] == "did"][-RECENT_STEPS:]
    asked = [s["text"] for s in steps if s["kind"] == "told"]
    said = [s["text"] for s in steps if s["kind"] == "said"]
    request = asked[-1] if asked else brain.get("task")
    if not (did or said or request):
        return None
    ends = {True: " (failed)", False: ""}
    return {
        "name": line(worker["name"], MAX_NAME),
        "tool": worker["detail"].get("tool") or worker["kind"],
        "computer": worker.get("place") or "this PC",
        "state": worker["state"],
        "last_request": short(request, MAX_SAID) if request else None,
        "last_said": short(said[-1], MAX_SAID) if said else None,
        "recent_steps": [line(s["title"], MAX_NAME) + ends[bool(s["failed"])] for s in did[-MOST_STEPS:]],
        "failures": [shown(s) for s in reversed(did) if s["failed"]][:MOST_TOLD],
    }


class Targets:
    """look() refreshes the office. workers() are {id: (worker, transcript)}, helps() is {helper: agent}."""

    def __init__(
        self,
        home: Path,
        look: Callable[[], object],
        workers: Callable[[], dict[str, tuple[dict, Path | None]]],
        helps: Callable[[], dict[str, str]],
        folder: Callable[[str], Path | None],
        read: Callable = read_brain,
    ):
        self.home, self.look, self.workers, self.helps = home, look, workers, helps
        self.folder, self.read = folder, read

    def __call__(self) -> list[Target]:
        self.look()
        here = self.workers()
        many = Counter(lead for helper, lead in self.helps().items() if helper in here)
        # Chats in OpenCode are often with a model on the user's own computers, and a helper would send them to a cloud.
        mains = [w for w, _ in here.values() if "parent" not in w and has_transcript(w) and "stale" not in w]
        mains = [w for w in mains if w["kind"] != "opencode"]
        mains.sort(key=lambda w: (many[w["id"]], w["state"] not in ("working", "waiting"), -(w["since"] or 0)))
        return [
            Target(
                w["id"],
                line(w["name"], MAX_NAME),
                w.get("place") or "This PC",
                w["state"] in ("working", "waiting"),
                None if is_far(w["id"]) else self.folder(w["id"]),
                lambda id=w["id"]: self._told(id),
            )
            for w in mains
        ]

    def _told(self, id: str) -> dict | None:
        if not (known := self.workers().get(id)):
            return None
        try:
            return told(known[0], self.read(self.home, *known))
        except Exception:  # one unreadable agent gets no helper, the others still do
            log.exception("What an agent is doing could not be read for its helper")
            return None
