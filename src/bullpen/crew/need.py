"""Where helpers are needed most, judged by code from what the agents do. No model is asked."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from bullpen.brain import read_brain
from bullpen.redact import clean, redact

log = logging.getLogger("bullpen")

RECENT_STEPS = 20
MOST_AGENTS = 8
MOST_TOLD = 4
MAX_FAILURE = 400


@dataclass(frozen=True)
class Need:
    """failures are what the agents of one project just saw fail, newest first, for a helper to look into."""

    working: int = 0
    failed: int = 0
    failures: tuple[str, ...] = ()

    @property
    def weight(self) -> float:
        """Between 1 and 4, so that one loud project does not take every helper."""
        return 1 + min(self.working, 3) / 3 + min(self.failed, 4) / 2


NOTHING = Need()


def shown(step: dict) -> str:
    # Hidden first and cut after, so that no half of a secret slips through.
    title, result = (redact(clean(text or "")) for text in (step["title"], step["result"]))
    return f"{title[:MAX_FAILURE]}\n{result[-MAX_FAILURE:]}".strip()


def needs(
    topics: list[dict], workers: dict[str, tuple[dict, Path | None]], home: Path, read: Callable = read_brain
) -> dict[str, Need]:
    found = {}
    for topic in topics:
        if not topic["project"]:
            continue
        known = [workers[id] for id in topic["workers"] if id in workers]
        busy = [(w, path) for w, path in known if w["state"] in ("working", "waiting") and not w.get("stale")]
        failures = []
        for w, path in busy[:MOST_AGENTS]:
            try:
                steps = read(home, w, path)["steps"] or []
            except Exception:  # one unreadable agent only makes its project look calmer than it is
                log.exception("An agent's steps could not be read to see where helpers are needed")
                continue
            did = [s for s in steps if s["kind"] == "did"][-RECENT_STEPS:]
            failures += [s for s in did if s["failed"]]
        failures.sort(key=lambda s: s["at"] or "", reverse=True)
        told = tuple(map(shown, failures[:MOST_TOLD]))
        found[topic["name"]] = Need(len(busy), len(failures), told)
    return found
