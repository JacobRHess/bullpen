"""The last few lines of everybody, for the wall of small screens. Read-only, and only read while a wall is open."""

import hashlib
import json
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .thoughts import READERS, Thoughts, cut, doing, log, passage_of

MOST_LINES, MOST_WORDS = 7, 260


def last_lines(steps: Iterable[dict]) -> dict:
    """{lines}, oldest first, each {kind, text}. kind is told, said, did, failed or doing. steps come newest first."""
    lines = []
    for step in steps:
        kind = step["kind"]
        if kind in ("told", "said"):
            text = cut(passage_of(step["text"]), MOST_WORDS)
        elif kind == "did":
            kind, text = "doing" if step.get("running") else "failed" if step.get("failed") else "did", doing(step)
        else:
            continue
        if text:
            lines.append({"kind": kind, "text": text})
        if len(lines) == MOST_LINES:
            break
    return {"lines": lines[::-1]}


class Screens(Thoughts):
    digest = staticmethod(last_lines)

    @staticmethod
    def read(source: str, path: Path, session: str, live: bool) -> dict:
        return Thoughts.read(source, path, session, live, last_lines)

    def view(
        self, workers: list[dict], transcripts: dict[str, Path], crew: Callable[[str], dict | None], had: str
    ) -> dict:
        """{v, screens: {id: {lines} or {trouble}}}, or only {v} if had names the same."""
        kept = {}

        def look(w: dict) -> dict:
            try:
                return self.look(w, transcripts, crew, kept)
            except Exception as e:  # one unreadable agent must not darken the wall
                log.warning("Could not read the last lines of %s: %s", w["id"], type(e).__name__)
                return {"trouble": f"Its conversation cannot be read right now ({type(e).__name__})."}

        with ThreadPoolExecutor(READERS) as pool:
            screens = dict(zip((w["id"] for w in workers), pool.map(look, workers), strict=True))
        self.seen = kept
        v = hashlib.sha256(json.dumps(screens, sort_keys=True).encode()).hexdigest()[:16]
        return {"v": v} if v == had else {"v": v, "screens": screens}
