"""The chudlings' reports on disk, so that they are still there after Bullpen or the PC restarts.

  <home>/Bullpen Memories/Chudling reports/<date time name id>.json
  <home>/Bullpen Memories/Chudling reports/Dismissed/   those the user put away. Nothing is ever deleted
  <home>/Bullpen Memories/Chudling reports/Given to agents/   notes too long to type into an agent's terminal

put(report)   keeps a report as Crew gives it, with `helped` and `helped_name` for the lead it joined.
list()        the last 50, newest first, each with `new`: whether the user has yet to open it.
`helped` is the lead that got the first finding. One handed to another lead later names it in its own `helped`.
What is in the files was written by a model. It is data to show, and no path is ever taken from it.
"""

import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import psutil

from bullpen.manager import digest
from bullpen.manager.manager import Refused
from bullpen.memorizer import FOLDER, safe_name
from bullpen.one_desk import conversation

log = logging.getLogger("bullpen")

SHELF = "Chudling reports"
AWAY = "Dismissed"
GIVEN = "Given to agents"
SHOWN = 50
MOST_BYTES = 1_000_000
MOST_TITLE, MOST_TASK = 160, 4000
LATEST = 10**14
ID = re.compile(r"crew:[\w-]{1,64}")
STATES = ("working", "done", "failed", "recalled")
TEXTS, MAYBE = ("name", "project", "place"), ("say", "error", "task", "helped", "helped_name")
CUT_SHORT = "Bullpen was closed before it was through."
# Windows replaces no file that somebody is reading, and known.py reads them too.
DISK = threading.Lock()


def is_work(w) -> bool:
    return w is None or (
        isinstance(w, dict)
        and all(isinstance(w.get(k), str) for k in ("commit", "folder"))
        and all(type(w.get(k)) is int for k in ("count", "added", "removed"))
        and isinstance(w.get("files"), list)
        and all(isinstance(f, str) for f in w["files"])
    )


def is_source(s) -> bool:
    return s is None or (isinstance(s, list) and len(s) == 2 and isinstance(s[0], str) and type(s[1]) is int)


def valid(r) -> bool:
    def text(value) -> bool:
        return value is None or isinstance(value, str)

    def when(value) -> bool:
        return type(value) is int and 0 <= value < LATEST

    return (
        isinstance(r, dict)
        and isinstance(r.get("id"), str)
        and bool(ID.fullmatch(r["id"]))
        and r.get("state") in STATES
        and when(r.get("started"))
        and (r.get("ended") is None or when(r["ended"]))
        and type(r.get("new")) is bool
        and all(isinstance(r.get(k), str) for k in TEXTS)
        and all(text(r.get(k)) for k in MAYBE)
        and isinstance(r.get("findings"), list)
        and all(
            isinstance(f, dict)
            and all(isinstance(f.get(k), str) for k in ("title", "file", "detail"))
            and type(f.get("line")) is int
            and type(f.get("exists")) is bool
            and text(f.get("helped"))
            and all(f.get(k) is None or when(f[k]) for k in ("given", "aside"))
            and is_work(f.get("work"))
            and is_source(f.get("source"))
            and isinstance(f.get("also") or [], list)
            and all(s and is_source(s) for s in f.get("also") or [])
            for f in r["findings"]
        )
    )


def read(path: Path) -> dict:
    if path.stat().st_size > MOST_BYTES:
        raise ValueError("it is too big")
    with DISK:
        text = path.read_text(encoding="utf-8")
    r = json.loads(text)
    if not valid(r):
        raise ValueError("it is not a report")
    json.dumps(r, allow_nan=False)  # a browser refuses the whole answer over one NaN
    return r


def stamp(path: Path) -> tuple | None:
    try:
        st = path.stat()
        return st.st_size, st.st_mtime_ns
    except FileNotFoundError:
        return None


def this_office() -> list:
    return [os.getpid(), psutil.Process().create_time()]


def is_open(office) -> bool:
    """Whether the Bullpen that wrote this is running, so that a second one leaves its reports alone."""
    try:
        pid, began = office
        return abs(psutil.Process(pid).create_time() - began) < 1
    except (TypeError, ValueError, psutil.Error):
        return False


