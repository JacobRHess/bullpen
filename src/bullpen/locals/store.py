"""JSON files of the local AIs in ~/.bullpen/locals. They hold the user's own chats, so nothing here logs their text."""

import json
import logging
import os
from pathlib import Path

log = logging.getLogger("bullpen")


class Damaged(Exception):
    """The file is there and cannot be read. The message names it."""


def read(file: Path) -> dict | None:
    """None if there is no such file. A damaged one is never taken for an empty one."""
    try:
        found = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise Damaged(f"{file} cannot be read ({type(e).__name__}).") from e
    if not isinstance(found, dict):
        raise Damaged(f"{file} does not hold what Bullpen wrote.")
    return found


def write(file: Path, what: dict) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_suffix(".part")
    part.write_text(json.dumps(what, ensure_ascii=False), encoding="utf-8")
    os.replace(part, file)
