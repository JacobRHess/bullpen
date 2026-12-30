"""What Bullpen itself knows about the teams it started, kept in one file so that a restart does not lose them.

Agents are told what is in it, but nothing they write is ever read back into it.
"""

import json
import logging
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import NoneType

log = logging.getLogger("bullpen")

VERSION, KEPT = 1, 20
# Another program that reads the file, such as a virus scanner, holds it for a moment, and Windows then refuses.
PATIENCE_SECONDS, APART_SECONDS = 2, 0.05
MAYBE_TEXT, MAYBE_TIME = (str, NoneType), (int, NoneType)
PROJECT = {"id": str, "name": str, "goal": str, "words": str, "shared": str, "folder": str, "mode": str}
PROJECT |= {"base": MAYBE_TEXT, "joined_at": MAYBE_TEXT, "brief": str, "at": int, "mark": int, "stopped": MAYBE_TIME}
PROJECT |= {"parts": list}
PART = {"key": str, "role": str, "tool": str, "task": str, "owns": list, "joins": bool, "folder": str}
PART |= {"branch": MAYBE_TEXT, "brief": str, "brief_sha": MAYBE_TEXT, "session": MAYBE_TEXT, "opened": MAYBE_TIME}
PART |= {"error": MAYBE_TEXT, "ended": bool, "processes": list}
PROCESS = {"pid": int, "created": float, "exe": str}


class Ledger:
    """projects are the live dicts, newest last. Change them under `lock`, and then save()."""

    def __init__(self, file: Path):
        self.file, self.lock = file, threading.RLock()
        self.fault: str | None = None
        self.unsaved: str | None = None
        self.projects: list[dict] = self._load()

    def _load(self) -> list[dict]:
        try:
            found = json.loads(_patiently(lambda: self.file.read_text("utf-8")))
            if found["version"] != VERSION or not all(map(_whole, found["projects"])):
                raise ValueError("not in a form that this version of Bullpen writes")
            return found["projects"]
        except FileNotFoundError:
            return []
        except (ValueError, KeyError, TypeError, OSError) as e:
            log.error("The list of teams could not be read: %s", type(e).__name__)
            aside = self.file.with_name(f"{self.file.stem}.broken-{time.strftime('%Y%m%d-%H%M%S')}{self.file.suffix}")
            self.file.rename(aside)  # if even this fails, Bullpen must not go on and write over it
            self.fault = f"The list of teams could not be read, so Bullpen starts a new one. The old one is {aside}."
            return []

    def save(self) -> bool:
        """False if it could not be written. `unsaved` then says why, until a later call gets it onto the disk."""
        with self.lock:
            self.projects[:] = self.projects[-KEPT:]
            new = self.file.with_name(f"{self.file.name}.new")
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                new.write_text(json.dumps({"version": VERSION, "projects": self.projects}, indent=1), "utf-8")
                _patiently(lambda: os.replace(new, self.file), 0 if self.unsaved else PATIENCE_SECONDS)
            except OSError as e:
                log.error("The list of teams could not be written: %s", e)
                self.unsaved = f"The list of teams in {self.file} could not be written ({e.strerror})."
                return False
            self.unsaved = None
            return True

    def find(self, id: str) -> dict | None:
        return next((p for p in self.projects if p["id"] == id), None)


def _patiently(act: Callable, seconds: float = PATIENCE_SECONDS):
    until = time.monotonic() + seconds
    while True:
        try:
            return act()
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(APART_SECONDS)


def _whole(project) -> bool:
    return (
        _has(project, PROJECT)
        and all(_has(part, PART) and all(_has(p, PROCESS) for p in part["processes"]) for part in project["parts"])
        and sum(part["joins"] for part in project["parts"]) == 1
    )


def _has(value, fields: dict[str, type | tuple]) -> bool:
    return isinstance(value, dict) and all(
        k in value and type(value[k]) in (kinds if isinstance(kinds, tuple) else (kinds,))
        for k, kinds in fields.items()
    )