class Shelf:
    def __init__(self, home: Path):
        self.folder = home / FOLDER / SHELF
        self.office = this_office()
        self.lock = threading.Lock()
        self.reports: dict[str, dict] = {}
        self.files: dict[str, Path] = {}
        self.saved: set[str] = set()
        # How many findings each had when it left the list. Crew still hands it in, and only more findings are news.
        self.left: dict[str, int] = {}
        self.away: set[str] = set()
        self.unread: dict[str, tuple] = {}
        self.unsaved: dict[str, str] = {}
        self.blocked: str | None = None
        with self.lock:
            self._load()

    def _load(self) -> None:
        """Fill up to what is shown, the newest first. File names begin with the date."""
        try:
            names = sorted((f for f in os.listdir(self.folder) if f.endswith(".json")), reverse=True)
        except FileNotFoundError:
            self.blocked = None
            return
        except OSError as e:
            log.warning("Could not open the folder of the reports: %s", e)
            self.blocked = f"Bullpen cannot open the folder {SHELF} ({type(e).__name__}: {e})."
            return
        self.blocked = None
        known = {f.name for f in self.files.values()}
        for name in names:
            if len(self.reports) >= SHOWN:
                return
            if name in known or name in self.unread:
                continue
            path = self.folder / name
            seen = stamp(path)
            try:
                r, written = read(path), int(path.stat().st_mtime * 1000)
            except (OSError, ValueError, RecursionError) as e:
                log.warning("Could not read the report %s: %s", name, e)
                # One that Windows would not open may be readable next time without any change to it.
                self.unread[name] = None if isinstance(e, OSError) else seen, f"{name}: {type(e).__name__}: {e}"
                continue
            if r["id"] in self.reports or r["id"] in self.away:
                continue
            office, cut = r.pop("office", None), r["state"] == "working"
            if cut and office != self.office and is_open(office):
                continue
            self.reports[r["id"]], self.files[r["id"]] = r, path
            self.saved.add(r["id"])
            self.left.pop(r["id"], None)
            if cut:
                # Its helper ended with the Bullpen that sent it out.
                r |= {"state": "done", "say": f"{r['say']}\n\n{CUT_SHORT}", "ended": r["ended"] or written}
                self._save(r["id"])

    def put(self, report: dict) -> None:
        id = report["id"]
        if not report["say"] and report["state"] != "failed":
            return
        with self.lock:
            old = self.reports.get(id)
            if len(report["findings"]) <= self.left.get(id, -1):
                return
            if old:
                late = report["state"] == "working" != old["state"]
                if late or len(report["findings"]) < len(old["findings"]):
                    return
            entry = report | self._told(report, old)
            grown = not old or (old["findings"], old["say"]) != (entry["findings"], entry["say"])
            entry["new"] = grown or old["new"]
            if entry == old:
                return
            self.reports[id] = entry
            self.left.pop(id, None)
            self.away.discard(id)
            if id not in self.files:
                when = datetime.fromtimestamp(entry["started"] / 1000)
                short = re.sub(r"\W", "", id.partition(":")[2])[:12]
                self.files[id] = self.folder / f"{when:%Y-%m-%d %H%M%S} {safe_name(entry['name'])} {short}.json"
            if grown or not self._gone(id):
                self._save(id)
            elif entry["state"] != "working":
                self._forget(id)
            for extra in self._newest()[SHOWN:]:
                if extra["state"] != "working" and extra["id"] not in self.unsaved:
                    self._forget(extra["id"])

    def _told(self, report: dict, old: dict | None) -> dict:
        """The parts that Crew does not know, or that must not reach the disk as they are."""
        title, task = report.get("helped_name"), report.get("task")
        now = {"helped": report.get("helped"), "helped_name": digest.line(title, MOST_TITLE) if title else None}
        first = old if old and (old["findings"] or not now["helped"]) and old.get("helped") else now
        had = old["findings"] if old else []
        # What a lead has got stays with it, whoever its helper joins afterwards.
        other = {"helped": now["helped"]} if now["helped"] not in (None, first["helped"]) else {}
        return {
            "helped": first["helped"],
            "helped_name": first["helped_name"],
            "task": digest.short(task, MOST_TASK) if task else None,
            "findings": [*had, *(f | other for f in report["findings"][len(had) :])],
        }

    def _gone(self, id: str) -> bool:
        """Whether the user, or another Bullpen, took the file away since it was written."""
        return id in self.saved and not self.files[id].exists()

    def _forget(self, id: str) -> None:
        self.left[id] = len(self.reports[id]["findings"])
        self.unsaved.pop(id, None)
        self.saved.discard(id)
        del self.reports[id], self.files[id]

    def _newest(self) -> list[dict]:
        return sorted(self.reports.values(), key=lambda r: r["started"], reverse=True)

    def _save(self, id: str) -> None:
        path = self.files[id]
        part = path.with_suffix(".part")
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            words = json.dumps(self.reports[id] | {"office": self.office}, ensure_ascii=False, indent=1)
            # Half an emoji has no place in UTF-8. As an escape it is still the same JSON.
            part.write_text(words, encoding="utf-8", errors="backslashreplace")
            with DISK:
                os.replace(part, path)
            self.saved.add(id)
            self.unsaved.pop(id, None)
        except (OSError, ValueError, TypeError) as e:
            log.exception("A report could not be saved")
            self.unsaved[id] = f"{path.name} could not be saved: {type(e).__name__}: {e}"

    def hand_over(self, lead: str, picks: list) -> list[dict]:
        """Marks these findings, each as [report, number], as given to the lead that they are for. Returns them."""
        with self.lock:
            found = []
            for id, number in picks:
                report = self.reports.get(id)
                if not report or not 0 <= number < len(report["findings"]):
                    raise Refused("This finding is no longer in the list.")
                f = report["findings"][number]
                if conversation(f.get("helped") or report["helped"] or "") != conversation(lead):
                    raise Refused("This finding is about somebody else.")
                if f.get("given"):
                    raise Refused("It was given that already.")
                found.append(f)
            self._mark(picks, int(time.time() * 1000))
            return [dict(f) for f in found]

    def take_back(self, picks: list) -> None:
        """They did not get there after all."""
        with self.lock:
            self._mark(picks, None)

    def put_aside(self, lead: str, picks: list) -> int:
        """Takes these findings out of what is offered to their lead. They stay in the reports."""
        with self.lock:
            rows = [(self.reports.get(id), n) for id, n in picks]
            for report, n in rows:
                if not report or not 0 <= n < len(report["findings"]):
                    raise Refused("One of these is no longer in the list. Try again.")
                if conversation(report["findings"][n].get("helped") or report["helped"] or "") != conversation(lead):
                    raise Refused("One of these is about somebody else.")
            self._mark(picks, int(time.time() * 1000), "aside")
        return len(picks)

    def write_notes(self, text: str) -> Path:
        """For a terminal that takes only a short message. The name is made here, never from what a model wrote."""
        folder = self.folder / GIVEN
        path = folder / f"{datetime.now():%Y-%m-%d %H%M%S} {uuid.uuid4().hex[:6]}.md"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", errors="replace")
        except OSError as e:
            raise Refused(f"The notes could not be written ({type(e).__name__}).") from e
        return path

    def _mark(self, picks: list, when: int | None, what: str = "given") -> None:
        numbers: dict[str, set[int]] = {}
        for id, number in picks:
            numbers.setdefault(id, set()).add(number)
        for id, these in numbers.items():
            if not (report := self.reports.get(id)):
                continue
            findings = [f | {what: when} if n in these else f for n, f in enumerate(report["findings"])]
            self.reports[id] = report | {"findings": findings, "new": report["new"] and when is None}
            if not self._gone(id):
                self._save(id)

    def list(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self._newest()[:SHOWN]]

    def fault(self) -> str | None:
        """What is wrong with the files now, after another try at those that could not be saved or read."""
        with self.lock:
            for id in list(self.unsaved):
                self._save(id)
            changed = [n for n, (seen, _) in self.unread.items() if seen is None or stamp(self.folder / n) != seen]
            for name in changed:
                del self.unread[name]
            if changed or self.blocked:
                self._load()
            wrong = [*filter(None, [self.blocked]), *self.unsaved.values(), *(why for _, why in self.unread.values())]
        return wrong[0] + (f" (and {len(wrong) - 1} more)" if len(wrong) > 1 else "") if wrong else None

    def seen(self, ids) -> dict:
        if not isinstance(ids, list) or not all(isinstance(id, str) for id in ids):
            raise Refused("Say which reports you have seen.")
        with self.lock:
            for id in ids:
                if id not in self.reports or not self.reports[id]["new"]:
                    continue
                self.reports[id]["new"] = False
                if not self._gone(id):
                    self._save(id)
                elif self.reports[id]["state"] != "working":
                    self._forget(id)
        return {}

    def dismiss(self, id) -> dict:
        with self.lock:
            report = self.reports.get(id) if isinstance(id, str) else None
            if report is None:
                raise Refused("This report is no longer in the list.")
            if report["state"] == "working":
                raise Refused("This chudling is still looking. Dismiss its report when it is through.")
            path = self.files[id]
            try:
                (self.folder / AWAY).mkdir(parents=True, exist_ok=True)
                if path.exists():
                    with DISK:
                        os.replace(path, self.folder / AWAY / path.name)
            except OSError as e:
                raise Refused(f"The report could not be moved ({type(e).__name__}).") from e
            self.away.add(id)
            self._forget(id)
            self._load()
        return {}
