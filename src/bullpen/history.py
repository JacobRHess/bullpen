"""Everything the Memorizer ever saved, read back from its folder."""

import json
import logging
from pathlib import Path

from .inert import untamed

log = logging.getLogger("bullpen")

MOST = 500
MAX_TEXT = 400_000
FILES = {"handoff": "handoff.md", "transcript": "transcript.md"}


def shelf(root: Path) -> dict[str, Path]:
    """Every saved session by its key. Asking for a key that is not in here finds nothing, whatever it says."""
    found = {}
    for file in root.glob("*/*/details.json"):
        folder = file.parent
        # A link could lead out of the folder.
        if not folder.name.endswith(".part") and folder.resolve().is_relative_to(root.resolve()):
            found[folder.relative_to(root).as_posix()] = folder
    return found


def read(file: Path) -> str:
    with file.open(encoding="utf-8", errors="replace") as f:
        return f.read(MAX_TEXT + 1)


def summary(folder: Path) -> str | None:
    """The sentence under the title of the handoff."""
    file = folder / FILES["handoff"]
    parts = read(file).split("\n\n", 2) if file.is_file() else []
    return untamed(parts[1].strip()) if len(parts) > 1 else None


def memories(root: Path) -> dict:
    """The newest first, and how many could not be read."""
    out, broken = [], 0
    for key, folder in shelf(root).items():
        try:
            details = json.loads(read(folder / "details.json"))
            told = {k: details.get(k) for k in ("title", "tool", "project", "folder", "resume", "steps")}
            out.append({"key": key, "at": details["memorized"], "summary": summary(folder), **told})
        except (OSError, ValueError, KeyError, AttributeError):
            log.exception("A saved session could not be read: %s", folder)
            broken += 1
    out.sort(key=lambda m: str(m["at"]), reverse=True)
    return {"memories": out[:MOST], "left_out": max(0, len(out) - MOST), "broken": broken}


def page(root: Path, key: str, what: str) -> dict | None:
    folder, name = shelf(root).get(key), FILES.get(what)
    if folder is None or name is None:
        return None
    if not (folder / name).is_file():
        return {"text": None, "cut": False}
    text = read(folder / name)
    return {"text": untamed(text[:MAX_TEXT]), "cut": len(text) > MAX_TEXT}
