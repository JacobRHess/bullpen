"""Who each local model is meant to be: a name, a character and what it is good at, written by the user."""

import threading
from pathlib import Path

from bullpen.manager import digest
from bullpen.manager.manager import Refused
from bullpen.redact import plain_label

from . import store

MOST = {"name": 24, "character": 600, "good_at": 200}
WORDS = {"name": "The name", "character": "The character", "good_at": "What it is good at"}


class Roles:
    def __init__(self, file: Path):
        self.file = file
        self._guard = threading.Lock()
        found = store.read(file) or {}
        self._roles = {
            str(id): {part: str(role.get(part, ""))[:most] for part, most in MOST.items()} for id, role in found.items()
        }

    def of(self, id: str) -> dict[str, str]:
        with self._guard:
            return dict(self._roles.get(id) or dict.fromkeys(MOST, ""))

    def write(self, id: str, role: dict[str, str]) -> dict[str, str]:
        clean = {part: digest.clean(role[part]).strip() for part in MOST}
        clean["name"] = plain_label(" ".join(clean["name"].split()))
        for part, most in MOST.items():
            if len(clean[part]) > most:
                raise Refused(f"{WORDS[part]} is too long. It can have {most} characters.")
        with self._guard:
            taken = {r["name"].lower(): r["name"] for other, r in self._roles.items() if other != id and r["name"]}
            if clean["name"].lower() in taken:
                raise Refused(f"Another model is called {taken[clean['name'].lower()]} already.")
            now = {k: v for k, v in self._roles.items() if k != id}
            if any(clean.values()):
                now[id] = clean
            store.write(self.file, now)
            self._roles = now
        return clean


def orders(role: dict[str, str]) -> str:
    """The user wrote this, so it may tell the model who it is."""
    parts = [
        f"Your name is {role['name']}." if role["name"] else "",
        role["character"],
        f"You are good at: {role['good_at']}" if role["good_at"] else "",
    ]
    return "\n".join(p for p in parts if p)


def shown(role: dict[str, str]) -> str:
    """One line for its desk."""
    good = f"good at {role['good_at']}" if role["good_at"] else ""
    return digest.line(", ".join(p for p in (role["name"], good) if p) or role["character"], 160)
