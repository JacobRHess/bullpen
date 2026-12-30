"""What helpers reported before, so that new ones bring something else and nobody does the same job twice.

reports = Known(home).read(folder, project)   the reports about one project from the last weeks, also those that the
                                              user dismissed, as {id: (report, whether it was dismissed)}
pasts(reports)     their findings as Past, the newest first, each with what became of it
told(pasts)        a short list of them for a prompt
alike(a, b)        whether two findings, or Pasts, say the same in other words
It is all worked out from the files. The titles were written by a model, so they are material for the next one.
"""

import logging
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from bullpen.manager import digest
from bullpen.memorizer import FOLDER

from .shelf import AWAY, SHELF, read, stamp

log = logging.getLogger("bullpen")

DAYS = 30
MOST_READ = 200
MOST_TOLD, ROOM, TITLE = 40, 4000, 120
OPEN, DONE, CHECKED, GIVEN, DISMISSED = "open", "done", "checked", "given", "dismissed"
WORDS = {
    DISMISSED: "dismissed by the user",
    CHECKED: "a colleague checked it and nothing had to change",
    GIVEN: "given to its agent",
    DONE: "a change for it is ready",
    OPEN: "waiting for the user",
}
# Tried on 94 real findings about one project and some of an invented one: every pair above these says the same, and
# below them stand mostly others.
SAME_FILE, OTHER_FILE, SAME_LINE, NEAR, LEAST = 0.44, 0.5, 0.45, 3, 0.3
# A function, a file or an option, in a title such as "add_item has no test".
A_NAME = re.compile(r"\w+(?=\()|\w+(?:[_.]\w+)+|[a-z]+[A-Z]\w*")
STOP = frozenset(
    "the and but then for from with without are was were been its this that these those not nor can could would will "
    "may might should has have had does did when while where which who what how there here than into only also still "
    "any all each every one two more most out off over after before again just because even though like likely find "
    "fix add use used uses".split()
)
ENDINGS = ("ing", "ed", "es", "s", "ly", "e")


@dataclass(frozen=True)
class Past:
    """lead is the agent that it was for. work is a change that is ready and was not given yet."""

    source: tuple[str, int]
    title: str
    file: str
    line: int
    detail: str
    state: str = OPEN
    lead: str | None = None
    lead_name: str | None = None
    work: dict | None = None


class Known:
    def __init__(self, home: Path):
        self.folder = home / FOLDER / SHELF
        self.cache: dict[Path, tuple[tuple | None, dict]] = {}

    def read(self, folder: Path, project: str) -> dict[str, tuple[dict, bool]]:
        since = f"{datetime.now() - timedelta(days=DAYS):%Y-%m-%d}"
        files = [(p, away) for at, away in ((self.folder, False), (self.folder / AWAY, True)) for p in _names(at)]
        # Their names begin with the date.
        files = sorted((f for f in files if f[0].name >= since), key=lambda f: f[0].name, reverse=True)[:MOST_READ]
        self.cache = {p: self.cache[p] for p, _ in files if p in self.cache}
        found = {}
        for path, away in files:
            r = self._one(path)
            if r and (r.get("folder") == str(folder) or r["project"].lower() == project.lower()):
                found[r["id"]] = r, away
        return found

    def _one(self, path: Path) -> dict | None:
        try:
            seen = stamp(path)
            if path not in self.cache or self.cache[path][0] != seen:
                self.cache[path] = seen, read(path)
            return self.cache[path][1]
        except (OSError, ValueError, RecursionError) as e:
            # The list of the reports tells the user about it.
            log.warning("A new helper is not told of the report %s: %s", path.name, e)
            return None


def _names(folder: Path) -> list[Path]:
    try:
        return [folder / name for name in os.listdir(folder) if name.endswith(".json")]
    except FileNotFoundError:
        return []
    except OSError as e:
        log.warning("New helpers are not told of the reports in %s: %s", folder, e)
        return []


def pasts(reports: dict[str, tuple[dict, bool]]) -> list[Past]:
    rows = sorted(reports.values(), key=lambda row: row[0]["started"], reverse=True)
    states: dict[tuple[str, int], set[str]] = {}
    works: dict[tuple[str, int], dict] = {}
    for r, away in rows:
        if r["state"] == "done" and not r["findings"]:
            for source in _sources(r.get("sources")):
                states.setdefault(source, set()).add(CHECKED)
        for f in r["findings"]:
            for source in _sources([f.get("source"), *(f.get("also") or [])]) if f.get("work") else ():
                states.setdefault(source, set()).add(_state(f, away))
                works.setdefault(source, f["work"])
    found = []
    for r, away in rows:
        for n, f in enumerate(r["findings"]):
            if f.get("work") and f.get("source") and f["source"][0] in reports:
                continue
            state = states.get((r["id"], n), set()) | {_state(f, away)}
            state = next(s for s in (GIVEN, DISMISSED, DONE, CHECKED, OPEN) if s in state)
            work = f.get("work") or works.get((r["id"], n))
            lead = f.get("helped") or r.get("helped")
            lead_name = r.get("helped_name") if lead == r.get("helped") else None
            work = work if state == DONE else None
            words = f["title"], f["file"], f["line"], f["detail"]
            found.append(Past((r["id"], n), *words, state, lead, lead_name, work))
    return found


def _state(f: dict, away: bool) -> str:
    return GIVEN if f.get("given") else DISMISSED if away or f.get("aside") else DONE if f.get("work") else OPEN


def _sources(raw) -> list[tuple[str, int]]:
    return [(s[0], s[1]) for s in raw or [] if isinstance(s, list) and len(s) == 2]


def told(found: Iterable[Past]) -> dict[str, list[str]] | None:
    """Those that the user did not want come first, then the newest. Of those that say the same only one is told."""
    chosen: list[Past] = []
    room = ROOM
    for past in sorted(found, key=lambda p: p.state != DISMISSED):
        if any(alike(past, p) for p in chosen):
            continue
        room -= len(_line(past)) + 4
        if room < 0 or len(chosen) == MOST_TOLD:
            break
        chosen.append(past)
    lists = {words: [_line(p) for p in chosen if p.state == state] for state, words in WORDS.items()}
    return {words: lines for words, lines in lists.items() if lines} or None


def _line(past: Past) -> str:
    return f"{digest.line(past.title, TITLE)} ({digest.line(past.file, TITLE)}:{past.line})"


def alike(a: Past, b: Past) -> bool:
    names = [set(A_NAME.findall(p.title)) for p in (a, b)]
    if all(names) and names[0].isdisjoint(names[1]):
        return False
    title = _shared(_words(a.title), _words(b.title))
    whole = _shared(_words(f"{a.title} {a.detail}"), _words(f"{b.title} {b.detail}"))
    if whole < LEAST:
        return False
    if a.file != b.file:
        return (title + whole) / 2 >= OTHER_FILE
    return (title + whole) / 2 >= SAME_FILE or (abs(a.line - b.line) <= NEAR and whole >= SAME_LINE)


@lru_cache(4096)
def _words(text: str) -> frozenset[str]:
    split = re.sub(r"(?<=[a-z])(?=[A-Z])|_", " ", text).lower()
    return frozenset(_stem(w) for w in re.findall(r"[^\W\d_]{3,}|\d{2,}", split) if w not in STOP)


def _stem(word: str) -> str:
    end = next((e for e in ENDINGS if word.endswith(e) and len(word) - len(e) >= 3), "")
    return word.removesuffix(end)


def _shared(a: frozenset[str], b: frozenset[str]) -> float:
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0
